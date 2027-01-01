"""Ablaufsteuerung der Stufen."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import config, engine, games as G, metrics, paths as P, profile as PR, ratings as R
from .dossier import build, write_brief
from .identify import AmbiguousPlayer, resolve
from .sources import chessbase, chessresults, lichess, local, nsv
from .util import log, log_tag, read_json, set_log_tag, write_json


def player_dir(slug: str):
    return config.PLAYERS_DIR / slug


_slugs_lock = threading.Lock()


def prepare(inp: str, fide_id=None, federation=None, birth_year=None, depth=None, workers=None,
            force=False, use_nsv=True, seasons=8, use_online=True,
            out_slugs: list[str] | None = None) -> int:
    log(f"\n== {inp}")
    try:
        ident = resolve(inp, federation=federation, birth_year=birth_year, fide_id=fide_id)
    except AmbiguousPlayer as e:
        log(f"!! {e}")
        for c in e.candidates:
            log(f"   - {c.get('name')} | FIDE {c.get('id')} | {c.get('federation')} | Jg. {c.get('year')} | Elo {c.get('standard')}")
        log("   -> erneut mit --fide-id <ID> oder --fed/--birth-year aufrufen.")
        return 2
    if out_slugs is not None:
        with _slugs_lock:
            out_slugs.append(ident.slug)
    pdir = player_dir(ident.slug)
    P.migrate_player(pdir)
    inbox = pdir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    rdir = P.stage_dir(pdir, "research")      # Daten von research-deep; identity, inbox, analysis bleiben gemeinsam
    rdir.mkdir(exist_ok=True)
    log(f"   {ident.display} | FIDE {ident.fide_id} | {ident.federation} | Jg. {ident.birth_year} | "
        f"Elo {ident.elo.get('standard')} | {ident.dsb.get('club', '–')} DWZ {ident.dsb.get('dwz', '–')} "
        f"| Sicherheit: {ident.confidence}")
    for n in ident.notes:
        log(f"   · {n}")
    write_json(pdir / "identity.json", ident.to_dict())

    # ---------- Quellen
    log("-- Quellen")
    srclog, pgn_texts, team_rows = [], [], []
    tag = log_tag()

    def guarded(name, fn):
        """Eine ausgefallene Quelle (Netz, geänderte Seite) darf den Lauf nicht abbrechen.
        Rückgabe: Ergebnis oder None, Sekunden, Fehlerzeile fürs Quellenprotokoll."""
        set_log_tag(tag)
        t = time.monotonic()
        try:
            return fn(), round(time.monotonic() - t, 1), None
        except Exception as ex:  # noqa: BLE001 - bewusst breit, Fehler wird protokolliert
            log(f"   ! Quelle {name} fehlgeschlagen: {type(ex).__name__}: {ex}")
            secs = round(time.monotonic() - t, 1)
            return None, secs, {"source": name, "status": "fehler", "detail": f"{type(ex).__name__}: {ex}"[:200],
                                "seconds": secs}

    # alle Quellen und der Elo-Verlauf gleichzeitig (Ratenlimits je Host: util.host_gate); Protokoll in fester Reihenfolge
    tasks = [("lichess", lambda: lichess.collect(ident)), ("chessbase", lambda: chessbase.collect(ident, inbox)),
             ("chess-results", lambda: chessresults.collect(ident, inbox)), ("lokal", lambda: local.collect(ident, inbox))]
    if use_nsv:
        tasks.append(("nsv", lambda: nsv.collect(ident, seasons_back=seasons)))
    if ident.fide_id:
        tasks.append(("fide", lambda: R.fide_history(ident.fide_id)))
    with ThreadPoolExecutor(max_workers=len(tasks)) as ex:
        done = list(ex.map(lambda t: guarded(*t), tasks))
    hist = []
    for (name, _), (r, secs, err) in zip(tasks, done):
        if err:
            srclog.append(err)
        if not r:
            continue
        if name == "fide":
            hist = r
            continue
        rows = r[2] if name == "nsv" else r[1]
        pgn_texts.append(r[0])
        srclog += [dict(row, seconds=secs) for row in rows]
        if name == "nsv":
            team_rows = r[1]
    all_games = []
    for txt in pgn_texts:
        if txt:
            all_games += G.parse_pgn(txt, ident)
    games = G.merge(all_games)
    log(f"   {len(all_games)} Partien eingelesen -> {len(games)} nach Dublettenabgleich")
    (rdir / "games.pgn").write_text("\n\n".join(G.to_pgn(g) for g in games), encoding="utf-8")
    write_json(rdir / "team_results.json", team_rows)
    write_json(rdir / "sources.json", srclog)
    need_browser = [s for s in srclog if s.get("status") == "browser_noetig"]
    for s in need_browser:
        h = s["hint"]
        label = {"chessbase": "ChessBase", "chess-results": "chess-results.com"}.get(s["source"], s["source"])
        log(f"   ! {label} braucht den Browser: {h['open']} -> {h.get('fetch_in_page') or h.get('steps')} -> {h['save_as']}")

    if not games:
        log("!! Keine Partien mit Zügen gefunden. Dossier enthält nur Identität/Mannschaftsdaten.")

    # ---------- Ratings (Elo-Verlauf kam mit den Quellen)
    tr = R.trend(hist) if hist else {}
    for g in games:
        if not g["player_elo"] and g["date"]:
            g["player_elo_est"] = R.rating_at(hist, g["date"][:7] + "-01")

    # ---------- Online-Kandidatensuche (nur Netz) parallel zur Engine
    disc, disc_thread = {}, None
    if use_online:
        from .online.accounts import discover
        tag = log_tag()

        def _discover():
            set_log_tag(tag)
            try:
                disc["res"] = discover(ident, games, rdir)
            except Exception as ex:  # noqa: BLE001 - wird unten wie ein Fehler der Online-Suche gemeldet
                disc["err"] = ex
        disc_thread = threading.Thread(target=_discover, daemon=True, name="online-discover")
        disc_start = time.time()
        disc_thread.start()

    # ---------- Engine
    log("-- Analyse")
    depth = depth or config.ENGINE_DEPTH
    pos = engine.analyse_games(games, pdir / "analysis", depth=depth, workers=workers, force=force) if games else {}
    ann = {g["id"]: metrics.annotate_game(g, pos[g["id"]]) for g in games}
    team = metrics.team_stats(team_rows)

    dossier = build(ident, games, ann, team, hist, tr, srclog, engine.engine_label(), depth)
    dossier["profile"] = PR.build(ident, games, ann, pos, team_rows)
    dna_h = (dossier["profile"].get("dna") or {}).get("headline")
    if dna_h:
        log(f"-- Schach-DNA: {dna_h}")
    online_viewer = {}
    if use_online:
        # auch ohne Turnierpartien: Kandidaten über Verein, Namen und accounts.json; nur der Fingerabdruck entfällt
        log("-- Online-Accounts" + ("" if games else " (ohne Turnierpartien: kein Eröffnungs-Fingerabdruck)"))
        from .online.accounts import build_online_section
        disc_thread.join(timeout=max(0.0, disc_start + config.ONLINE_HARD_LIMIT_S - time.time()))
        if disc_thread.is_alive():
            # als Fehler melden: ohne Ergebnis würde build_online_section die Suche synchron neu starten
            disc["err"] = TimeoutError(f"nach {config.ONLINE_HARD_LIMIT_S} s abgebrochen, weiter ohne Online-Teil")
        try:
            if "err" in disc:
                raise disc["err"]
            onl = build_online_section(ident, games, dossier["trees"], rdir, discovered=disc.get("res"))
        except Exception as ex:  # noqa: BLE001
            log(f"   ! Online-Suche fehlgeschlagen: {type(ex).__name__}: {ex}")
            onl = {"active": False, "accounts": {"candidates": [], "accepted": []}, "error": str(ex)[:200]}
        acc = onl["accounts"]
        for c in acc["candidates"][:3]:
            log(f"   {c['platform']:8} {c['username']:20} {round(c['confidence'] * 100):3d} %  {', '.join(c['via'])}")
        if onl.get("active"):
            online_viewer = onl.pop("viewer")
            log(f"   übernommen: {', '.join(a['username'] for a in acc['accepted'])} – {onl['n_games']} Online-Partien, "
                f"{len(onl['facts'])} Belege O…")
        elif acc.get("ambiguous"):
            log(f"   mehrdeutig, nichts übernommen: {', '.join(a['username'] for a in acc['ambiguous'])} "
                f"(in {P.ACCOUNTS} bestätigen oder ablehnen)")
        else:
            log("   kein Account mit Konfidenz >= 50 %")
        dossier["online"] = onl
    # Falls < 5 OTB-Partien, aber Online-Account mit analysierten Partien -> Online-ChessDNA als Profil-Fallback
    if len(games) < 5 and (dossier.get("online") or {}).get("dna_online"):
        dossier["profile"]["dna_online"] = dossier["online"]["dna_online"]
    # Viewer-Daten (Züge + Bewertungen) getrennt, damit dossier.json lesbar bleibt
    viewer = {g["id"]: metrics.viewer_moves(g, ann[g["id"]]) for g in games}
    viewer.update(online_viewer)
    write_json(rdir / "dossier.json", dossier)
    write_json(rdir / "viewer.json", viewer)
    me = PR.load_me(rdir)
    PR.me_snapshot(rdir, me)
    write_brief(dossier, rdir / P.AGENT_BRIEF, PR.corridor(dossier, me) if me else None,
                extra_facts=read_json(rdir / "engine_checks.json", []))
    from .render.html import render_player
    html = render_player(rdir)
    log(f"-- Report fertig: {html}")
    return 0


PARALLEL_PLAYERS = 3   # Gegner gleichzeitig: Netzschritte überlappen, die Engine teilt sich die Plätze (engine_slots)


def prepare_many(inputs: list[str], out_slugs: list[str] | None = None, **kw) -> int:
    """Mehrere Gegner parallel: Quellen und Online-Suche des einen laufen, während die Engine für den anderen rechnet.
    Die Engine-Plätze sind rechnerweit begrenzt (engine._slot), die Kerne bleiben also voll, aber nicht überbucht.
    Logzeilen tragen das Kennzeichen [1], [2], ... in der Reihenfolge der Eingaben."""
    if len(inputs) == 1:
        return prepare(inputs[0], out_slugs=out_slugs, **kw)

    def run(k_inp):
        k, inp = k_inp
        set_log_tag(str(k + 1))
        try:
            return prepare(inp, out_slugs=out_slugs, **kw)
        except Exception as ex:  # noqa: BLE001 - ein Gegner darf die anderen nicht abbrechen
            log(f"!! Abbruch: {type(ex).__name__}: {ex}")
            return 1
        finally:
            set_log_tag(None)
    with ThreadPoolExecutor(max_workers=min(PARALLEL_PLAYERS, len(inputs))) as ex:
        rcs = list(ex.map(run, enumerate(inputs)))
    rc = 0
    for r in rcs:
        rc |= r
    return rc


def reprofile(slug: str) -> int:
    """Nur das Spielerprofil neu rechnen (aus dem Cache): Partien, Engine-Cache, Mannschaftsergebnisse und
    Elo-Verlauf aus dem Gegnerordner, keine Quellen, keine Online-Suche."""
    import dataclasses
    from .identify import Identity
    pdir = player_dir(slug.split("/")[0])
    rdir = P.data_dir(slug)
    d = read_json(rdir / "dossier.json")
    idt = read_json(pdir / "identity.json")
    if not d or not idt or not (rdir / "games.pgn").exists():
        log(f"!! {slug}: zuerst prepare ausführen")
        return 1
    names = {f.name for f in dataclasses.fields(Identity)}
    ident = Identity(**{k: v for k, v in idt.items() if k in names})
    games = G.merge(G.parse_pgn((rdir / "games.pgn").read_text(encoding="utf-8"), ident))
    hist = d.get("ratings") or []
    for g in games:
        if not g["player_elo"] and g["date"]:
            g["player_elo_est"] = R.rating_at(hist, g["date"][:7] + "-01")
    pos = engine.analyse_games(games, pdir / "analysis") if games else {}
    ann = {g["id"]: metrics.annotate_game(g, pos[g["id"]]) for g in games}
    d["profile"] = PR.build(ident, games, ann, pos, read_json(rdir / "team_results.json", []))
    if len(games) < 5 and (d.get("online") or {}).get("dna_online"):
        d["profile"]["dna_online"] = d["online"]["dna_online"]
    write_json(rdir / "dossier.json", d)
    me = PR.load_me(rdir)
    PR.me_snapshot(rdir, me)
    write_brief(d, rdir / P.AGENT_BRIEF, PR.corridor(d, me) if me else None,
                extra_facts=read_json(rdir / "engine_checks.json", []))
    from .render.html import render_player
    html = render_player(rdir)
    dna_h = (d["profile"].get("dna") or {}).get("headline") or "Schach-DNA aktualisiert"
    log(f"   {slug}: {dna_h} -> {html}")
    return 0


def line(slug: str, san_line: str, scope: str, depth: int = 22) -> int:
    """Theorie-Linie mit Stockfish prüfen und als zitierbaren Beleg E<n> ablegen (Ordner wie bei validate)."""
    pdir = P.data_dir(slug)
    checks = read_json(pdir / "engine_checks.json", [])
    r = engine.check_line(san_line, depth=depth)
    r["id"] = f"E{len(checks) + 1}"
    r["scope"] = scope
    best = r["candidates"][0]
    ev = f"{best['eval'] / 100:+.2f}" if best["mate"] is None else f"Matt in {best['mate']}"
    alts = "; ".join(f"{c['eval'] / 100:+.2f} {c['pv']}" for c in r["candidates"])
    r["text"] = (f"Engine-Prüfung ({r['engine']}, Tiefe {depth}): nach {san_line} steht es {ev} "
                 f"({'Weiß' if r['to_move'] == 'white' else 'Schwarz'} am Zug). Kandidaten: {alts}.")
    checks.append(r)
    write_json(pdir / "engine_checks.json", checks)
    d = read_json(pdir / "dossier.json")
    if d:
        me = PR.load_me(pdir)
        write_brief(d, pdir / P.AGENT_BRIEF, PR.corridor(d, me) if (me and d.get("profile")) else None,
                    extra_facts=checks)
    log(f"   {r['id']}: {r['text']}")
    return 0


def all_facts(pdir, with_me: bool = True) -> list[dict]:
    """F (Turnier), E (Engine-Prüfung), O (online), P (Profil), M (Eigenprofil aus me.json, falls vorhanden)."""
    d = read_json(pdir / "dossier.json") or {}
    extra = [{"id": c["id"], "text": c["text"], "scope": c.get("scope", "all"), "topic": "engine"}
             for c in read_json(pdir / "engine_checks.json", [])]
    onl = (d.get("online") or {})
    prof = (d.get("profile") or {}).get("facts", [])
    me = PR.load_me(pdir) if with_me else None
    mine = PR.corridor(d, me)["facts"] if me and d.get("profile") else []
    return d.get("facts", []) + extra + (onl.get("facts", []) if onl.get("active") else []) + prof + mine


def course_add(query: str, family: str, color: str, course_id: int | None = None, decisions: list[str] | None = None,
               source: str = "") -> int:
    """Kurs aus der öffentlichen Chessable-Suche in die Signatur-Bibliothek übernehmen.
    decisions: ["<Pfad SAN> => <Zug> | Notiz", ...] (nur mit belegter Quelle eintragen)."""
    import json
    from .online import chessable
    hits = chessable.search_courses(query, limit=10)
    if course_id:
        hits = [h for h in hits if h["id"] == course_id]
    if not hits:
        log("   kein Kurs gefunden")
        return 1
    c = hits[0]
    lib = read_json(chessable.SIG_FILE, {"courses": []})
    lib["courses"] = [x for x in lib["courses"] if x["id"] != c["id"]]
    entry = {"id": c["id"], "name": c["name"], "author": c["author"], "color": color, "published": c["published"],
             "url": c["url"], "family_line": " ".join(t for t in family.split() if not t.rstrip(".").isdigit()),
             "decisions": [], "source": source or "Chessable-Suche (Metadaten); Grundlinie aus Kursname/-beschreibung"}
    for d in decisions or []:
        path, rest = d.split("=>", 1)
        mv, _, note = rest.partition("|")
        entry["decisions"].append({"path": path.strip(), "move": mv.strip(), "note": note.strip()})
    lib["courses"].append(entry)
    write_json(chessable.SIG_FILE, lib)
    log(f"   {c['id']} {c['name']} ({c['author']}, {c['published']}) -> {chessable.SIG_FILE.name}")
    log("   " + json.dumps(entry, ensure_ascii=False)[:300])
    return 0


def _cited(obj, out=None) -> set[str]:
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "evidence" and isinstance(v, list):
                out.update(v)
            elif k != "_evidence_snapshot":
                _cited(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _cited(v, out)
    return out


def _remap(b: dict, texts: dict[str, str]) -> dict[str, str]:
    """Verweise umstellen, deren gestempelter Text unverändert unter einer neuen ID steht (nur verschobene Belege)."""
    snap = b.get("_evidence_snapshot") or {}
    by_text = {t: fid for fid, t in texts.items()}
    mapping = {fid: by_text[old] for fid, old in snap.items() if texts.get(fid) != old and old in by_text}

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "evidence" and isinstance(v, list):
                    x[k] = [mapping.get(i, i) for i in v]
                elif k != "_evidence_snapshot":
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(b)
    if mapping:
        b["_evidence_snapshot"] = {mapping.get(k, k): v for k, v in snap.items()}
    return mapping


def validate(slug: str, restamp: bool = False, remap: bool = False) -> int:
    """Prüft matchplan.json. Beim ersten fehlerfreien Lauf wird der Text jedes zitierten Belegs als
    `_evidence_snapshot` gespeichert; ändert sich ein Beleg später (neue Partien, neue IDs), ist das ein Fehler.
    Nach inhaltlicher Prüfung mit --restamp neu stempeln."""
    from .validate import validate_briefing
    pdir = P.data_dir(slug)
    d = read_json(pdir / "dossier.json")
    b = read_json(P.file(pdir, P.MATCHPLAN))
    if d:
        d["facts"] = all_facts(pdir)
        PR.me_snapshot(pdir, PR.load_me(pdir))
    if remap and b and d:
        moved = _remap(b, {f["id"]: f["text"] for f in d["facts"]})
        if moved:
            write_json(pdir / P.MATCHPLAN, b)
            log("   umgestellt: " + ", ".join(f"{k}→{v}" for k, v in sorted(moved.items())))
    problems, warnings = validate_briefing(b, d)
    if b and d:
        texts = {f["id"]: f["text"] for f in d["facts"]}
        snap = b.get("_evidence_snapshot") or {}
        if snap and not restamp:
            for fid, old in sorted(snap.items()):
                if texts.get(fid) != old:
                    problems.append(f"Beleg {fid} hat sich seit dem Schreiben geändert: „{old[:90]}“ → „{(texts.get(fid) or 'fehlt')[:90]}“")
        if not problems and (restamp or not snap or set(snap) != _cited(b)):
            b["_evidence_snapshot"] = {fid: texts[fid] for fid in sorted(_cited(b)) if fid in texts}
            write_json(pdir / P.MATCHPLAN, b)
            log(f"   Belege gestempelt ({len(b['_evidence_snapshot'])})")
    for w in warnings:
        log(f"   ~ {w}")
    for p in problems:
        log(f"   ✗ {p}")
    log("   ✓ Matchplan gültig" if not problems else f"   {len(problems)} Problem(e)")
    return 1 if problems else 0


def render(slugs: list[str], with_me: bool = True) -> int:
    from .render.html import render_player
    outs = []
    for s in slugs:
        pdir = P.data_dir(s)
        out = render_player(pdir, with_me=with_me)
        log(f"   -> {out}")
        outs.append(out)
    return 0
