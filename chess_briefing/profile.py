"""Schlankes Spielerprofil auf Basis der Schach-DNA (Prep) + Eigenprofil-Zielkorridor (me.json).

Ersetzt das fruehere Teil-Elo-/Kalibrierungs-System vollstaendig durch die 6 entkoppelten
Schach-DNA-Kompetenzen (10..90, getrennt fuer Weiss und Schwarz).
"""
from __future__ import annotations

import json
import statistics as st
from pathlib import Path

from . import chess_dna, config
from .online.rating_map import dwz_to_elo
from .util import read_json

COL = {"white": "Weiß", "black": "Schwarz"}


def player_elo(ident, games: list[dict]) -> float | None:
    """Aktuelle Spielstaerke des Gegners: FIDE-Elo, sonst DWZ->Elo, sonst Median der Partie-Elos."""
    elo = (ident.elo or {}).get("standard")
    if elo:
        return float(elo)
    dwz = (ident.dsb or {}).get("dwz")
    if dwz:
        return float(dwz_to_elo(float(dwz))[0])
    vals = [g.get("player_elo") or g.get("player_elo_est") for g in games]
    vals = [float(v) for v in vals if v]
    return float(st.median(vals)) if vals else None


def _skill_summary(sub: dict, labels: dict[str, str]) -> str:
    sk = sub.get("skills") or {}
    return ", ".join(f"{labels[k]} {sk[k]:.0f}" for k in labels if k in sk)


def _facts(dna: dict) -> list[dict]:
    out: list[dict] = []

    def add(text: str, topic: str, scope: str = "all") -> None:
        out.append({"id": f"P{len(out) + 1}", "text": text, "scope": scope, "topic": topic})

    labels = {m["key"]: m["label"] for m in (dna.get("meta") or {}).get("skill_meta") or []}
    ov = dna.get("overall") or {}
    if not ov.get("empty"):
        arch = ov["archetype"]
        add(
            f"Schach-DNA gesamt ({ov['n_analysed']} Partien): {arch['primary_name']} ({arch['primary_pct']:.0f} %); "
            f"{_skill_summary(ov, labels)}.",
            "profil",
            scope="all",
        )
    for col in ("white", "black"):
        sub = dna.get(col) or {}
        if sub.get("empty"):
            continue
        arch = sub["archetype"]
        oob = (sub.get("phase_numbers") or {}).get("oob_factor")
        oob_txt = f"; Out-of-Book-Sprung {oob:.2f}×".replace(".", ",") if oob is not None else ""
        add(
            f"Schach-DNA mit {COL[col]} ({sub['n_analysed']} Partien): {arch['primary_name']} ({arch['primary_pct']:.0f} %); "
            f"{_skill_summary(sub, labels)}{oob_txt}.",
            "profil",
            scope=col,
        )
    split = dna.get("color_split") or {}
    if split.get("is_split") and split.get("summary"):
        add(f"Farb-Split: {split['summary']}", "farbsplit", scope="all")
    return out


def build(ident, games: list[dict], ann: dict[str, dict], pos: dict | None = None,
          team_rows: list[dict] | None = None) -> dict:
    """Erstellt das Schach-DNA-Profil inkl. zitierbarer Belege P1..Pn."""
    dna = chess_dna.build_chess_dna(ident, games, ann, pos)
    return {
        "elo": player_elo(ident, games),
        "dna": dna,
        "facts": _facts(dna),
    }


# ---------------------------------------------------------------- Eigenprofil (me.json)
def load_me(pdir) -> dict | None:
    """me.json (Projektwurzel, Voreinstellung) ueberlagert von output/players/<slug>/me.json (nur dieser Gegner)."""
    from .paths import player_root
    base = read_json(config.ROOT / "me.json") or {}
    over = read_json(player_root(Path(pdir)) / "me.json") or {}
    me = {**base, **over}
    if isinstance(base.get("repertoire"), dict) and isinstance(over.get("repertoire"), dict):
        me["repertoire"] = {**base["repertoire"], **over["repertoire"]}
    return me or None


