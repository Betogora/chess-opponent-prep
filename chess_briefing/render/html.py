"""Report-HTML (eine Datei, offline) aus dossier.json + matchplan.json + viewer.json."""
from __future__ import annotations

import datetime as dt
import json
from html import escape
from pathlib import Path

import chess
import chess.svg

from .. import config, paths as P
from ..chess_dna import ARCHETYPES
from ..util import read_json

A = config.ASSETS_DIR
COL = {"white": "Weiß", "black": "Schwarz"}
PLAT = {"lichess": "Lichess", "chesscom": "Chess.com"}

ICON = {
    "target": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "ban": '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "chev": '<path d="m6 9 6 6 6-6"/>',
    "first": '<path d="m11 17-5-5 5-5"/><path d="m18 17-5-5 5-5"/>',
    "prev": '<path d="m15 18-6-6 6-6"/>',
    "next": '<path d="m9 18 6-6-6-6"/>',
    "last": '<path d="m6 17 5-5-5-5"/><path d="m13 17 5-5-5-5"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    "moon": '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    "activity": '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>',
    "zap": '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
}


def icon(name: str, cls: str = "tb-icon") -> str:
    return (f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON[name]}</svg>')


def e(x) -> str:
    return escape("" if x is None else str(x))


def pct(v, digits=0):
    return "–" if v is None else f"{v:.{digits}f} %".replace(".", ",")


def num(v, digits=1):
    return "–" if v is None else f"{v:.{digits}f}".replace(".", ",")


# ---------------------------------------------------------------- Figuren-Sprite
def piece_sprite() -> str:
    out = ['<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>']
    for sym, svg in chess.svg.PIECES.items():
        cid = ("w" if sym.isupper() else "b") + sym.upper()
        out.append(f'<symbol id="p-{cid}" viewBox="0 0 45 45">{svg}</symbol>')
    out.append("</defs></svg>")
    return "".join(out)


# ---------------------------------------------------------------- Helfer
def ev_buttons(ids) -> str:
    if not ids:
        return ""
    return '<div class="cb-ev">' + "".join(f'<button type="button" data-f="{e(i)}">{e(i)}</button>' for i in ids) + "</div>"


def wdl_bar(w, d, l) -> str:
    n = (w + d + l) or 1
    return (f'<div class="cb-wdl"><div class="tb-bar tb-bar--stack">'
            f'<i style="--w:{100 * w / n:.1f}%;--c:var(--success)"></i>'
            f'<i style="--w:{100 * d / n:.1f}%;--c:var(--border-strong)"></i>'
            f'<i style="--w:{100 * l / n:.1f}%;--c:var(--destructive)"></i></div>'
            f'<div class="cb-wdl__legend"><span>{w} S</span><span>{d} R</span><span>{l} N</span></div></div>')


def stat(label, value, dot=None) -> str:
    """Kachel mit zwei Zeilen: Bezeichnung (mit Einheit) und groß der Wert."""
    d = f'<span class="tb-dot" style="--c:{dot}"></span>' if dot else ""
    return (f'<div class="tb-stat"><div class="tb-stat__label">{d}{e(label)}</div>'
            f'<div class="tb-stat__value">{value}</div></div>')


def fmt_eval(cp, mate=None) -> str:
    """Engine-Bewertung aus Weiß-Sicht: +0.28, -1.30, #3."""
    if mate is not None:
        return f"#{mate}" if mate else "Matt"
    return "–" if cp is None else f"{cp / 100:+.2f}".replace("-", "−")


def eval_chip(cp, mate=None, title="Engine-Bewertung aus Sicht von Weiß") -> str:
    """Engine-Bewertung als Chip (tb-chip): Icon + Zahl, ohne Beschriftung."""
    if cp is None and mate is None:
        return ""
    return (f'<span class="tb-chip cb-eval" title="{e(title)}">{icon("activity")}'
            f'<span class="cb-eval__value">{fmt_eval(cp, mate)}</span></span>')


def section(sid, title, body, right="") -> str:
    return (f'<section class="cb-section" id="{sid}"><header><div><h2>{e(title)}</h2></div>{right}</header>'
            f"{body}</section>")


def seg(group, items, active) -> str:
    btns = "".join(f'<button class="tb-seg__item" type="button" role="tab" data-value="{v}" '
                   f'aria-selected="{"true" if v == active else "false"}">{e(lbl)}</button>' for v, lbl in items)
    return f'<div class="tb-seg" role="tablist" data-seg="{group}">{btns}</div>'


# ---------------------------------------------------------------- Abschnitte
# Flaggen als SVG (Emoji-Flaggen zeigt Windows nur als Buchstaben). Streifen: (Richtung, Farben)
FLAGS = {
    "GER": ("h", "#000000", "#dd0000", "#ffce00"), "AUT": ("h", "#ed2939", "#ffffff", "#ed2939"),
    "NED": ("h", "#ae1c28", "#ffffff", "#21468b"), "FRA": ("v", "#0055a4", "#ffffff", "#ef4135"),
    "ITA": ("v", "#009246", "#ffffff", "#ce2b37"), "BEL": ("v", "#000000", "#fdda24", "#ef3340"),
    "POL": ("h", "#ffffff", "#dc143c"), "UKR": ("h", "#0057b7", "#ffd700"), "RUS": ("h", "#ffffff", "#0039a6", "#d52b1e"),
    "HUN": ("h", "#ce2939", "#ffffff", "#477050"), "LUX": ("h", "#ed2939", "#ffffff", "#00a1de"),
    "IRL": ("v", "#169b62", "#ffffff", "#ff883e"), "EST": ("h", "#0072ce", "#000000", "#ffffff"),
    "LTU": ("h", "#fdb913", "#006a44", "#c1272d"), "ARM": ("h", "#d90012", "#0033a0", "#f2a800"),
    "ROU": ("v", "#002b7f", "#fcd116", "#ce1126"), "BUL": ("h", "#ffffff", "#00966e", "#d62612"),
}


def flag(fed: str) -> str:
    f = FLAGS.get((fed or "").upper())
    if not f:
        return e(fed)
    d, *cols = f
    n = len(cols)
    rects = "".join((f'<rect y="{i * 12 / n:.2f}" width="18" height="{12 / n + .05:.2f}" fill="{c}"/>' if d == "h" else
                     f'<rect x="{i * 18 / n:.2f}" width="{18 / n + .05:.2f}" height="12" fill="{c}"/>') for i, c in enumerate(cols))
    return (f'<svg class="cb-flag" viewBox="0 0 18 12" role="img" aria-label="{e(fed)}"><title>{e(fed)}</title>{rects}</svg>')


