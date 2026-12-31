"""Steckbrief der Stufe scout-fast (ohne Engine): exakt dieselben 3 Abschnitte wie der Hauptreport."""
from __future__ import annotations

from pathlib import Path

from .. import paths as P
from ..util import read_json
from .html import COL, e, ev_buttons, games_section, openings_section, page, payload_for, pct, section, stat, wdl_bar


def scout_profile_section(d: dict, order: list[str]) -> str:
    """Kompaktes Spielerprofil ohne Engine: Ergebnisse + wichtigste Linien je Farbe."""
    cards = []
    for col in order:
        c = d["color_stats"][col]
        if not c["games"]:
            continue
        tiles = "".join([
            stat("Partien", str(c["games"])),
            stat("Score", pct(c["score_pct"])),
            stat("Ø Elo Gegner", e(c["avg_opp_elo"] or "–")),
            stat("Performance", e(c["performance"] or "–")),
        ])
        lines = d["repertoire"].get(f"{col}_lines", [])[:4]
        rows = "".join(
            f'<tr><td><span class="cb-line">{e(x["line"])}</span>'
            f'<div class="tb-meta">{e(x["eco"])} {e(x["name"])}</div></td>'
            f'<td class="num">{x["n"]}×</td><td class="num">{pct(x["score_pct"])}</td>'
            f'<td>{ev_buttons([x["fact"]])}</td></tr>'
            for x in lines
        )
        rep_tbl = (
            f'<div class="tb-table-wrap"><table class="tb-table cb-table"><thead><tr><th>Häufigste Linien</th>'
            f'<th class="num">n</th><th class="num">Score</th><th></th></tr></thead><tbody>{rows}</tbody></table></div>'
            if rows else ""
        )
        cards.append(
            f'<div class="cb-figure"><div class="cb-colhead"><span class="cb-colorpip cb-colorpip--{col[0]}"></span>'
            f'Er hat {COL[col]}</div>{wdl_bar(c["w"], c["d"], c["l"])}<div class="cb-tiles">{tiles}</div>{rep_tbl}</div>'
        )
    if not cards:
        return ""
    note = ('<p class="cb-note">Schnellcheck ohne Engine: für das Schach-DNA-Spinnennetz sowie Spielphasen- und '
            'Fehlerwerte bitte <code>brief</code> oder <code>prepare</code> ausführen.</p>')
    return section("profil", "Spielerprofil", f'<div class="cb-twocol">{"".join(cards)}</div>{note}')


def render_scout(pdir: Path, d: dict) -> Path:
    viewer = read_json(pdir / "viewer.json", {})
    b = d.get("briefing") or {}
    opp = d["mode"]["opponent_color"]          # None = beide Farben gleichrangig
    order = [opp, "white" if opp == "black" else "black"] if opp else ["white", "black"]
    sections = [
        ("profil", "Spielerprofil", scout_profile_section(d, order)),
        ("eroeffnungen", "Eröffnungen", openings_section(d)),
        ("partien", "Partien", games_section(d, viewer)),
    ]
    return page(d, b, sections, payload_for(pdir, d, viewer, with_me=False), f"Steckbrief {d['identity']['display']}",
                P.report_path(P.player_root(pdir), "scout"), "chess-opponent-scout-fast")
