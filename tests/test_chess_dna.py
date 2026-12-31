"""Offline-Tests fuer ChessDNA, Lichess-Divider-Phasen, Engine-need_alt und den verschlankten HTML-Report."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from chess_briefing import chess_dna as DNA, config, metrics  # noqa: E402
from chess_briefing.identify import Identity  # noqa: E402
from chess_briefing.modes import common as C, scout as S  # noqa: E402
from chess_briefing.openings import build_tree  # noqa: E402
from chess_briefing.render.html import render_player  # noqa: E402


def _make_game(sans: list[str], is_white: bool, score: float, gid: str, clocks: list[float] | None = None,
               date: str = "2026-06-01", opp_elo: int = 1800) -> dict:
    b = chess.Board()
    ucis = []
    for s in sans:
        ucis.append(b.push_san(s).uci())
    return {
        "id": gid, "white": "Test, Spieler" if is_white else "Gegner, A",
        "black": "Gegner, A" if is_white else "Test, Spieler",
        "result": "1-0" if (score == 1) == is_white else ("0-1" if (score == 0) == is_white else "1/2-1/2"),
        "date": date, "event": "Testturnier", "site": "", "round": "1",
        "white_elo": 1800, "black_elo": opp_elo, "eco": "", "opening_header": "",
        "time_control": "5400+30" if clocks else "", "sans": sans, "ucis": ucis,
        "clocks": clocks or [], "sources": ["Test"], "source_urls": [],
        "is_white": is_white, "player_score": score, "opponent": "Gegner, A",
        "opponent_elo": opp_elo, "player_elo": 1800,
    }


def _fake_positions(n_plies: int, white_loss_cp: int = 0, black_loss_cp: int = 0) -> list[dict]:
    """Erzeugt einfache Positionsbewertungen (ohne Engine)."""
    pos = []
    cp = 20
    for i in range(n_plies + 1):
        w = max(50, min(950, 500 + cp))
        pos.append({"cp": cp, "mate": None, "wdl": [w // 2, 1000 - w, (1000 - w) // 2] if cp >= 0
                    else [50, 500, 450], "best": None, "best_san": None, "pv": [], "depth": 12})
        # leichter Verlust je nach Ziehendem
        if i % 2 == 0:
            cp -= white_loss_cp
        else:
            cp += black_loss_cp
        cp = max(-600, min(600, cp))
    return pos


class LichessDivider(unittest.TestCase):
    def test_mixedness_and_phase_progression(self):
        b0 = chess.Board()
        self.assertEqual(metrics._mixedness(b0), 0)
        # Schneller Figurentausch fuehrt irgendwann in Mittelspiel/Endspiel
        sans = ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Bxc6", "dxc6",
                "d4", "exd4", "Qxd4", "Qxd4", "Nxd4", "Bd7", "Be3", "O-O-O",
                "Nc3", "Nf6", "O-O-O", "Bb4", "f3", "Rhe8", "Nde2"]
        b = chess.Board()
        ucis = [b.push_san(s).uci() for s in sans]
        phs = metrics.phases_for(ucis)
        self.assertEqual(phs[0], "Eröffnung")
        self.assertIn("Mittelspiel", phs)
        # Monotonie: nach Mittelspiel nie zurueck in Eroeffnung
        seen_mid = False
        for p in phs:
            if p != "Eröffnung":
                seen_mid = True
            self.assertFalse(seen_mid and p == "Eröffnung")

    def test_tree_max_ply_extended_to_12_moves(self):
        self.assertEqual(config.TREE_MAX_PLY, 24)


class ChessDNA(unittest.TestCase):
    def _sample_games_and_ann(self, with_clocks: bool = False):
        w_sans = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3", "d6",
                  "O-O", "O-O", "Re1", "a6", "Bb3", "Ba7", "h3", "h6", "Nbd2", "Be6",
                  "Nf1", "Qd7", "Ng3", "Rfe8", "Be3", "Bxe3", "Rxe3", "d5",
                  "exd5", "Nxd5", "Re1", "Nf4", "Bxe6", "Rxe6"]
        b_sans = ["d4", "Nf6", "c4", "g6", "Nc3", "Bg7", "e4", "d6", "Nf3", "O-O",
                  "Be2", "e5", "O-O", "Nc6", "d5", "Ne7", "b4", "Nh5", "Re1", "f5",
                  "Ng5", "Nf6", "f3", "h6", "Ne6", "Bxe6", "dxe6", "f4",
                  "Nd5", "c6", "Nxe7+", "Qxe7", "Qb3", "Qxe6"]
        short_sans = ["e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6", "Qxf7#"]
        clks = [5400 - i * 120 for i in range(len(w_sans))] if with_clocks else None
        games = [
            *[_make_game(w_sans, True, 1.0 if i % 2 == 0 else 0.5, f"w{i}", clks) for i in range(6)],
            *[_make_game(b_sans, False, 0.0 if i % 2 == 0 else 1.0, f"b{i}", clks) for i in range(6)],
            _make_game(short_sans, True, 1.0, "short1"),
        ]
        ann, pos = {}, {}
        for g in games:
            p = _fake_positions(len(g["ucis"]), white_loss_cp=10, black_loss_cp=15)
            pos[g["id"]] = p
            ann[g["id"]] = metrics.annotate_game(g, p)
        return games, ann, pos

    def test_wb_split_bounds_and_no_clock_fallback(self):
        ident = Identity(last="Test", first="Spieler")
        games, ann, pos = self._sample_games_and_ann(with_clocks=False)
        dna = DNA.build_chess_dna(ident, games, ann, pos)
        self.assertFalse(dna["meta"]["has_clock"])
        self.assertEqual(dna["meta"]["skill_meta"][5]["label"], "Zähigkeit")
        # Kurzpartie zaehlt in Ergebnisbilanz (7 Weiss-Partien), aber nicht in Stil-Basis (6)
        self.assertEqual(dna["white"]["n_analysed"], 7)
        self.assertEqual(dna["white"]["n_style_games"], 6)
        self.assertEqual(dna["black"]["n_analysed"], 6)
        for sub in (dna["overall"], dna["white"], dna["black"]):
            for v in sub["skills"].values():
                self.assertGreaterEqual(v, 10.0)
                self.assertLessEqual(v, 90.0)
            self.assertIn("primary_name", sub["archetype"])
            self.assertIsNone(sub["axes"]["pace_intuition"])
            self.assertIsNotNone(sub["phase_numbers"]["oob_factor"])
            self.assertGreater(sub["phase_numbers"]["oob_factor"], 0.0)

    def test_with_clocks_sets_resilience_and_clock_label(self):
        ident = Identity(last="Test", first="Spieler")
        games, ann, pos = self._sample_games_and_ann(with_clocks=True)
        dna = DNA.build_chess_dna(ident, games, ann, pos)
        self.assertTrue(dna["meta"]["has_clock"])
        self.assertEqual(dna["meta"]["skill_meta"][5]["label"], "Zähigkeit & Uhr")
        self.assertIsNotNone(dna["overall"]["axes"]["pace_intuition"])

    def test_tactics_and_positional_are_decoupled(self):
        """Beide Achsen muessen gleichzeitig hoch sein koennen (keine Nullsummen-Wippe)."""
        def mk_row(gid: str, tac: float, score: float, loss: float, cpl: float) -> dict:
            m = [{"loss": loss / 100.0, "cpl": cpl, "accuracy": 95.0, "live": True,
                  "exp_before": 0.5, "level": "", "phase": "Mittelspiel"} for _ in range(12)]
            return {
                "id": gid, "is_white": True, "score": score, "opp_elo": 1800,
                "plies": 50, "total_moves": 25, "style_ok": True, "family": "Test",
                "aggressive_opening": False, "early_queen_trade": False,
                "opposite_castling": False, "late_no_castle": False,
                "flank_pawn_storm": False, "had_sacrifice": False,
                "game_tactical": tac, "endgame_reached": False,
                "mid_move": 10, "end_move": None, "eval_volatility": 40.0,
                "eval_after_opening_cp": 20.0, "exp_after_opening": 0.52,
                "winning": False, "losing": False, "tipping": 0,
                "own_moves": m,
                "sharp_losses": [loss] * 6, "quiet_losses": [loss] * 6,
                "sharp_cpls": [cpl] * 6, "quiet_cpls": [cpl] * 6,
                "nd_losses": [loss] * 12, "nd_cpls": [cpl] * 12,
                "has_clock": False, "clock_moves": 0, "trouble": False,
                "opening_speed_ratio": None, "pace_ratio": None,
                "bn": 0, "mn": 0, "bz": 0, "mz": 0,
            }
        # Spieler gewinnt in scharfen UND ruhigen Partien mit sehr kleinem Verlust, in mittleren verliert er mit hohem Verlust
        rows = [
            *[mk_row(f"s{i}", 0.9, 1.0, 1.0, 10.0) for i in range(3)],
            *[mk_row(f"m{i}", 0.5, 0.0, 8.0, 90.0) for i in range(3)],
            *[mk_row(f"q{i}", 0.1, 1.0, 1.0, 10.0) for i in range(3)],
        ]
        sub = DNA._build_subset(rows, is_color=True)
        self.assertGreater(sub["skills"]["tactics"], 60.0)
        self.assertGreater(sub["skills"]["positional"], 60.0)

    def test_endgame_skill_ignores_early_queen_trade(self):
        """Frueher Damentausch darf Endspiel-Technik nicht beeinflussen (0 % Gewicht), nur endgame_affinity."""
        def mk_rows(early_qt: bool) -> list[dict]:
            rows = []
            for i in range(8):
                is_end = i < 4
                mid_m = [{"loss": 0.04, "cpl": 40.0, "accuracy": 85.0, "live": True,
                          "exp_before": 0.5, "level": "", "phase": "Mittelspiel"} for _ in range(8)]
                end_m = ([{"loss": 0.02, "cpl": 20.0, "accuracy": 92.0, "live": True,
                           "exp_before": 0.5, "level": "", "phase": "Endspiel"} for _ in range(8)]
                         if is_end else [])
                own = mid_m + end_m
                rows.append({
                    "id": f"g{i}", "is_white": True, "score": 1.0 if is_end else 0.0, "opp_elo": 1800,
                    "plies": 60, "total_moves": 30, "style_ok": True, "family": "Test",
                    "aggressive_opening": False, "early_queen_trade": (early_qt and is_end),
                    "opposite_castling": False, "late_no_castle": False,
                    "flank_pawn_storm": False, "had_sacrifice": False,
                    "game_tactical": 0.2 + 0.05 * i, "endgame_reached": is_end,
                    "mid_move": 10, "end_move": 22 if is_end else None, "eval_volatility": 40.0,
                    "eval_after_opening_cp": 0.0, "exp_after_opening": 0.5,
                    "winning": False, "losing": False, "tipping": 0,
                    "own_moves": own,
                    "sharp_losses": [4.0] * 4, "quiet_losses": [4.0] * 4,
                    "sharp_cpls": [40.0] * 4, "quiet_cpls": [40.0] * 4,
                    "nd_losses": [m["loss"] * 100.0 for m in own], "nd_cpls": [m["cpl"] for m in own],
                    "has_clock": False, "clock_moves": 0, "trouble": False,
                    "opening_speed_ratio": None, "pace_ratio": None,
                    "bn": 0, "mn": 0, "bz": 0, "mz": 0,
                })
            return rows
        sub_qt = DNA._build_subset(mk_rows(True), is_color=True)
        sub_no_qt = DNA._build_subset(mk_rows(False), is_color=True)
        self.assertEqual(sub_qt["skills"]["endgame"], sub_no_qt["skills"]["endgame"])
        self.assertGreater(sub_qt["axes"]["endgame_affinity"], sub_no_qt["axes"]["endgame_affinity"])


class SlimReportHTML(unittest.TestCase):
    def _section_ids(self, html: str) -> list[str]:
        return re.findall(r'<section[^>]*id="([^"]+)"', html)

    def test_research_report_has_exact_three_sections_and_dna_radar(self):
        ident = Identity(last="Test", first="Spieler")
        tc = ChessDNA()
        games, ann, pos = tc._sample_games_and_ann(with_clocks=True)
        dna = DNA.build_chess_dna(ident, games, ann, pos)
        trees = {"white": build_tree(games, True, {}), "black": build_tree(games, False, {})}
        d = {
            "generated": "2026-12-31T10:00", "identity": ident.to_dict(), "sources": [],
            "engine": "Stockfish 19",
            "data": {"games": len(games), "first": "2026-06-01", "last": "2026-06-01",
                     "older_than_stale": 0, "by_year": {"2026": len(games)}, "with_clock": 12},
            "color_stats": {"white": metrics.color_stats(games, ann, True),
                            "black": metrics.color_stats(games, ann, False)},
            "trees": trees, "repertoire": {}, "team": {}, "ratings": [], "rating_trend": {},
            "key_moments": [], "online": None, "time": {"games": 0},
            "games": [C.game_summary(g, ann[g["id"]]) for g in games],
            "facts": [], "profile": {"dna": dna, "teil": {}, "axes": {}, "type": {"name": "Allrounder"}},
        }
        viewer = {g["id"]: metrics.viewer_moves(g, ann[g["id"]]) for g in games}
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / ident.slug / "research"
            C.write_json_atomic(pdir / "dossier.json", d)
            C.write_json_atomic(pdir / "viewer.json", viewer)
            out = render_player(pdir)
            html = out.read_text(encoding="utf-8")
        self.assertEqual(self._section_ids(html), ["profil", "plan", "eroeffnungen", "partien", "phasen"])
        for removed in ('id="kern"', 'id="stellungen"', 'id="zeit"',
                        'id="form"', 'id="kennzahlen"', 'cb-dna-split', 'Schwächste Phase',
                        '?! / ? / ??', 'is-weak-val', '<span class="tb-meta">('):
            self.assertNotIn(removed, html)
        self.assertIn("cb-dna-radar", html)
        self.assertIn("dna-poly--w", html)
        self.assertIn("dna-poly--b", html)
        self.assertIn("cb-dna-stack", html)
        self.assertIn("cb-planbullets", html)
        self.assertIn("Auto-Kurzplan", html)
        self.assertIn("Gesamtübersicht", html)
        self.assertNotIn("W vs. S", html)
        self.assertNotIn('class="cb-headline"', html)
        self.assertNotIn("Er hat Weiß:", html)
        self.assertNotIn("Er hat Schwarz:", html)
        self.assertIn("cb-arch-dropdown", html)
        self.assertIn("Alle 6 Spielertypen im Überblick", html)
        for arch in DNA.ARCHETYPES.values():
            self.assertIn(arch["name"], html)
        self.assertNotIn("Partiesegmente (angelehnt an Lichess)", html)
        self.assertIn("Mittelspiel ab Ø Zug", html)
        self.assertIn("Average Centipawn Loss", html)
        self.assertIn("Fehler/100 Züge", html)
        self.assertIn("Bauern/Zug)", html)
        self.assertNotIn("Stellung nach Eröffnung", html)
        self.assertIn("Spielphasen &amp; Fehlerbild", html)
        self.assertIn("Ungenauigkeit / Fehler / Patzer", html)
        self.assertIn("Zeitnot (&lt; 10 % Restzeit, Vergleich zu Normalzeit)", html)
        self.assertIn("0 von 6 Partien", html)
        self.assertNotIn("kleine Stichprobe", html)
        self.assertIn("errorPlies", html)
        self.assertIn("cb-nodeinfo", html)
        self.assertIn("cb-move__ev", html)
        self.assertRegex(html, r"Out-of-Book-Sprung \(Fehler Mittelspiel ÷ Eröffnung\)</td><td[^>]*>\d+,\d-mal vs\. Eröffnung</td>")

    def test_compact_matchplan_validation_and_render(self):
        from chess_briefing.validate import validate_briefing
        d = {
            "facts": [{"id": "F1", "text": "Mit Schwarz 10 Partien.", "scope": "black"},
                      {"id": "F2", "text": "Mit Weiß 10 Partien.", "scope": "white"}],
            "key_moments": [], "online": {"active": False},
        }
        good = {
            "as_white": {"bullets": [{"label": "Eröffnung", "text": "Früh testen.", "evidence": ["F1"]}] * 3},
            "as_black": {"bullets": [{"label": "Eröffnung", "text": "Aktiv antworten.", "evidence": ["F2"]}] * 2},
        }
        probs, warns = validate_briefing(good, d)
        self.assertEqual(probs, [])
        self.assertEqual(warns, [])
        too_many = {
            "as_white": {"bullets": [{"label": "X", "text": "Zuviel.", "evidence": ["F1"]}] * 4},
            "as_black": {"bullets": [{"label": "Y", "text": "Ok.", "evidence": ["F2"]}]},
        }
        probs2, _ = validate_briefing(too_many, d)
        self.assertTrue(any("höchstens 3" in p for p in probs2))
        # Render mit KI-matchplan.json -> kein Auto-Kurzplan-Badge
        ident = Identity(last="Test", first="Spieler")
        tc = ChessDNA()
        games, ann, pos = tc._sample_games_and_ann(with_clocks=True)
        dna = DNA.build_chess_dna(ident, games, ann, pos)
        trees = {"white": build_tree(games, True, {}), "black": build_tree(games, False, {})}
        rd = {
            "generated": "2026-12-31T10:00", "identity": ident.to_dict(), "sources": [],
            "engine": "Stockfish 19",
            "data": {"games": len(games), "first": "2026-06-01", "last": "2026-06-01",
                     "older_than_stale": 0, "by_year": {"2026": len(games)}, "with_clock": 12},
            "color_stats": {"white": metrics.color_stats(games, ann, True),
                            "black": metrics.color_stats(games, ann, False)},
            "trees": trees, "repertoire": {}, "team": {}, "ratings": [], "rating_trend": {},
            "key_moments": [], "online": None, "time": {"games": 0},
            "games": [C.game_summary(g, ann[g["id"]]) for g in games],
            "facts": d["facts"], "profile": {"dna": dna, "teil": {}, "axes": {}, "type": {"name": "Allrounder"}},
        }
        viewer = {g["id"]: metrics.viewer_moves(g, ann[g["id"]]) for g in games}
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / ident.slug / "research"
            C.write_json_atomic(pdir / "dossier.json", rd)
            C.write_json_atomic(pdir / "viewer.json", viewer)
            C.write_json_atomic(pdir / "matchplan.json", good)
            html = render_player(pdir).read_text(encoding="utf-8")
        self.assertEqual(self._section_ids(html), ["profil", "plan", "eroeffnungen", "partien", "phasen"])
        self.assertNotIn("Auto-Kurzplan", html)
        self.assertIn("Früh testen.", html)
        self.assertIn("Aktiv antworten.", html)
        # JSON payload valid
        m = re.search(r'<script id="cb-data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(len(payload["games"]), len(games))

    def test_scout_report_also_has_exact_three_sections(self):
        ident = Identity(last="Morphy", first="Paul")
        gs = [_make_game(["e4", "e5", "Nf3", "Nc6"], True, 1.0, "g1"),
              _make_game(["e4", "c5", "Nf3", "d6"], False, 0.5, "g2")]
        d, viewer = S.build_scout(ident, gs, [], {}, [], "white")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / ident.slug / "scout"
            C.write_json_atomic(out / "dossier.json", d)
            C.write_json_atomic(out / "viewer.json", viewer)
            html = render_player(out).read_text(encoding="utf-8")
        self.assertEqual(self._section_ids(html), ["profil", "eroeffnungen", "partien"])
        self.assertIn("Schnellcheck", html)


class StageBTokenMinimization(unittest.TestCase):
    def test_slim_brief_keeps_all_facts_and_removes_redundant_bloat(self):
        from chess_briefing.dossier import write_brief
        ident = Identity(last="Test", first="Spieler")
        tc = ChessDNA()
        games, ann, pos = tc._sample_games_and_ann(with_clocks=True)
        dna = DNA.build_chess_dna(ident, games, ann, pos)
        trees = {"white": build_tree(games, True, {}), "black": build_tree(games, False, {})}
        d = {
            "generated": "2026-12-31T10:00", "identity": ident.to_dict(),
            "engine": {"name": "Stockfish 19", "depth": 16, "shallow_depth": 12},
            "data": {"games": len(games), "first": "2026-06-01", "last": "2026-06-01", "with_clock": 12},
            "facts": [{"id": "F1", "scope": "black", "topic": "ergebnis", "text": "Mit Schwarz 6 Partien."},
                      {"id": "F2", "scope": "white", "topic": "ergebnis", "text": "Mit Weiß 7 Partien."}],
            "profile": {"dna": dna},
            "trees": trees,
            "key_moments": [{"id": "K1", "white": "A", "black": "B", "date": "2026-06-01",
                             "move_no": 12, "san": "Nf3", "level": "blunder", "phase": "Mittelspiel",
                             "best_san": "d4", "pv": ["d4"], "exp_before": 0.5, "exp_after": 0.1,
                             "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"}],
            "deviations": [{"fact": "F1", "line": "1.e4 e5", "best": "d4", "opening": "Test"}],
            "online": None,
        }
        with tempfile.TemporaryDirectory() as tmp:
            slim_p = Path(tmp) / "slim.md"
            full_p = Path(tmp) / "full.md"
            write_brief(d, slim_p, slim=True)
            write_brief(d, full_p, slim=False)
            slim_txt = slim_p.read_text(encoding="utf-8")
            full_txt = full_p.read_text(encoding="utf-8")
        self.assertIn("**F1**", slim_txt)
        self.assertIn("**F2**", slim_txt)
        self.assertIn("Schach-DNA-Profil", slim_txt)
        self.assertIn("Tendenz:", slim_txt)
        self.assertIn("Zahlenregel:", slim_txt)
        self.assertIn("Stilregel:", slim_txt)
        self.assertIn("Eröffnungs-Stammbaum (wiederkehrende Linien)", slim_txt)
        self.assertNotIn("## Schlüsselstellungen", slim_txt)
        self.assertNotIn("## Erste Eröffnungsungenauigkeiten", slim_txt)
        self.assertNotIn("FEN `", slim_txt)
        self.assertLess(len(slim_txt), len(full_txt))

    def test_single_shot_llm_plan_validates_and_repairs(self):
        from unittest import mock
        from chess_briefing import llm_plan
        ident = Identity(last="Test", first="Spieler")
        tc = ChessDNA()
        games, ann, pos = tc._sample_games_and_ann(with_clocks=True)
        dna = DNA.build_chess_dna(ident, games, ann, pos)
        trees = {"white": build_tree(games, True, {}), "black": build_tree(games, False, {})}
        d = {
            "generated": "2026-12-31T10:00", "identity": ident.to_dict(), "sources": [],
            "engine": {"name": "Stockfish 19", "depth": 16, "shallow_depth": 12},
            "data": {"games": len(games), "analysed": len(games), "first": "2026-06-01",
                     "last": "2026-06-01", "older_than_stale": 0, "by_year": {"2026": len(games)}, "with_clock": 12},
            "color_stats": {"white": metrics.color_stats(games, ann, True),
                            "black": metrics.color_stats(games, ann, False)},
            "trees": trees, "repertoire": {}, "team": {}, "ratings": [], "rating_trend": {},
            "key_moments": [], "online": None, "time": {"games": 0},
            "games": [C.game_summary(g, ann[g["id"]]) for g in games],
            "facts": [{"id": "F1", "scope": "black", "topic": "ergebnis", "text": "Mit Schwarz 6 Partien."},
                      {"id": "F2", "scope": "white", "topic": "ergebnis", "text": "Mit Weiß 7 Partien."}],
            "profile": {"dna": dna, "facts": []},
        }
        viewer = {g["id"]: metrics.viewer_moves(g, ann[g["id"]]) for g in games}
        good_plan = {
            "as_white": {"bullets": [
                {"label": "Eröffnung", "text": "Früh prüfen.", "evidence": ["F1"]},
                {"label": "Mittelspiel", "text": "Aktiv spielen.", "evidence": ["F1"]},
                {"label": "Druck & Endspiel", "text": "Konsequent bleiben.", "evidence": ["F1"]},
            ]},
            "as_black": {"bullets": [
                {"label": "Eröffnung", "text": "Aktiv antworten.", "evidence": ["F2"]},
                {"label": "Mittelspiel", "text": "Sicher halten.", "evidence": ["F2"]},
                {"label": "Druck & Endspiel", "text": "Zäh verteidigen.", "evidence": ["F2"]},
            ]},
        }
        bad_plan = json.loads(json.dumps(good_plan))
        bad_plan["as_white"]["bullets"][0]["evidence"] = ["F2"]  # Perspektivfehler

        with tempfile.TemporaryDirectory() as tmp:
            old_dir = config.PLAYERS_DIR
            config.PLAYERS_DIR = Path(tmp)
            try:
                pdir = Path(tmp) / ident.slug / "research"
                C.write_json_atomic(pdir / "dossier.json", d)
                C.write_json_atomic(pdir / "viewer.json", viewer)
                calls = []

                def fake_call(provider, model, key, sys_p, usr_p, sides, online_active):
                    calls.append(usr_p)
                    if len(calls) == 1:
                        return bad_plan, {"input_tokens": 900, "output_tokens": 180, "total_tokens": 1080}
                    return good_plan, {"input_tokens": 1100, "output_tokens": 180, "total_tokens": 1280}

                with mock.patch.object(llm_plan, "has_api_key", return_value=("gemini", "gemini-2.5-flash")), \
                        mock.patch.object(llm_plan, "_get_credentials", return_value=("gemini", "gemini-2.5-flash", "fake")), \
                        mock.patch.object(llm_plan, "_call_provider", side_effect=fake_call):
                    rc = llm_plan.generate_plan(ident.slug, fallback_auto=False, render_html=True)
                self.assertEqual(rc, 0)
                self.assertEqual(len(calls), 2)
                self.assertIn("Perspektivfehler", calls[1])
                saved = json.loads((pdir / "matchplan.json").read_text(encoding="utf-8"))
                self.assertIn("_evidence_snapshot", saved)
                self.assertTrue((Path(tmp) / ident.slug / f"research_{ident.slug}.html").exists())
            finally:
                config.PLAYERS_DIR = old_dir


if __name__ == "__main__":
    unittest.main()