def _profile_link(d) -> str:
    """Link „Lichess“/„Chess.com“ ins Spielerprofil: übernommener Online-Account, sonst Lichess-FIDE-Seite."""
    onl = d.get("online") or {}
    acc = (onl.get("accounts") or {}).get("accepted") or [] if onl.get("active") else []
    if acc:
        return " · ".join(f'<a href="{e(a["profile"]["url"])}">{PLAT[a["platform"]]}</a>' for a in acc)
    fid = d["identity"].get("fide_id")
    if fid and any(s["source"] == "lichess" and s.get("games") for s in d["sources"]):
        return f'<a href="https://lichess.org/fide/{fid}">Lichess</a>'
    return ""


def head(d, b) -> str:
    idt = d["identity"]
    elo = idt.get("elo", {})
    dsb = idt.get("dsb", {})
    data = d["data"]
    chips = []
    if idt.get("title"):
        chips.append(f'<span class="tb-badge">{e(idt["title"])}</span>')
    if dsb.get("club"):
        chips.append(f'<span class="tb-badge tb-badge--secondary">{e(dsb["club"])}</span>')
    if idt.get("birth_year"):
        chips.append(f'<span class="tb-badge tb-badge--secondary">Jg. {idt["birth_year"]}</span>')
    if idt.get("federation"):
        chips.append(f'<span class="tb-badge tb-badge--secondary cb-fed">{flag(idt["federation"])}</span>')
    if data["older_than_stale"] and data["games"] and data["older_than_stale"] / data["games"] > 0.5:
        chips.append(f'<span class="tb-badge tb-badge--warning">{data["older_than_stale"]} von {data["games"]} Partien älter als {config.STALE_YEARS} Jahre</span>')
    if data["games"] < config.THIN_GAMES:
        chips.append(f'<span class="tb-badge tb-badge--warning">dünne Datenbasis: {data["games"]} Partien</span>')
    mode = d.get("mode") or {}
    if mode.get("badge"):
        chips.insert(0, f'<span class="tb-badge cb-badge--mode">{e(mode["badge"])}</span>')
    # caveats aus matchplan.json werden nicht mehr angezeigt: die Datenlage steht in den Plaketten oben und in "watch"
    # Kacheln oben rechts: nur Bezeichnung und Zahl
    ratings = []
    if elo.get("standard"):
        ratings.append(stat("Elo", e(elo["standard"])))
    if dsb.get("dwz"):
        ratings.append(stat("DWZ", e(dsb["dwz"])))
    y1, y2 = (data["first"] or "")[:4], (data["last"] or "")[:4]
    years = y1 if y1 == y2 else f"{y1}–{y2}"
    fide = f'<a href="https://ratings.fide.com/profile/{idt["fide_id"]}">FIDE</a>' if idt.get("fide_id") else ""
    cb = f'<a href="{e(idt["chessbase_url"])}">ChessBase</a>' if idt.get("chessbase_url") else ""
    stand = dt.date.fromisoformat(d["generated"][:10]).strftime("%d.%m.%Y")
    basis = " · ".join(x for x in [f"{data['games']} Partien", e(years), f"Stand {stand}", fide, cb, _profile_link(d)] if x)
    onl = d.get("online") or {}
    panel = ""
    if onl.get("active"):
        acc = onl["accounts"]["accepted"]
        for a in acc:
            chips.insert(0, f'<button type="button" class="tb-badge cb-onlinebadge" data-acct-toggle aria-expanded="false" '
                            f'aria-controls="cb-acct">{icon("globe")}{PLAT[a["platform"]]} „{e(a["username"])}“ · '
                            f'{round(a["confidence"] * 100)} %{icon("chev", "tb-chevron")}</button>')
        confirmed = all(str((a.get("override") or {}).get("status", "")).lower().startswith("best") for a in acc)
        links = " · ".join(f'<a href="{e(a["profile"]["url"])}">Profil {PLAT[a["platform"]]} „{e(a["username"])}“ öffnen</a>' for a in acc)
        reasons = "".join(f"<li>{e(r)}</li>" for a in acc for r in
                          ([f"manuell bestätigt: {a['override'].get('note', '')}"] if a.get("override") else []) + a["reasons"])
        panel = (f'<div class="cb-acct" id="cb-acct" hidden><div class="cb-acct__link">{links}</div>'
                 f'<h3>Warum dieser Account <span class="tb-meta">· {"manuell bestätigt" if confirmed else "vermutet, nicht bestätigt"}</span></h3>'
                 f'<ul>{reasons}</ul></div>')
    return f"""
<header class="cb-head">
  <div class="cb-head__top">
    <h1>{e(idt['display'])}</h1>
    <div class="cb-ratings">{''.join(ratings)}</div>
  </div>
  <div class="cb-chips">{''.join(chips)}</div>
  {panel}
  <div class="cb-sources">{basis}</div>
</header>"""


def nav(items) -> str:
    toggle = (f'<button class="tb-btn tb-btn--ghost tb-btn--icon tb-btn--sm cb-theme" type="button" data-theme-toggle '
              f'aria-label="Hell/Dunkel umschalten" title="Hell/Dunkel">{icon("moon", "tb-icon cb-ic-moon")}{icon("sun", "tb-icon cb-ic-sun")}</button>')
    return ('<nav class="cb-nav" aria-label="Abschnitte"><div class="cb-nav__row"><div class="cb-nav__inner">' + "".join(
        f'<a href="#{i}">{e(t)}</a>' for i, t in items) + f"</div>{toggle}</div></nav>")