def my_elo(me: dict) -> float | None:
    r = me.get("rating") or {}
    v = r.get("value")
    if not v:
        return None
    return dwz_to_elo(float(v))[0] if str(r.get("system", "DWZ")).upper() == "DWZ" else float(v)


def _norm(items) -> list[str]:
    return [str(x).strip().lower() for x in (items or []) if str(x).strip()]


def _tree_line(trees: dict, col: str, path: str) -> tuple[int, list[tuple[str, int]]]:
    nodes = trees.get(col, {}).get("nodes", {})
    nd = nodes.get(path)
    if not nd:
        return 0, []
    return nd["n"], [(c["san"], c["n"]) for c in nd["children"]]


def _san_path(line: str) -> str:
    toks = [t.split(".")[-1] for t in line.replace("…", " ").split()]
    return " ".join(t for t in toks if t and not t.endswith("."))


def corridor(dossier: dict, me: dict) -> dict:
    """Zielkorridor (1 ruhig .. 5 scharf) und Hinweise aus Schach-DNA + Eigenprofil; Belege M1, M2, ..."""
    prof = dossier.get("profile") or {}
    dna_ov = (prof.get("dna") or {}).get("overall") or {}
    sk = dna_ov.get("skills") or {}
    his = prof.get("elo")
    mine = my_elo(me)
    strengths, weak = _norm(me.get("strengths")), _norm(me.get("weaknesses"))

    reasons, hints = [], []
    tac = sk.get("tactics")
    pos_ = sk.get("positional")
    base = 3
    if tac is not None and pos_ is not None:
        diff_pt = pos_ - tac  # positiv -> er ist im Ruhigen staerker -> scharf steuern
        if diff_pt >= 22:
            base = 5
        elif diff_pt >= 12:
            base = 4
        elif diff_pt <= -22:
            base = 1
        elif diff_pt <= -12:
            base = 2
        else:
            base = 3
        direction = "eher scharfe" if base > 3 else "eher ruhige" if base < 3 else "beide"
        reasons.append(f"Schach-DNA: Taktik-Schärfe {tac:.0f} vs. Ruhige Position {pos_:.0f} – {direction} Stellungen bieten sich an")
    else:
        reasons.append("Schach-DNA unvollständig: Grundstufe ausgeglichen")

    var = 0
    goal = str(me.get("goal") or "").lower()
    if his and mine:
        diff = his - mine
        if goal == "remis_ok":
            var = -1
            reasons.append("Remis reicht: eine Stufe ruhiger")
        elif goal == "sieg" and diff >= 100:
            var = 1
            reasons.append(f"er ist {diff:.0f} Elo stärker und du brauchst einen Sieg: eine Stufe schärfer")
        elif diff <= -100 and goal != "sieg":
            var = -1
            reasons.append(f"du bist {-diff:.0f} Elo stärker: eine Stufe ruhiger (weniger Zufall)")

    style = me.get("style")
    sty = 0
    if isinstance(style, (int, float)):
        sty = -1 if style <= 2 else 1 if style >= 4 else 0
        if sty:
            reasons.append(f"dein Stil ({'eher ruhig' if sty < 0 else 'eher scharf'}): eine Stufe {'ruhiger' if sty < 0 else 'schärfer'}")

    target = max(1, min(5, base + var + sty))

    end_s = sk.get("endgame")
    if end_s is not None:
        if end_s <= 40:
            hints.append(f"Abwickeln ins Endspiel lohnt: seine Endspiel-Technik liegt bei nur {end_s:.0f}/100.")
        elif end_s >= 62:
            hints.append(f"Endspiel eher meiden: dort liegt seine Schach-DNA bei starken {end_s:.0f}/100.")

    conv_s = sk.get("conversion")
    res_s = sk.get("resilience")
    if "verteidigung" in weak and conv_s is not None and conv_s >= 60:
        hints.append(f"Er verwertet Vorteile sicher ({conv_s:.0f}/100) und Verteidigung ist nach eigener Angabe deine Schwäche: kein Material ohne Gegenwert geben.")
    if "verwertung" in weak and res_s is not None and res_s >= 60:
        hints.append(f"Er verteidigt zäh ({res_s:.0f}/100) und Verwertung ist nach eigener Angabe deine Schwäche: Vorteile einfach umsetzen.")
    if "zeit" in weak and dna_ov.get("axes", {}).get("pace_intuition") is not None and dna_ov["axes"]["pace_intuition"] >= 25:
        hints.append("Er spielt zügig und Zeit ist nach eigener Angabe deine Schwäche: Bedenkzeit früh einteilen.")

    rep = []
    trees = dossier.get("trees") or {}
    r = me.get("repertoire") or {}
    if r.get("white"):
        path = _san_path(r["white"])
        n, ch = _tree_line(trees, "black", path)
        rep.append(("black", f"Dein Repertoire mit Weiß {r['white']}: er hatte dagegen {n} Schwarzpartien"
                    + (": " + ", ".join(f"…{s} {k}×" for s, k in ch) if ch else "") + "."))
    for key in ("vs_e4", "vs_d4", "vs_other"):
        if r.get(key):
            path = _san_path(r[key])
            first = path.split()[0] if path else ""
            n_first, _ = _tree_line(trees, "white", first)
            n, ch = _tree_line(trees, "white", path)
            root_n = (trees.get("white", {}).get("nodes", {}).get("") or {}).get("n", 0)
            rep.append(("white", f"Dein Repertoire gegen 1.{first}: {r[key]} – er spielte 1.{first} in {n_first} von {root_n} "
                        f"Weißpartien, die Stellung nach {r[key]} {n}×" + (": " + ", ".join(f"{s} {k}×" for s, k in ch) if ch else "") + "."))

    facts = []

    def add(text, topic, scope="all"):
        facts.append({"id": f"M{len(facts) + 1}", "text": text, "scope": scope, "topic": f"ich:{topic}"})

    who = []
    if me.get("rating", {}).get("value"):
        rr = me["rating"]
        who.append(f"{rr.get('system', 'DWZ')} {rr['value']}" + (f" ≈ Elo {round(mine)}" if str(rr.get("system", "DWZ")).upper() == "DWZ" and mine else ""))
    if isinstance(style, (int, float)):
        who.append(f"Stil {style}/5 (1 ruhig, 5 scharf)")
    if strengths:
        who.append("Stärken: " + ", ".join(me.get("strengths")))
    if weak:
        who.append("Schwächen: " + ", ".join(me.get("weaknesses")))
    if goal:
        who.append({"sieg": "Ziel: Sieg nötig", "remis_ok": "Ziel: Remis reicht"}.get(goal, f"Ziel: {goal}"))
    if me.get("note"):
        who.append(str(me["note"]))
    add("Nutzerangabe (Annahme, nicht gemessen): " + "; ".join(who) + ".", "angaben")
    labels = ["ruhig", "eher ruhig", "ausgeglichen", "eher scharf", "scharf"]
    add(f"Zielkorridor: {labels[target - 1]} (Stufe {target} von 5) – " + "; ".join(reasons) + ".", "korridor")
    for h in hints:
        add(h, "hinweis")
    for scope, text in rep:
        add(text, "repertoire", scope)
    return {
        "target": target,
        "label": labels[target - 1],
        "reasons": reasons,
        "hints": hints,
        "my_elo": mine,
        "facts": facts,
        "repertoire": me.get("repertoire") or {},
    }


def me_snapshot(pdir, me: dict | None) -> None:
    if me:
        (pdir / "me_used.json").write_text(json.dumps(me, ensure_ascii=False, indent=1), encoding="utf-8")