def _dna_radar(dna: dict) -> str:
    """Schach-DNA 6-Achsen-Spinnennetz (Weiss vs. Schwarz): ungeschattiert, ohne Legende, Ring 50 gestrichelt."""
    import math as _m
    meta = dna["meta"]["skill_meta"]
    w_sub, b_sub = dna["white"], dna["black"]
    has_w, has_b = not w_sub.get("empty"), not b_sub.get("empty")
    W, H, cx, cy, r = 380, 320, 190, 160, 88
    n = len(meta)
    angles = [-_m.pi / 2 + i * 2 * _m.pi / n for i in range(n)]

    def pt(ang, val):
        return cx + _m.cos(ang) * r * (val / 100.0), cy + _m.sin(ang) * r * (val / 100.0)

    svg = [
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Schach-DNA Spinnennetz Weiß gegen Schwarz">',
    ]
    for lvl in (25, 50, 75, 100):
        cls = "dna-ring dna-ring--ref" if lvl == 50 else "dna-ring"
        svg.append(f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{r * lvl / 100.0:.1f}"/>')
    for a in angles:
        x2, y2 = pt(a, 100)
        svg.append(f'<line class="dna-spoke" x1="{cx}" y1="{cy}" x2="{x2:.1f}" y2="{y2:.1f}"/>')
    for sub, has, key in ((w_sub, has_w, "w"), (b_sub, has_b, "b")):
        if not has:
            continue
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(angles[i], sub["skills"][m["key"]]) for i, m in enumerate(meta)))
        svg.append(f'<polygon class="dna-poly dna-poly--{key}" points="{pts_str}"/>')
        for i, m in enumerate(meta):
            x, y = pt(angles[i], sub["skills"][m["key"]])
            svg.append(f'<circle class="dna-dot dna-dot--{key}" cx="{x:.1f}" cy="{y:.1f}" r="3.6"/>')
    for i, m in enumerate(meta):
        ang = angles[i]
        lx, ly = pt(ang, 126)
        cos_a = _m.cos(ang)
        anchor = "middle" if abs(cos_a) < 0.25 else ("start" if cos_a > 0 else "end")
        lines = m["lines"]
        y0 = ly - (7 if len(lines) == 2 else 1)
        tsp = "".join(f'<tspan x="{lx:.1f}" dy="{0 if j == 0 else 13}">{e(ln)}</tspan>' for j, ln in enumerate(lines))
        vals = []
        if has_w:
            wv = round(w_sub["skills"][m["key"]])
            vals.append(f'<tspan class="dna-val dna-val--w" x="{lx:.1f}" dy="14">{wv}</tspan>')
        if has_w and has_b:
            vals.append('<tspan class="dna-sep"> / </tspan>')
        if has_b:
            bv = round(b_sub["skills"][m["key"]])
            pre = "" if has_w else f' x="{lx:.1f}" dy="14"'
            vals.append(f'<tspan class="dna-val dna-val--b"{pre}>{bv}</tspan>')
        svg.append(f'<text class="dna-lbl" x="{lx:.1f}" y="{y0:.1f}" text-anchor="{anchor}">{tsp}{"".join(vals)}</text>')
    svg.append("</svg>")
    return f'<figure class="cb-dna-radar">{"".join(svg)}</figure>'


def _dna_color_card(sub: dict, col: str) -> str:
    label = "Er hat Weiß" if col == "white" else "Er hat Schwarz"
    short = "w" if col == "white" else "b"
    if sub.get("empty"):
        return (f'<article class="cb-dna-card cb-dna-card--{short}" data-dna-card="{col}">'
                f'<div class="cb-dna-card__head"><span class="cb-dna-card__title">'
                f'<span class="cb-colorpip cb-colorpip--{short}"></span>{label}</span>'
                f'<span class="tb-badge tb-badge--secondary">keine Partien</span></div></article>')
    arch = sub["archetype"]
    conf = sub["confidence"]
    badges = f'<span class="tb-badge {e(conf["badge"])}">{e(conf["level"])}</span>'
    if not sub.get("has_clock"):
        badges += '<span class="tb-badge tb-badge--secondary">ohne Uhrdaten</span>'
    tags = "".join(f'<span class="tb-badge tb-badge--secondary">{e(t)}</span>' for t in sub.get("style_tags") or [])
    tags_html = f'<div class="cb-dna-tags">{tags}</div>' if tags else ""
    opp_elo = e(sub["avg_opp_elo"]) if sub.get("avg_opp_elo") else "–"
    perf = e(sub["performance"]) if sub.get("performance") else "–"
    return (
        f'<article class="cb-dna-card cb-dna-card--{short}" data-dna-card="{col}">'
        f'<div class="cb-dna-card__head">'
        f'<span class="cb-dna-card__title"><span class="cb-colorpip cb-colorpip--{short}"></span>{label}'
        f' <span class="tb-meta">· {sub["n_analysed"]} Partien</span></span>'
        f'<span class="cb-dna-card__badges">{badges}</span></div>'
        f'<div class="cb-dna-card__arch"><strong>{e(arch["primary_name"])} ({arch["primary_pct"]:.0f} %)</strong>'
        f'<span>Tendenz: {e(arch["secondary_short"])} ({arch["secondary_pct"]:.0f} %)</span></div>'
        f'{tags_html}'
        f'{wdl_bar(sub["w"], sub["d"], sub["l"])}'
        f'<div class="cb-dna-mini"><span>Score <b>{pct(sub["score_pct"])}</b></span>'
        f'<span>Ø Elo Gegner <b>{opp_elo}</b></span><span>Performance <b>{perf}</b></span></div>'
        f'</article>'
    )


def _fmt_factor(v) -> str:
    if v is None:
        return "–"
    return f"{v:.1f}".replace(".", ",") + "-mal vs. Eröffnung"


def _get_dna(d: dict) -> tuple[dict | None, bool]:
    prof = d.get("profile") or {}
    dna = prof.get("dna")
    using_online = False
    if (not dna or dna.get("overall", {}).get("empty")) and prof.get("dna_online"):
        dna = prof["dna_online"]
        using_online = True
    if not dna or dna.get("overall", {}).get("empty"):
        return None, False
    return dna, using_online


def phases_numbers_section(d: dict) -> str:
    """Spielphasen & Fehlerbild als eigene Sektion am Ende, beide Kacheln untereinander gestapelt."""
    dna, using_online = _get_dna(d)
    if not dna:
        return ""
    ov, w_sub, b_sub = dna["overall"], dna["white"], dna["black"]
    ov_pn = ov.get("phase_numbers") or {}
    seg_note = ""
    if ov_pn.get("avg_mid_move") is not None or ov_pn.get("avg_end_move") is not None:
        parts = []
        if ov_pn.get("avg_mid_move") is not None:
            parts.append(f"Mittelspiel ab Ø Zug {num(ov_pn['avg_mid_move'], 1)}")
        if ov_pn.get("avg_end_move") is not None:
            parts.append(f"Endspiel ab Ø Zug {num(ov_pn['avg_end_move'], 1)} ({ov_pn.get('endgame_reach_pct', 0)} % der Partien)")
        seg_note = f'<span class="tb-meta">{" | ".join(parts)}</span>'

    def cell(sub, fn, cls=""):
        val = "–" if sub.get("empty") else fn(sub)
        return f'<td class="num {cls}">{val}</td>'

    def phase_row(ph: str) -> str:
        def fmt(sub):
            p = sub["phase_numbers"]["phases"][ph]
            if not p["moves"]:
                return "–"
            e100 = "–" if p["errors_per_100"] is None else f"{p['errors_per_100']:.0f}"
            return f"ACPL {p['acpl']} | Genauigkeit {pct(p['accuracy'], 1)} | {e100} Fehler/100 Züge"

        return f'<tr><td>{e(ph)}</td>{cell(w_sub, fmt, "is-col-w")}{cell(b_sub, fmt, "is-col-b")}</tr>'

    ph_rows = "".join([
        phase_row("Eröffnung"),
        phase_row("Mittelspiel"),
        phase_row("Endspiel"),
        f'<tr><td>Out-of-Book-Sprung (Fehler Mittelspiel ÷ Eröffnung)</td>'
        f'{cell(w_sub, lambda s: _fmt_factor(s["phase_numbers"].get("oob_factor")), "is-col-w")}'
        f'{cell(b_sub, lambda s: _fmt_factor(s["phase_numbers"].get("oob_factor")), "is-col-b")}</tr>',
    ])

    def fmt_conv(s):
        c = s["error_numbers"]["conversion"]
        if not c["games"]:
            return "–"
        return f"{c['won']}/{c['games']} ({c['pct']} %)"

    def fmt_res(s):
        r = s["error_numbers"]["resilience"]
        if not r["games"]:
            return "–"
        return f"{r['saved']}/{r['games']} ({r['pct']} %)"

    def fmt_clk(s):
        ck = s["error_numbers"]["clock"]
        if not ck["games"]:
            return "– (keine Uhr)"
        base = f"{ck['trouble_games']} von {ck['games']} Partien"
        if not ck["trouble_games"] or ck.get("ratio") is None:
            return base
        return f"{base} | {num(ck['ratio'], 1)}-fache Fehler+Patzer-Rate"

    def fmt_acc_acpl(s):
        en = s["error_numbers"]
        acc_txt = pct(en["accuracy_overall"], 1)
        acpl_v = en["acpl_overall"]
        if acpl_v is None:
            return f"{acc_txt} | –"
        pawns = f"{acpl_v / 100:.2f}".replace(".", ",")
        return f"{acc_txt} | ACPL {acpl_v} ({pawns} Bauern/Zug)"

    def fmt_counts(s):
        en = s["error_numbers"]
        return f"{en['inaccuracies']} / {en['mistakes']} / {en['blunders']}"

    err_rows = "".join([
        f'<tr><td>Genauigkeit | Ø ACPL (alle Züge)</td>'
        f'{cell(w_sub, fmt_acc_acpl, "is-col-w")}'
        f'{cell(b_sub, fmt_acc_acpl, "is-col-b")}</tr>',
        f'<tr><td>Ungenauigkeit / Fehler / Patzer</td>'
        f'{cell(w_sub, fmt_counts, "is-col-w")}'
        f'{cell(b_sub, fmt_counts, "is-col-b")}</tr>',
        f'<tr><td>Fehler + Patzer je 100 Züge</td>'
        f'{cell(w_sub, lambda s: num(s["error_numbers"]["errors_per_100"], 1), "is-col-w")}'
        f'{cell(b_sub, lambda s: num(s["error_numbers"]["errors_per_100"], 1), "is-col-b")}</tr>',
        f'<tr><td>Kipp-Punkte je Partie</td>'
        f'{cell(w_sub, lambda s: num(s["error_numbers"]["tipping_per_game"], 2), "is-col-w")}'
        f'{cell(b_sub, lambda s: num(s["error_numbers"]["tipping_per_game"], 2), "is-col-b")}</tr>',
        f'<tr><td>Vorteil verwertet (≥ +2,0)</td>'
        f'{cell(w_sub, fmt_conv, "is-col-w")}'
        f'{cell(b_sub, fmt_conv, "is-col-b")}</tr>',
        f'<tr><td>Verluststellung gehalten (≤ −2,0)</td>'
        f'{cell(w_sub, fmt_res, "is-col-w")}'
        f'{cell(b_sub, fmt_res, "is-col-b")}</tr>',
        f'<tr><td>Zeitnot (&lt; 10 % Restzeit, Vergleich zu Normalzeit)</td>'
        f'{cell(w_sub, fmt_clk, "is-col-w")}'
        f'{cell(b_sub, fmt_clk, "is-col-b")}</tr>',
    ])

    q = (d.get("online") or {}).get("quality") or {}
    warn_html = f'<div class="cb-dna-warn">⚠ {e(q["bias_warning"])}</div>' if q.get("bias_warning") else ""
    online_row = ""
    if q and not using_online:
        parts = []
        for col, lbl in (("white", "Weiß"), ("black", "Schwarz")):
            c = q["color_stats"][col]
            if c.get("games"):
                e100 = round(100 * (c["mistakes"] + c["blunders"]) / c["live_moves"]) if c.get("live_moves") else "–"
                parts.append(f"{lbl}: {c['games']} P. | Score {pct(c['score_pct'])} | Genauigkeit {pct(c['accuracy'], 1)} | {e100} Fehler/100 Züge")
        if parts:
            online_row = f'<div class="cb-dna-online-note">{_online_tag(d)} Online-Zahlenwerte (getrennt): {" | ".join(parts)}</div>'

    acpl_intro = (
        '<p class="cb-acpl-intro"><strong>ACPL (Average Centipawn Loss):</strong> '
        'Durchschnittlicher Stellungsverlust pro Zug in Hundertstel-Bauern im Vergleich zum besten Engine-Zug '
        '(100 ACPL = 1,00 Bauer Verlust pro Zug – je kleiner der Wert, desto genauer das Spiel).</p>'
    )
    body = (
        f'<div class="cb-dna-numbers">'
        f'{warn_html}'
        f'{acpl_intro}'
        f'<div class="cb-dna-stack">'
        f'<div class="cb-figure"><h3>Spielphasen</h3>'
        f'<div class="tb-table-wrap"><table class="tb-table cb-table"><thead><tr><th>Spielphase</th>'
        f'<th class="num is-col-w">Er hat Weiß</th><th class="num is-col-b">Er hat Schwarz</th></tr></thead>'
        f'<tbody>{ph_rows}</tbody></table></div></div>'
        f'<div class="cb-figure"><h3>Fehlerbild & Druck</h3>'
        f'<div class="tb-table-wrap"><table class="tb-table cb-table"><thead><tr><th>Kennzahl</th>'
        f'<th class="num is-col-w">Er hat Weiß</th><th class="num is-col-b">Er hat Schwarz</th></tr></thead>'
        f'<tbody>{err_rows}</tbody></table></div></div>'
        f'</div>'
        f'{online_row}'
        f'</div>'
    )
    return section("phasen", "Spielphasen & Fehlerbild", body, seg_note)


def _archetypes_dropdown(dna: dict) -> str:
    """Aufklappbare Übersicht aller 6 Spielertypen (Archetypen) mit Kennzeichnung der aktiven Farb-Typen."""
    w_sub = dna.get("white") or {}
    b_sub = dna.get("black") or {}
    w_arch = w_sub.get("archetype") or {} if not w_sub.get("empty", True) else {}
    b_arch = b_sub.get("archetype") or {} if not b_sub.get("empty", True) else {}
    w_key, w_pct = w_arch.get("primary_key"), w_arch.get("primary_pct")
    b_key, b_pct = b_arch.get("primary_key"), b_arch.get("primary_pct")
    items = []
    for key, arch in ARCHETYPES.items():
        badges = []
        if w_key == key:
            pct_txt = f" · {w_pct:.0f} %" if w_pct is not None else ""
            badges.append(f'<span class="tb-badge tb-badge--secondary"><span class="cb-colorpip cb-colorpip--w"></span>Er hat Weiß{pct_txt}</span>')
        if b_key == key:
            pct_txt = f" · {b_pct:.0f} %" if b_pct is not None else ""
            badges.append(f'<span class="tb-badge tb-badge--secondary"><span class="cb-colorpip cb-colorpip--b"></span>Er hat Schwarz{pct_txt}</span>')
        badge_html = f'<div class="cb-arch-item__badges">{"".join(badges)}</div>' if badges else ""
        active_cls = " is-active" if badges else ""
        items.append(
            f'<div class="cb-arch-item{active_cls}">'
            f'<div class="cb-arch-item__head">'
            f'<div><strong>{e(arch["name"])}</strong> <span class="tb-meta">· {e(arch["short"])}</span></div>'
            f'{badge_html}'
            f'</div>'
            f'<p>{e(arch["tagline"])}</p>'
            f'</div>'
        )
    return (
        f'<div class="tb-accordion cb-arch-dropdown">'
        f'<details>'
        f'<summary class="tb-summary">'
        f'<span>Alle {len(ARCHETYPES)} Spielertypen im Überblick</span>'
        f'{icon("chev", "tb-chevron")}'
        f'</summary>'
        f'<div class="tb-details-body"><div class="cb-arch-grid">{"".join(items)}</div></div>'
        f'</details>'
        f'</div>'
    )


def profile_section(d, b=None, mine: dict | None = None) -> str:
    dna, using_online = _get_dna(d)
    if not dna:
        return ""
    has_w, has_b = not dna["white"].get("empty"), not dna["black"].get("empty")
    if has_w and has_b:
        default = "both"
        toggle = seg("dna", [("both", "Gesamtübersicht"), ("white", "Er hat Weiß"), ("black", "Er hat Schwarz")], default)
    else:
        default = "white" if has_w else "black"
        toggle = f'<span class="tb-badge">{"Er hat Weiß" if has_w else "Er hat Schwarz"}</span>'
    src_note = f'<div class="cb-dna-online-note">{_online_tag(d)} Profil aus Online-Partien (zu wenige Turnierpartien).</div>' if using_online else ""
    cards = "".join(_dna_color_card(dna[c], c) for c in ("white", "black") if not dna[c].get("empty"))
    body = (
        f'{src_note}'
        f'<div class="cb-dna">'
        f'{_dna_radar(dna)}'
        f'<div class="cb-dna-cards">{cards}</div>'
        f'</div>'
        f'{_archetypes_dropdown(dna)}'
    )
    return (f'<section class="cb-section" id="profil" data-dna-view="{default}">'
            f'<header><div><h2>Spielerprofil</h2></div>{toggle}</header>{body}</section>')


def _online_tag(d) -> str:
    acc = ((d.get("online") or {}).get("accounts") or {}).get("accepted") or []
    a = acc[0] if acc else {}
    return (f'<span class="cb-ontag">{icon("globe")}Online · {e(a.get("username", ""))} · '
            f'{round((a.get("confidence") or 0) * 100)} %</span>')


def openings_section(d) -> str:
    cs = d["color_stats"]
    focus = (d.get("mode") or {}).get("opponent_color")
    start = focus or ("black" if cs["black"]["games"] >= cs["white"]["games"] else "white")
    has = [c for c in ("white", "black") if (d["trees"].get(c) or {}).get("nodes", {}).get("", {}).get("n")]
    toggle = seg("tree", [("white", "Er hat Weiß"), ("black", "Er hat Schwarz")], start) if len(has) > 1 else         f'<span class="tb-badge">Er hat {COL[start]}</span>'

    onl = d.get("online") or {}
    if onl.get("active"):
        toggle = f'<div class="cb-segs">{seg("src", [("otb", "Turnier"), ("online", "Online")], "otb")}{toggle}</div>'
    explorer = f"""<div class="cb-explorer" id="cb-explorer" data-start="{start}">
  <div class="cb-boardwrap cb-boardwrap--side"><div class="cb-board"></div><span class="tb-chip cb-eval" data-eval hidden title="Engine-Bewertung aus Sicht von Weiß">{icon("activity")}<span class="cb-eval__value"></span></span></div>
  <div class="cb-vside">
    <div class="cb-crumbs"></div>
    <div><div class="cb-opname"></div><div class="cb-nodeinfo tb-meta"></div></div>
    <div class="cb-moves"></div>
    <div class="cb-vctl cb-tree-actions"><button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-t="first" type="button" aria-label="Ausgangsstellung" title="Ausgangsstellung">{icon('first')}</button>
    <button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-t="prev" type="button" aria-label="Zug zurück" title="Zug zurück (←)">{icon('prev')}</button>
    <button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-t="next" type="button" aria-label="Häufigste Fortsetzung" title="Häufigste Fortsetzung (→)">{icon('next')}</button>
    <button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-t="last" type="button" aria-label="Häufigste Linie bis zum Ende" title="Häufigste Linie bis zum Ende">{icon('last')}</button></div>
  </div>
</div>"""
    return section("eroeffnungen", "Eröffnungen", explorer, toggle)


GLYPH = {"inaccuracy": "?!", "mistake": "?", "blunder": "??"}


def _err_counts(moves) -> str:
    out = []
    for lvl in ("inaccuracy", "mistake", "blunder"):
        n = sum(1 for m in moves if m["own"] and m["lvl"] == lvl)
        if n:
            out.append(f'<span class="cb-glyphcount cb-g-{lvl}" title="{n} × {LVL_DE[lvl]}"><i>{GLYPH[lvl]}</i>{n}</span>')
    return "".join(out) or '<span class="tb-meta">fehlerfrei</span>'


LVL_DE = {"inaccuracy": "Ungenauigkeit", "mistake": "Fehler", "blunder": "Patzer"}


def _analysed(moves) -> bool:
    return bool(moves) and moves[0].get("cp") is not None


def games_section(d, viewer) -> str:
    onl = d.get("online") or {}
    games = [dict(g, src="otb") for g in d["games"]]
    if onl.get("active"):
        games += [dict(g, src="online", eco="", opening=g.get("speed", "")) for g in onl["games"] if g["id"] in viewer]
    games = sorted(games, key=lambda g: g["date"], reverse=True)
    years = []
    for g in games:
        y = g["date"][:4] or "?"
        if y not in years:
            years.append(y)
    cards, opts = [], {}
    for g in games:
        sc = g["player_score"]
        res = "w" if sc == 1 else "l" if sc == 0 else "d" if sc == 0.5 else "?"
        lab = {"w": "Sieg", "l": "Niederlage", "d": "Remis", "?": "ohne Ergebnis"}[res]
        y = g["date"][:4] or "?"
        col = "w" if g["is_white"] else "b"
        srcbadge = f'<span class="cb-ontag cb-ontag--sm">{icon("globe")}{e(g.get("account", ""))}</span>' if g["src"] == "online" else ""
        cards.append(f"""<button class="cb-gcard{' cb-gcard--online' if g['src'] == 'online' else ''}" type="button" data-id="{g['id']}" data-year="{y}" data-col="{col}" data-src="{g['src']}" aria-pressed="false">
<span class="cb-gcard__top"><span><span class="cb-colorpip cb-colorpip--{col}"></span> {e(g['date'] or 'ohne Datum')}</span><span class="tb-badge {'tb-badge--success' if res == 'w' else 'tb-badge--destructive' if res == 'l' else 'tb-badge--secondary'}">{lab}</span></span>
<span class="cb-gcard__opp">{e(g['opponent'])}{f" ({g['opponent_elo']})" if g['opponent_elo'] else ''}</span>
<span class="cb-gcard__op">{e(g['eco'])} {e(g['opening'])}</span>
<span class="cb-gcard__err">{_err_counts(viewer.get(g['id'], [])) if _analysed(viewer.get(g['id'], [])) else srcbadge}</span></button>""")
        opts.setdefault(y, []).append(
            f'<option value="{g["id"]}" data-src="{g["src"]}">{"Online · " if g["src"] == "online" else ""}{e(g["date"])} · {"W" if g["is_white"] else "S"} · {e(g["opponent"])} · {e(g["result"])}</option>')
    select = "".join(f'<optgroup label="{y} ({len(o)})">{"".join(o)}</optgroup>' for y, o in opts.items())
    ychips = (f'<button class="tb-chip" type="button" data-year="all" aria-pressed="true">Alle <b>{len(games)}</b></button>'
              + "".join(f'<button class="tb-chip" type="button" data-year="{y}" aria-pressed="false">{y} <b>{len(opts[y])}</b></button>' for y in years))
    n_otb = sum(1 for g in games if g["src"] == "otb")
    srcseg = ((f'<div class="tb-seg" role="tablist" data-srcfilter>'
               f'<button class="tb-seg__item" type="button" data-src="otb" aria-selected="true">Turnier {n_otb}</button>'
               f'<button class="tb-seg__item" type="button" data-src="online" aria-selected="false">Online {len(games) - n_otb}</button></div>')
              if len(games) > n_otb else "")
    colseg = ('<div class="tb-seg" role="tablist" data-colfilter>'
              '<button class="tb-seg__item" type="button" data-col="all" aria-selected="true">Alle</button>'
              '<button class="tb-seg__item" type="button" data-col="w" aria-selected="false">Er mit Weiß</button>'
              '<button class="tb-seg__item" type="button" data-col="b" aria-selected="false">Er mit Schwarz</button></div>')
    legend = "".join(f'<span><span class="cb-glyph cb-g-{l}">{GLYPH[l]}</span>{LVL_DE[l]}</span>' for l in ("inaccuracy", "mistake", "blunder"))
    viewer_html = f"""<div id="cb-viewer" class="cb-vside">
<div class="cb-gpicker">
  <div class="cb-gfilter">{srcseg}<div class="cb-chips cb-years">{ychips}</div>{colseg}
  <label class="cb-gselect"><span class="tb-sr-only">Partie wählen</span><select class="tb-select" data-gselect>{select}</select></label></div>
  <div class="cb-gamegrid">{''.join(cards)}</div>
  <p class="cb-note cb-gcount"></p>
</div>
<div class="cb-viewer">
  <div class="cb-vside"><div class="cb-boardwrap cb-boardwrap--side"><div class="cb-board"></div><span class="tb-chip cb-eval" data-eval hidden title="Engine-Bewertung aus Sicht von Weiß">{icon("activity")}<span class="cb-eval__value"></span></span></div>
  <div class="cb-vctl"><button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-v="first" type="button" aria-label="Anfang">{icon('first')}</button>
  <button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-v="prev" type="button" aria-label="Zurück">{icon('prev')}</button>
  <button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-v="next" type="button" aria-label="Weiter">{icon('next')}</button>
  <button class="tb-btn tb-btn--outline tb-btn--icon tb-btn--sm" data-v="last" type="button" aria-label="Ende">{icon('last')}</button>
  <button class="tb-btn tb-btn--secondary tb-btn--sm" data-v="err" type="button">{icon('zap')}Nächster Fehler</button></div></div>
  <div class="cb-vside"><div class="cb-vhead"></div><div class="cb-graph"></div>
  <div class="cb-lvl-legend">{legend}</div>
  <div class="cb-vinfo"></div><div class="cb-mlist"></div></div>
</div></div>"""
    return section("partien", "Partien", viewer_html)


# ---------------------------------------------------------------- Zusammenbau
def _slim_trees(tr):
    if not tr:
        return None
    return {col: {"nodes": {k: {kk: v[kk] for kk in ("fen", "n", "score_pct", "eval", "eco", "name", "children", "uci", "online_n") if kk in v}
                            for k, v in t["nodes"].items()}} for col, t in tr.items()}


def payload_for(pdir: Path, d: dict, viewer: dict, with_me: bool = True) -> dict:
    """Daten fuer report.js: Belege, Baeume, Viewer, Endstellungen, Partienliste."""
    final_fen = {}
    for g in d["games"]:
        mv = viewer.get(g["id"], [])
        if mv:
            bb = chess.Board(mv[-1]["fen"])
            bb.push(chess.Move.from_uci(mv[-1]["uci"]))
            final_fen[g["id"]] = bb.fen()
    from ..pipeline import all_facts
    return {
        "facts": [{"id": f["id"], "text": f["text"]} for f in all_facts(pdir, with_me=with_me)],
        "trees": _slim_trees(d["trees"]), "viewer": viewer, "final_fen": final_fen,
        "games": [{k: g.get(k) for k in ("id", "white", "black", "result", "date", "event", "round", "is_white")} for g in d["games"]]
                 + [dict({k: g.get(k) for k in ("id", "white", "black", "result", "date", "is_white", "url")},
                         event=f"{PLAT.get(g.get('platform'), '')} {g.get('speed', '')} · {g.get('event') or ''}", round="", online=True)
                    for g in (d.get("online") or {}).get("games", []) if g["id"] in viewer],
        "trees_online": _slim_trees((d.get("online") or {}).get("trees")) if (d.get("online") or {}).get("active") else None,
        "player_short": d["identity"]["last"],
    }


def page(d: dict, b: dict | None, sections: list[tuple[str, str, str]], payload: dict, title: str, out: Path,
         product: str = "chess-opponent-research-deep", dna_view: str = "both") -> Path:
    """Eine offline lauffaehige HTML-Seite im gemeinsamen Design (alle Stufen)."""
    sections = [s for s in sections if s[2]]
    css = (A / "toolbox-ui.css").read_text(encoding="utf-8") + "\n" + (A / "report.css").read_text(encoding="utf-8")
    js = (A / "report.js").read_text(encoding="utf-8")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = f"""<!doctype html>
<html lang="de" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<style>{css}</style>
</head>
<body>
{piece_sprite()}
<main class="tb-page cb-page" data-dna-view="{e(dna_view)}">
{head(d, b)}
{nav([(sid, t) for sid, t, _ in sections])}
{''.join(s for _, _, s in sections)}
<footer class="cb-foot">{e(product)} · erstellt {e(d['generated'].replace('T', ' '))} · Figuren: Colin M. L. Burnett (GPL/CC BY-SA) via python-chess · Eröffnungsnamen: lichess-org/chess-openings (CC0)</footer>
</main>
<script id="cb-data" type="application/json">{data}</script>
<script>{js}</script>
</body>
</html>"""
    tmp = out.with_name(f".{out.name}.tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(out)                       # atomar: nie eine halbe HTML-Datei
    return out


def _compact_bullets_from_legacy(side_plan: dict) -> list[dict]:
    """Verdichtet ein aelteres matchplan.json auf maximal 3 Stichpunkte."""
    out: list[dict] = []
    ops = side_plan.get("opening") or []
    if ops and ops[0].get("line"):
        o = ops[0]
        out.append({"label": "Eröffnung", "text": f"{o['line']} – {o.get('idea', '')}".strip(" –"),
                    "evidence": o.get("evidence") or []})
    for st in side_plan.get("plan") or []:
        if len(out) >= 3:
            break
        out.append({"label": st.get("phase") or "Plan", "text": st.get("do", ""),
                    "evidence": st.get("evidence") or []})
    for av in side_plan.get("avoid") or []:
        if len(out) >= 3:
            break
        if av.get("text"):
            out.append({"label": "Meiden", "text": av["text"], "evidence": av.get("evidence") or []})
    return out[:3]


def _auto_bullets(d: dict, side: str) -> list[dict]:
    """Regelbasierter 3-Punkte-Kurzplan als Fallback, falls noch keine matchplan.json vorliegt."""
    opp_col = "black" if side == "as_white" else "white"
    bullets: list[dict] = []
    facts = d.get("facts") or []

    def find_fact(topic: str) -> str | None:
        return next((f["id"] for f in facts if f.get("scope") in (opp_col, "all") and f.get("topic") == topic), None)

    # 1. Eroeffnung aus dem Baum
    rep_lines = (d.get("repertoire") or {}).get(f"{opp_col}_lines") or []
    if rep_lines:
        ln = rep_lines[0]
        ev = [ln["fact"]] if ln.get("fact") else []
        bullets.append({
            "label": "Eröffnung",
            "text": f"Häufigste Linie gegen dich: {ln['line']} ({ln['n']}×, {pct(ln.get('score_pct'))} Score).",
            "evidence": ev,
        })

    # 2. ChessDNA-Stil & Mittelspiel-Schwaeche
    dna, _ = _get_dna(d)
    if dna and not dna[opp_col].get("empty"):
        sub = dna[opp_col]
        sk = sub["skills"]
        pn = sub["phase_numbers"]
        en = sub["error_numbers"]
        f_err = find_fact("fehler")
        if sk["tactics"] >= 62 and sk["positional"] >= 62:
            txt = (f"Im Mittelspiel beidseitig stark (Taktik {round(sk['tactics'])}, Ruhig {round(sk['positional'])}) – "
                   f"Druck über Eröffnungs-Überraschung, Endspiel oder Uhr aufbauen.")
        elif sk["tactics"] <= 42 and sk["positional"] <= 42:
            txt = (f"Im Mittelspiel beidseitig anfällig (Taktik {round(sk['tactics'])}, Ruhig {round(sk['positional'])}) – "
                   f"früh aus bekannten Bahnen lösen und praktisch spielen.")
        elif sk["tactics"] + 10 < sk["positional"]:
            txt = f"Positionell stabiler als taktisch (Taktik {round(sk['tactics'])} vs. Ruhig {round(sk['positional'])}) – konkret und scharf halten."
        elif sk["positional"] + 10 < sk["tactics"]:
            txt = f"Taktisch stärker als positionell (Taktik {round(sk['tactics'])} vs. Ruhig {round(sk['positional'])}) – ruhig und prophylaktisch steuern."
        elif pn.get("oob_factor") is not None and pn["oob_factor"] >= 2.0:
            txt = f"Deutlicher Abfall nach der Eröffnung (Out-of-Book-Faktor {num(pn['oob_factor'], 2)}×) – früh aus bekannten Linien abbiegen."
        else:
            txt = f"Fehlerbild {num(en['errors_per_100'], 1)} Fehler/Patzer je 100 Züge bei {pct(en['accuracy_overall'], 1)} Genauigkeit."
        bullets.append({"label": "Mittelspiel", "text": txt, "evidence": [f_err] if f_err else []})

        # 3. Verwertung / Endspiel / Uhr
        ck = en["clock"]
        conv = en["conversion"]
        res = en["resilience"]
        f_cv = find_fact("verwertung")
        f_rs = find_fact("widerstand")
        if ck["games"] and ck.get("ratio") is not None and ck["ratio"] >= 1.5 and ck["trouble_games"] >= 2:
            txt = f"Zeitnot-anfällig ({ck['trouble_games']}/{ck['games']} Partien < 10 %, {num(ck['ratio'], 1)}× Fehlerfaktor) – praktisch Druck machen."
            ev = [f_err] if f_err else []
        elif conv["games"] >= 3 and conv["pct"] is not None and conv["pct"] < 60:
            txt = f"Lässt Vorteile liegen (nur {conv['won']}/{conv['games']} gewonnen) – zäh weiterspielen und Gegenspiel suchen."
            ev = [f_cv] if f_cv else []
        elif res["games"] >= 3 and res["pct"] is not None and res["pct"] < 35:
            txt = f"Verliert klar schlechtere Stellungen oft ({res['saved']}/{res['games']} gehalten) – bei Vorteil ruhig verwerten."
            ev = [f_rs] if f_rs else []
        elif sk["endgame"] <= 40:
            txt = f"Anfällig im Endspiel (Endspiel-Score {round(sk['endgame'])}) – Abwicklung in vereinfachte Stellungen suchen."
            ev = [f_err] if f_err else []
        else:
            txt = f"Im Endspiel belastbar (Endspiel-Score {round(sk['endgame'])}) – Damen lieber auf dem Brett halten."
            ev = [f_err] if f_err else []
        bullets.append({"label": "Druck & Endspiel", "text": txt, "evidence": ev})
    return bullets[:3]


def compact_plan_section(b: dict | None, d: dict) -> str:
    """Kompakter KI-Matchplan direkt unter dem Spielerprofil: maximal 3 Stichpunkte je Farbe."""
    sides = tuple((d.get("mode") or {}).get("sides") or ("as_white", "as_black"))
    is_auto = False
    cards = []
    for side in sides:
        sp = (b or {}).get(side) or {}
        if sp.get("bullets"):
            bullets = sp["bullets"][:3]
        elif sp.get("opening") or sp.get("plan") or sp.get("avoid"):
            bullets = _compact_bullets_from_legacy(sp)
        else:
            bullets = _auto_bullets(d, side)
            if bullets:
                is_auto = True
        if not bullets:
            continue
        is_w = side == "as_white"
        pip = "w" if is_w else "b"
        title = "Ich habe Weiß" if is_w else "Ich habe Schwarz"
        sub = "gegen sein Schwarz" if is_w else "gegen sein Weiß"
        dim_cls = "is-against-b" if is_w else "is-against-w"
        items = []
        for bl in bullets[:3]:
            lbl = f'<strong>{e(bl["label"])}:</strong> ' if bl.get("label") else ""
            ev = ev_buttons(bl.get("evidence"))
            items.append(f'<li class="cb-planbullet"><span>{lbl}{e(bl.get("text", ""))}{ev}</span></li>')
        cards.append(
            f'<article class="cb-plan-card cb-plan-card--{pip} {dim_cls}">'
            f'<div class="cb-plan-card__head"><span class="cb-colorpip cb-colorpip--{pip}"></span>'
            f'<span>{title}</span><span class="tb-meta">· {sub}</span></div>'
            f'<ul class="cb-planbullets">{"".join(items)}</ul>'
            f'</article>'
        )
    if not cards:
        return ""
    badge = '<span class="tb-badge tb-badge--secondary">Auto-Kurzplan</span>' if is_auto else ""
    cls = "cb-twocol" if len(cards) > 1 else ""
    inner = f'<div class="{cls}">{"".join(cards)}</div>' if cls else cards[0]
    return section("plan", "Matchplan", inner, badge)


def render_player(pdir: Path, with_me: bool = True) -> Path:
    """Report einer Stufe aus ihrem Datenordner (scout/, briefing[_ich-weiss]/, research/); der Report liegt im
    Spielerordner darueber. Die Stufe steht in dossier.mode."""
    d = read_json(pdir / "dossier.json")
    mode = P.stage((d.get("mode") or {}).get("name", "research"))
    if mode == "scout":
        from .scout import render_scout
        return render_scout(pdir, d)
    b = read_json(P.file(pdir, P.MATCHPLAN))
    viewer = read_json(pdir / "viewer.json", {})
    dna, _ = _get_dna(d)
    dna_view = "both"
    if dna:
        has_w, has_b = not dna["white"].get("empty"), not dna["black"].get("empty")
        dna_view = "both" if (has_w and has_b) else ("white" if has_w else "black")
    sections = [
        ("profil", "Spielerprofil", profile_section(d)),
        ("plan", "Matchplan", compact_plan_section(b, d)),
        ("eroeffnungen", "Eröffnungen", openings_section(d)),
        ("partien", "Partien", games_section(d, viewer)),
        ("phasen", "Spielphasen & Fehlerbild", phases_numbers_section(d)),
    ]
    root = P.player_root(pdir)
    if mode == "briefing":
        m = d["mode"]
        out = page(d, b, sections, payload_for(pdir, d, viewer, with_me), f"Briefing {d['identity']['display']} ({m['label']})",
                   P.report_path(root, "briefing", m.get("color")), "chess-opponent-briefing-medium", dna_view=dna_view)
        P.legacy_report(root, m.get("color")).unlink(missing_ok=True)
        return out
    return page(d, b, sections, payload_for(pdir, d, viewer, with_me), f"Recherche {d['identity']['display']}",
                P.report_path(root, "research"), dna_view=dna_view)
