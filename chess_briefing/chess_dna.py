"""Schach-DNA (Prep) Spielerprofil (reines Python + python-chess, ohne numpy/sklearn).

Bestimmt aus den annotierten Partien eines Spielers 6 entkoppelte Kompetenz-Scores
(10..90 über eine tanh-Kurve relativ zum eigenen Niveau), 4 Stil-Achsen (-100..+100)
und 6 Archetypen per Softmax – getrennt für Weiß und Schwarz.

Wichtige Designentscheidungen:
  * Kurzpartien (< 10 volle Züge) fließen in die Ergebnisbilanz, nicht in Stil/Phasen.
  * Win%-Loss (WDL) begrenzt Ausreißer in bereits entschiedenen Stellungen (+8 -> +4).
  * Taktik-Schärfe und Ruhige Position sind unabhängig voneinander (eigene Referenzwerte,
    kein Out-of-Book-Drop in Taktik, kein Endspiel-Drop in Ruhig).
  * Endspiel-Technik wertet ausschließlich echte Endspiele (<= 6 Figuren), kein früher Damentausch.
  * Opfer erfordern Engine-Kompensation gegenüber dem reinen Materialrückstand, damit schlichte
    Einsteller nicht als Opfer gezählt werden.
  * Empirical-Bayes-Glättung stabilisiert kleine Stichproben bei Verwertung und Zähigkeit.
  * Zähigkeit basiert zu 100 % auf der geretteten Punktquote nach Rückstand (ohne Uhrkomponente).
  * Vertrauens-Ampel je Farbe: Belastbar (>= 20), Tendenz (10–19), Dünn (< 10).
"""
from __future__ import annotations

import math
import statistics as st
from collections import Counter
from typing import Any

import chess

from .metrics import PHASES

SKILL_META: list[tuple[str, str, tuple[str, ...]]] = [
    ("opening", "Eröffnung", ("Eröffnung",)),
    ("tactics", "Taktik-Schärfe", ("Taktik-", "Schärfe")),
    ("positional", "Ruhige Position", ("Ruhige", "Position")),
    ("endgame", "Endspiel-Technik", ("Endspiel-", "Technik")),
    ("conversion", "Vorteils-Verwertung", ("Vorteils-", "Verwertung")),
    ("resilience", "Zähigkeit", ("Zähigkeit",)),
]

AXIS_META: list[tuple[str, str, str]] = [
    ("aggression", "Ruhe & Kontrolle", "Chaos & Königsangriff"),
    ("endgame_affinity", "Damen-Mittelspiel", "Endspiel-Drang"),
    ("theory_narrow", "Kreativ & Breit", "Schmale Theorie"),
    ("risk_taking", "Sicherheit & Solide", "Kompromissloses Risiko"),
]

ARCHETYPES: dict[str, dict[str, Any]] = {
    "brandstifter": {
        "name": "Der Taktische Brandstifter",
        "short": "Brandstifter",
        "tagline": "Sucht offene Schlagabtausche, Königsangriffe, Flankenstürme und Opfer-Komplikationen.",
        "axes_ideal": {"aggression": 68.0, "endgame_affinity": -58.0, "theory_narrow": -18.0, "risk_taking": 58.0},
        "skills_ideal": {"opening": 56.0, "tactics": 76.0, "positional": 36.0, "endgame": 42.0, "conversion": 55.0, "resilience": 48.0},
    },
    "anakonda": {
        "name": "Die Endspiel-Anakonda",
        "short": "Anakonda",
        "tagline": "Zermürbt Gegner geduldig über Abtausch, Strukturvorteile und lange technische Endspiele.",
        "axes_ideal": {"aggression": -55.0, "endgame_affinity": 68.0, "theory_narrow": 15.0, "risk_taking": -25.0},
        "skills_ideal": {"opening": 55.0, "tactics": 46.0, "positional": 70.0, "endgame": 74.0, "conversion": 76.0, "resilience": 62.0},
    },
    "theorie_scharfschuetze": {
        "name": "Der Theorie-Scharfschütze",
        "short": "Theorie-Spezialist",
        "tagline": "Spielt ein schmales, einstudiertes Stammrepertoire mit präzisen, sattelfesten Eröffnungszügen.",
        "axes_ideal": {"aggression": -15.0, "endgame_affinity": 18.0, "theory_narrow": 70.0, "risk_taking": -10.0},
        "skills_ideal": {"opening": 78.0, "tactics": 48.0, "positional": 60.0, "endgame": 48.0, "conversion": 58.0, "resilience": 50.0},
    },
    "konterspieler": {
        "name": "Der Pragmatische Konterspieler",
        "short": "Konterspieler",
        "tagline": "Baut zähe Festungen, vermeidet unnötiges Risiko und bestraft gegnerisches Überziehen.",
        "axes_ideal": {"aggression": -58.0, "endgame_affinity": 12.0, "theory_narrow": 15.0, "risk_taking": -62.0},
        "skills_ideal": {"opening": 58.0, "tactics": 44.0, "positional": 68.0, "endgame": 56.0, "conversion": 62.0, "resilience": 78.0},
    },
    "tempo_jaeger": {
        "name": "Der Intuitive Tempo-Jäger",
        "short": "Tempo-Jäger",
        "tagline": "Setzt Gegner über Entwicklungsvorsprung, Initiative und praktische Entscheidungen früh unter Druck.",
        "axes_ideal": {"aggression": 22.0, "endgame_affinity": -35.0, "theory_narrow": 15.0, "risk_taking": 25.0},
        "skills_ideal": {"opening": 52.0, "tactics": 60.0, "positional": 55.0, "endgame": 52.0, "conversion": 58.0, "resilience": 58.0},
    },
    "universalist": {
        "name": "Der Chamäleon-Universalist",
        "short": "Universalist",
        "tagline": "Breites, unberechenbares Repertoire ohne einseitige Festlegung; flexibel in jedem Stellungstyp.",
        "axes_ideal": {"aggression": 5.0, "endgame_affinity": 5.0, "theory_narrow": -68.0, "risk_taking": 8.0},
        "skills_ideal": {"opening": 65.0, "tactics": 58.0, "positional": 58.0, "endgame": 56.0, "conversion": 70.0, "resilience": 62.0},
    },
}

_AGGRESSIVE_KEYWORDS = (
    "gambit", "stafford", "englund", "morra", "albin", "budapest", "benko", "volga",
    "benoni", "dutch", "king's indian", "grunfeld", "grünfeld", "sicilian", "alekhine",
    "scandinavian", "pirc", "modern defense", "vienna", "halloween", "nakhmanson",
    "rousseau", "fried liver", "traxler", "evans", "smith-morra", "blackmar",
    "danish", "latvian", "elephant", "schliemann", "bodo", "wade", "larsen",
    "bird", "grob", "polish", "orangutan",
)

MIN_STYLE_PLIES = 18     # < 10 volle Züge: nur in Ergebnisbilanz, nicht in Stil/Phasen
COLOR_SPLIT_GAP = 18.0   # >= 18 Punkte Differenz auf einer Kompetenzachse gilt als Farb-Split

# --- Kalibrierte Referenzwerte (50 Punkte = unauffälliger Normalwert) ---
REF_OPENING_RATIO = 0.68      # Eröffnungszüge haben durch Theorie im Schnitt ~32 % weniger Verlust
REF_SHARP_RATIO = 1.15        # In taktisch scharfen Partien sind ~15 % mehr Fehler normal
REF_QUIET_RATIO = 0.85        # In ruhigen Partien sind ~15 % weniger Fehler normal
REF_CONVERSION = 0.70         # Typische Gewinnquote ab klarer Führung (>= 80 % Erwartungswert)
REF_SWINDLE = 0.24            # Typische gerettete Punktquote nach Rückstand (<= 20 % Erwartungswert)
PRIOR_SUBSET_WEIGHT = 2.0     # Glättungsgewicht für Score-Abweichungen in Teilmengen
PRIOR_EXTREME_WEIGHT = 3.0    # Glättungsgewicht für seltene Gewinn-/Verlust-Situationen


# --- Helfer ---
def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _lin_scale(val: float | None, lo: float, hi: float, out_lo: float = -100.0, out_hi: float = 100.0,
               default: float = 0.0) -> float:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    if abs(hi - lo) < 1e-9:
        return (out_lo + out_hi) / 2.0
    t = _clamp((val - lo) / (hi - lo), 0.0, 1.0)
    return out_lo + t * (out_hi - out_lo)


def _smooth_score(z: float, center: float = 50.0, span: float = 40.0, lo: float = 10.0, hi: float = 90.0) -> float:
    return round(_clamp(center + span * math.tanh(z), lo, hi), 1)


def _mean(vals: list[float]) -> float | None:
    return st.mean(vals) if vals else None


def _is_aggressive_opening(eco: str, opening_name: str) -> bool:
    name_l = (opening_name or "").lower()
    if any(k in name_l for k in _AGGRESSIVE_KEYWORDS):
        return True
    eco = (eco or "").upper()
    if len(eco) >= 3:
        letter = eco[0]
        try:
            num = int(eco[1:3])
        except ValueError:
            return False
        if (letter == "B" and 20 <= num <= 99) or (letter == "E" and 60 <= num <= 99):
            return True
        if (letter == "A" and 80 <= num <= 99) or (letter == "C" and 20 <= num <= 39):
            return True
    return False


def _non_pawn_imbalance(board: chess.Board) -> bool:
    def sig(c):
        return (
            chess.popcount(board.pieces_mask(chess.QUEEN, c)),
            chess.popcount(board.pieces_mask(chess.ROOK, c)),
            chess.popcount(board.pieces_mask(chess.BISHOP, c)) + chess.popcount(board.pieces_mask(chess.KNIGHT, c)),
        )
    return sig(chess.WHITE) != sig(chess.BLACK)


def _material(board: chess.Board, color: chess.Color) -> int:
    return (
        chess.popcount(board.pieces_mask(chess.PAWN, color))
        + 3 * (chess.popcount(board.pieces_mask(chess.KNIGHT, color))
               + chess.popcount(board.pieces_mask(chess.BISHOP, color)))
        + 5 * chess.popcount(board.pieces_mask(chess.ROOK, color))
        + 9 * chess.popcount(board.pieces_mask(chess.QUEEN, color))
    )


def _shannon_entropy_norm(counts: Counter[str], max_bins: int = 10) -> float:
    total = sum(counts.values())
    if total <= 1 or len(counts) <= 1:
        return 0.0
    ent = -sum((c / total) * math.log2(c / total) for c in counts.values() if c > 0)
    max_ent = math.log2(min(total, max_bins))
    return min(1.0, ent / max(max_ent, 1e-6))


def _smoothed_vs_baseline(sub: list[dict], baseline: float, prior_weight: float = 2.0) -> float:
    sub_s = [g["score"] for g in sub if g["score"] is not None]
    if not sub_s:
        return 0.0
    s_avg = (sum(sub_s) + prior_weight * baseline) / (len(sub_s) + prior_weight)
    return s_avg - baseline


def _confidence_badge(n_analysed: int) -> dict[str, str]:
    if n_analysed >= 20:
        return {"level": "Belastbar", "badge": "tb-badge--success"}
    if n_analysed >= 10:
        return {"level": "Tendenz", "badge": "tb-badge--secondary"}
    return {"level": "Dünn", "badge": "tb-badge--warning"}


# --- Partie-Extraktion ---
def _extract_game(g: dict, a: dict) -> dict:
    """Extrahiert alle Schach-DNA-Merkmale einer bereits annotierten Partie."""
    moves = a["moves"]
    is_white = bool(g["is_white"])
    player_color = chess.WHITE if is_white else chess.BLACK
    opp_color = not player_color
    sign = 1 if is_white else -1
    ucis = g["ucis"]
    total_plies = len(ucis)
    total_moves = (total_plies + 1) // 2
    board = chess.Board()

    player_castled_ply = None
    player_castle_side = None
    opp_castle_side = None
    captures_10_35 = checks_10_35 = plies_10_35 = 0
    imbalance_plies = 0
    sacrifice_streak = 0
    had_sacrifice = False
    pawn_storm = False

    sharp_losses: list[float] = []
    quiet_losses: list[float] = []
    sharp_cpls: list[float] = []
    quiet_cpls: list[float] = []
    nd_losses: list[float] = []
    nd_cpls: list[float] = []

    mid_move = end_move = None
    endgame_reached = False
    eval_after_opening_cp = None
    exp_after_opening = a.get("exp_after_opening")

    for i, m in enumerate(moves):
        ply_no = i + 1
        ph = m["phase"]
        if mid_move is None and ph != "Eröffnung":
            mid_move = m["move_no"]
            eval_after_opening_cp = max(-600.0, min(600.0, m["cp_before"] * sign))
        if end_move is None and ph == "Endspiel":
            end_move = m["move_no"]
            endgame_reached = True

        mv = chess.Move.from_uci(ucis[i])
        is_cap = board.is_capture(mv)
        is_castle = board.is_castling(mv)
        is_ks = is_castle and chess.square_file(mv.to_square) == 6
        is_qs = is_castle and chess.square_file(mv.to_square) == 2
        imb_before = _non_pawn_imbalance(board)
        in_check_before = board.is_check()
        n_legal_caps = (sum(1 for lmv in board.legal_moves if board.is_capture(lmv))
                        if m["own"] and ph == "Mittelspiel" and 0.05 <= m["exp_before"] <= 0.95 else 0)

        board.push(mv)
        gives_check = board.is_check()

        # Eigene nicht-entschiedene Züge für relative Partie-Fehlerquoten
        if m["own"] and 0.05 <= m["exp_before"] <= 0.95:
            nd_losses.append(m["loss"] * 100.0)
            nd_cpls.append(min(500.0, float(m["cpl"])))

        # Scharf vs. Ruhig nur anhand von Merkmalen VOR dem Zug messen,
        # damit eigene Fehler die Stellungsklassifikation nicht verzerren.
        if m["own"] and ph == "Mittelspiel" and 0.05 <= m["exp_before"] <= 0.95:
            is_sharp = in_check_before or n_legal_caps >= 4 or imb_before
            loss_pct = m["loss"] * 100.0
            cpl_val = min(500.0, float(m["cpl"]))
            if is_sharp:
                sharp_losses.append(loss_pct)
                sharp_cpls.append(cpl_val)
            else:
                quiet_losses.append(loss_pct)
                quiet_cpls.append(cpl_val)

        if is_castle:
            side = "K" if is_ks else "Q"
            if m["own"] and player_castled_ply is None:
                player_castled_ply = ply_no
                player_castle_side = side
            elif not m["own"] and opp_castle_side is None:
                opp_castle_side = side

        if 19 <= ply_no <= 70:
            plies_10_35 += 1
            captures_10_35 += is_cap
            checks_10_35 += gives_check

        if 15 <= ply_no <= 60:
            if _non_pawn_imbalance(board):
                imbalance_plies += 1
            deficit = _material(board, opp_color) - _material(board, player_color)
            cp_after = m.get("cp_after")
            if deficit >= 1 and cp_after is not None:
                # Bei 1 Bauer Rückstand (-100 cp) verlangt die Engine mind. -45 cp,
                # bei einer Leichtfigur (-300 cp) greift das -150-cp-Plateau.
                # Ein schlichter Einsteller ohne Kompensation fällt deutlich tiefer und zählt nicht als Opfer.
                player_cp_after = float(cp_after) * sign
                comp_floor = max(-150.0, -deficit * 100.0 + 55.0)
                if player_cp_after >= comp_floor:
                    sacrifice_streak += 1
                    if sacrifice_streak >= 3:
                        had_sacrifice = True
                else:
                    sacrifice_streak = 0
            else:
                sacrifice_streak = 0

        if ply_no <= 40 and not pawn_storm:
            files = [6, 7] + ([0, 1] if opp_castle_side == "Q" else [])
            for sq in board.pieces(chess.PAWN, player_color):
                f = chess.square_file(sq)
                if f in files:
                    r = chess.square_rank(sq)
                    opp_flank = (
                        (f in (6, 7) and opp_castle_side == "K" and player_castle_side != "K")
                        or (f in (0, 1) and opp_castle_side == "Q" and player_castle_side != "Q")
                    )
                    if is_white and (r >= 4 or (r >= 3 and opp_flank)):
                        pawn_storm = True
                        break
                    if not is_white and (r <= 3 or (r <= 4 and opp_flank)):
                        pawn_storm = True
                        break

    if eval_after_opening_cp is None and moves:
        eval_after_opening_cp = max(-600.0, min(600.0, moves[-1]["cp_after"] * sign))

    denom = max(plies_10_35, 10)
    captures_per_30 = captures_10_35 / denom * 30.0
    checks_per_30 = checks_10_35 / denom * 30.0
    imbalance_rate = imbalance_plies / max(min(total_plies, 60) - 14, 1)

    own = [m for m in moves if m["own"]]
    swings = [min(400.0, abs(m["cp_after"] - m["cp_before"])) for m in moves if 19 <= m["ply"] <= 60]

    game_tactical = (
        0.35 * min(captures_per_30 / 12.0, 1.5)
        + 0.30 * min(checks_per_30 / 4.0, 1.5)
        + 0.20 * min(imbalance_rate / 0.6, 1.5)
        + 0.15 * (1.0 if had_sacrifice else 0.0)
    )
    qt_move = a.get("queen_trade_move")
    return {
        "id": g["id"], "is_white": is_white, "score": g.get("player_score"),
        "opp_elo": g.get("opponent_elo"), "plies": total_plies, "total_moves": total_moves,
        "style_ok": total_plies >= MIN_STYLE_PLIES,
        "family": a.get("family") or "Unbekannt",
        "aggressive_opening": _is_aggressive_opening(a.get("eco", ""), a.get("opening", "")),
        "early_queen_trade": qt_move is not None and qt_move <= 22,
        "opposite_castling": bool(player_castle_side and opp_castle_side and player_castle_side != opp_castle_side),
        "late_no_castle": player_castled_ply is None or player_castled_ply > 30,
        "flank_pawn_storm": pawn_storm,
        "had_sacrifice": had_sacrifice,
        "game_tactical": game_tactical,
        "endgame_reached": endgame_reached,
        "mid_move": mid_move, "end_move": end_move,
        "eval_volatility": _mean(swings),
        "eval_after_opening_cp": eval_after_opening_cp,
        "exp_after_opening": exp_after_opening,
        "winning": (a.get("max_exp") or 0.0) >= 0.80,
        "losing": (a.get("min_exp") if a.get("min_exp") is not None else 1.0) <= 0.20,
        "tipping": a.get("tipping", 0),
        "own_moves": own,
        "sharp_losses": sharp_losses, "quiet_losses": quiet_losses,
        "sharp_cpls": sharp_cpls, "quiet_cpls": quiet_cpls,
        "nd_losses": nd_losses, "nd_cpls": nd_cpls,
    }


# --- Aggregation & Scoring ---
def _match_archetypes(axes: dict[str, float], skills: dict[str, float]) -> dict[str, Any]:
    distances: dict[str, float] = {}
    for key, arch in ARCHETYPES.items():
        d2 = 0.0
        for ak, av in arch["axes_ideal"].items():
            val = axes.get(ak)
            if val is None:
                continue
            diff = (val - av) / 100.0
            d2 += 1.35 * diff * diff
        for sk, sv in arch["skills_ideal"].items():
            diff = (skills.get(sk, 50.0) - sv) / 50.0
            d2 += 0.55 * diff * diff
        distances[key] = math.sqrt(d2)
    temp = 0.62
    exps = {k: math.exp(-d / temp) for k, d in distances.items()}
    total = sum(exps.values()) or 1.0
    aff = {k: round(100.0 * v / total, 1) for k, v in sorted(exps.items(), key=lambda kv: -kv[1])}
    ranked = list(aff)
    pk, sk = ranked[0], ranked[1]
    return {
        "primary_key": pk,
        "primary_name": ARCHETYPES[pk]["name"],
        "primary_short": ARCHETYPES[pk]["short"],
        "primary_pct": aff[pk],
        "secondary_key": sk,
        "secondary_short": ARCHETYPES[sk]["short"],
        "secondary_pct": aff[sk],
        "tagline": ARCHETYPES[pk]["tagline"],
        "affinities": aff,
    }


def _phase_metrics(own_moves: list[dict]) -> tuple[dict[str, dict], str | None]:
    """Berechnet Zahlenwerte je Spielphase (inkl. Win%-Loss & ACPL)."""
    out: dict[str, dict] = {}
    for ph in PHASES:
        pm = [m for m in own_moves if m["phase"] == ph]
        lm = [m for m in pm if m["live"]]
        nd = [m for m in pm if 0.05 <= m["exp_before"] <= 0.95] or pm
        acpl = round(st.mean(min(500.0, float(m["cpl"])) for m in pm)) if pm else None
        acpl_nd = st.mean(min(500.0, float(m["cpl"])) for m in nd) if nd else None
        loss_pct = round(100.0 * st.mean(m["loss"] for m in nd), 2) if nd else None
        acc = round(st.mean(m["accuracy"] for m in pm), 1) if pm else None
        inac = sum(1 for m in pm if m["level"] == "inaccuracy")
        mist = sum(1 for m in pm if m["level"] == "mistake")
        blun = sum(1 for m in pm if m["level"] == "blunder")
        err100 = round(100.0 * (mist + blun) / len(lm), 1) if lm else None
        out[ph] = {
            "moves": len(pm), "live": len(lm),
            "acpl": acpl, "acpl_nd": acpl_nd, "loss_pct": loss_pct,
            "accuracy": acc,
            "inaccuracies": inac, "mistakes": mist, "blunders": blun,
            "errors_per_100": err100,
            "thin": len(lm) < 40,
            "is_weakest": False,
        }
    cands = [(ph, v["errors_per_100"]) for ph, v in out.items() if v["errors_per_100"] is not None and v["live"] >= 15]
    weakest = max(cands, key=lambda x: x[1])[0] if cands else None
    if weakest:
        out[weakest]["is_weakest"] = True
    return out, weakest


def _ratio_blend(num_loss: float | None, den_loss: float | None, num_cpl: float | None, den_cpl: float | None,
                 default: float) -> float:
    """Robuste Verhältniszahl: 60 % Win%-Loss + 40 % gekappter ACPL (mindert Ausreißer wie +8 -> +4)."""
    parts = []
    if num_loss is not None and den_loss is not None and den_loss > 0.25:
        parts.append((0.60, num_loss / den_loss))
    if num_cpl is not None and den_cpl is not None and den_cpl > 5.0:
        parts.append((0.40, num_cpl / den_cpl))
    if not parts:
        return default
    tw = sum(w for w, _ in parts)
    return sum(w * v for w, v in parts) / tw


def _oob_factor(mid_loss: float | None, op_loss: float | None,
                mid_cpl: float | None, op_cpl: float | None) -> float | None:
    """Out-of-Book-Faktor (Mittelspiel-Verlust / Eröffnungs-Verlust), ohne Pluszeichen."""
    parts = []
    if mid_loss is not None and op_loss is not None:
        parts.append((0.60, mid_loss / max(op_loss, 0.6)))
    if mid_cpl is not None and op_cpl is not None:
        parts.append((0.40, mid_cpl / max(op_cpl, 8.0)))
    if not parts:
        return None
    tw = sum(w for w, _ in parts)
    val = sum(w * v for w, v in parts) / tw
    return round(_clamp(val, 0.1, 9.9), 2)


def _drop_blend(a_loss: float | None, b_loss: float | None, d_loss: float | None,
                a_cpl: float | None, b_cpl: float | None, d_cpl: float | None) -> float:
    """Relativer Verlustanstieg (b - a) / max(d, floor), gemischt aus Win%-Loss und ACPL."""
    parts = []
    if a_loss is not None and b_loss is not None and d_loss is not None:
        parts.append((0.60, (b_loss - a_loss) / max(d_loss, 1.0)))
    if a_cpl is not None and b_cpl is not None and d_cpl is not None:
        parts.append((0.40, (b_cpl - a_cpl) / max(d_cpl, 15.0)))
    if not parts:
        return 0.0
    tw = sum(w for w, _ in parts)
    return sum(w * v for w, v in parts) / tw


def _compute_style_axes(stats: dict[str, float | None]) -> dict[str, float]:
    """Berechnet die 4 normierten, brettbasierten Stil-Achsen (-100..+100)."""
    s_tac = _lin_scale(stats["tac_int"], 0.38, 0.59)
    s_storm = _lin_scale(stats["storm_rate"], 0.05, 0.38)
    s_opp_c = _lin_scale(stats["opp_c_rate"], 0.08, 0.28)
    s_vol = _lin_scale(stats["eval_vol"], 35.0, 76.0, default=0.0)
    s_keep_q = _lin_scale(1.0 - stats["qtrade_rate"], 0.66, 0.89)
    aggression = _clamp(0.24 * s_tac + 0.24 * s_storm + 0.18 * s_opp_c + 0.18 * s_vol + 0.16 * s_keep_q, -100.0, 100.0)

    endgame_affinity = _clamp(
        0.38 * _lin_scale(stats["qtrade_rate"], 0.11, 0.34)
        + 0.32 * _lin_scale(stats["endgame_reach"], 0.33, 0.68)
        + 0.30 * _lin_scale(stats["avg_moves"], 33.0, 49.0),
        -100.0, 100.0,
    )

    s_conc = _lin_scale(stats["top2_share"], 0.32, 0.65)
    s_low_div = _lin_scale(1.0 - stats["rep_div"], 0.03, 0.35)
    theory_narrow = _clamp(0.60 * s_conc + 0.40 * s_low_div, -100.0, 100.0)

    risk_taking = _clamp(
        0.30 * _lin_scale(stats["agg_op_rate"], 0.30, 0.76)
        + 0.25 * _lin_scale(stats["sac_rate"], 0.08, 0.44)
        + 0.18 * _lin_scale(stats["late_c_rate"], 0.06, 0.39)
        + 0.14 * s_opp_c
        + 0.13 * _lin_scale(1.0 - stats["draw_rate"], 0.87, 1.00),
        -100.0, 100.0,
    )

    return {
        "aggression": round(aggression, 1),
        "endgame_affinity": round(endgame_affinity, 1),
        "theory_narrow": round(theory_narrow, 1),
        "risk_taking": round(risk_taking, 1),
    }


def _compute_skill_scores(srows: list[dict], ph_nums: dict[str, dict], loss_nd_all: float | None,
                          acpl_nd_all: float | None, score_overall: float, eval_after_op_cp: int | None,
                          endgame_drop: float) -> tuple[dict[str, float], dict[str, Any]]:
    """Berechnet die 6 entkoppelten Kompetenz-Scores (10..90) und zugehörige Rohzahlen."""
    op_p, mid_p, end_p = ph_nums["Eröffnung"], ph_nums["Mittelspiel"], ph_nums["Endspiel"]
    rel_op_ratio = _ratio_blend(op_p["loss_pct"], loss_nd_all, op_p["acpl_nd"], acpl_nd_all, default=REF_OPENING_RATIO)
    z_op_rel = (REF_OPENING_RATIO - rel_op_ratio) / 0.28
    z_op_eval = (eval_after_op_cp / 110.0) if eval_after_op_cp is not None else 0.0
    skill_opening = _smooth_score(0.55 * z_op_rel + 0.45 * z_op_eval)

    # Scharfes und ruhiges Drittel separat auswerten, damit beide Achsen gleichzeitig hoch/tief sein können.
    sharp_g: list[dict] = []
    quiet_g: list[dict] = []
    if len(srows) >= 6:
        tvals = sorted(r["game_tactical"] for r in srows)
        q_lo = tvals[max(0, len(tvals) // 3 - 1)]
        q_hi = tvals[min(len(tvals) - 1, (2 * len(tvals)) // 3)]
        if q_hi > q_lo:
            sharp_g = [r for r in srows if r["game_tactical"] >= q_hi]
            quiet_g = [r for r in srows if r["game_tactical"] <= q_lo]

    if len(sharp_g) >= 2:
        sh_l = [x for r in sharp_g for x in r["nd_losses"]]
        sh_c = [x for r in sharp_g for x in r["nd_cpls"]]
    else:
        sh_l = [x for r in srows for x in r["sharp_losses"]]
        sh_c = [x for r in srows for x in r["sharp_cpls"]]
    sharp_err_ratio = (
        _ratio_blend(st.mean(sh_l), loss_nd_all, st.mean(sh_c) if sh_c else None, acpl_nd_all, default=REF_SHARP_RATIO)
        if sh_l else None
    )
    z_tac_score = _smoothed_vs_baseline(sharp_g, score_overall, prior_weight=PRIOR_SUBSET_WEIGHT) / 0.16
    if sharp_err_ratio is not None:
        z_tac_err = (REF_SHARP_RATIO - sharp_err_ratio) / 0.28
        skill_tactics = _smooth_score(0.55 * z_tac_err + 0.45 * z_tac_score)
    else:
        skill_tactics = _smooth_score(z_tac_score)

    if len(quiet_g) >= 2:
        qu_l = [x for r in quiet_g for x in r["nd_losses"]]
        qu_c = [x for r in quiet_g for x in r["nd_cpls"]]
    else:
        qu_l = [x for r in srows for x in r["quiet_losses"]]
        qu_c = [x for r in srows for x in r["quiet_cpls"]]
    quiet_err_ratio = (
        _ratio_blend(st.mean(qu_l), loss_nd_all, st.mean(qu_c) if qu_c else None, acpl_nd_all, default=REF_QUIET_RATIO)
        if qu_l else None
    )
    z_pos_score = _smoothed_vs_baseline(quiet_g, score_overall, prior_weight=PRIOR_SUBSET_WEIGHT) / 0.16
    if quiet_err_ratio is not None:
        z_pos_err = (REF_QUIET_RATIO - quiet_err_ratio) / 0.24
        skill_positional = _smooth_score(0.55 * z_pos_err + 0.45 * z_pos_score)
    else:
        skill_positional = _smooth_score(z_pos_score)

    # Endspiel-Technik wertet nur echte Endspiele (<= 6 Figuren); früher Damentausch zählt 0 %.
    long_g = [r for r in srows if r["endgame_reached"]]
    z_end_score = _smoothed_vs_baseline(long_g, score_overall, prior_weight=PRIOR_SUBSET_WEIGHT) / 0.15
    if mid_p["moves"] > 0 and end_p["moves"] > 0:
        skill_endgame = _smooth_score(0.55 * (-endgame_drop / 0.40) + 0.45 * z_end_score)
    else:
        skill_endgame = _smooth_score(z_end_score)

    adv_g = [r for r in srows if r["winning"] and r["score"] is not None]
    adv_won = sum(1 for r in adv_g if r["score"] == 1.0)
    conv_raw = (adv_won / len(adv_g)) if adv_g else None
    conv_smooth = (adv_won + PRIOR_EXTREME_WEIGHT * REF_CONVERSION) / (len(adv_g) + PRIOR_EXTREME_WEIGHT)
    skill_conversion = _smooth_score((conv_smooth - REF_CONVERSION) / 0.20)

    # Zähigkeit basiert zu 100 % auf der geretteten Punktquote nach Rückstand (ohne Uhrkomponente).
    dis_g = [r for r in srows if r["losing"] and r["score"] is not None]
    dis_saved_cnt = sum(1 for r in dis_g if r["score"] >= 0.5)
    dis_won_cnt = sum(1 for r in dis_g if r["score"] == 1.0)
    dis_pts = sum(r["score"] for r in dis_g)
    swin_raw = (dis_pts / len(dis_g)) if dis_g else None
    swin_smooth = (dis_pts + PRIOR_EXTREME_WEIGHT * REF_SWINDLE) / (len(dis_g) + PRIOR_EXTREME_WEIGHT)
    skill_resilience = _smooth_score((swin_smooth - REF_SWINDLE) / 0.18)

    skills = {
        "opening": skill_opening,
        "tactics": skill_tactics,
        "positional": skill_positional,
        "endgame": skill_endgame,
        "conversion": skill_conversion,
        "resilience": skill_resilience,
    }
    details = {
        "sharp_err_ratio": round(sharp_err_ratio, 2) if sharp_err_ratio is not None else None,
        "quiet_err_ratio": round(quiet_err_ratio, 2) if quiet_err_ratio is not None else None,
        "conversion": {
            "won": adv_won, "games": len(adv_g),
            "pct": round(100.0 * conv_raw) if conv_raw is not None else None,
            "low_n": len(adv_g) < 5,
        },
        "resilience": {
            "saved": dis_saved_cnt, "won": dis_won_cnt, "games": len(dis_g),
            "pct": round(100.0 * swin_raw) if swin_raw is not None else None,
            "low_n": len(dis_g) < 5,
        },
    }
    return skills, details


def _build_style_tags(top2_share: float, n_s: int, storm_rate: float, qtrade_rate: float,
                      opp_c_rate: float, endgame_reach: float, avg_moves: float) -> list[str]:
    """Maximal drei kurze Stil-Stichpunkte für die Profilkarte."""
    style_tags: list[str] = []
    if top2_share >= 0.55:
        style_tags.append(f"Enges Repertoire: Top-2 {round(top2_share * 100)} %")
    elif top2_share <= 0.36 and n_s >= 6:
        style_tags.append(f"Breites Repertoire: Top-2 {round(top2_share * 100)} %")
    if storm_rate >= 0.28:
        style_tags.append(f"Flankensturm {round(storm_rate * 100)} %")
    if qtrade_rate >= 0.30:
        style_tags.append(f"Früher Damentausch {round(qtrade_rate * 100)} %")
    elif qtrade_rate <= 0.14 and n_s >= 6:
        style_tags.append(f"Behält Damen ({round((1 - qtrade_rate) * 100)} %)")
    if opp_c_rate >= 0.20:
        style_tags.append(f"Gegenrochaden {round(opp_c_rate * 100)} %")
    if len(style_tags) < 2 and endgame_reach:
        style_tags.append(f"Endspiel-Quote {round(endgame_reach * 100)} %")
    if len(style_tags) < 3 and avg_moves:
        style_tags.append(f"Ø {avg_moves:.0f} Züge")
    return style_tags[:3]


def _build_subset(rows: list[dict], all_count: int | None = None, is_color: bool = False) -> dict[str, Any]:
    n_all = len(rows) if all_count is None else all_count
    if not rows:
        return {"n_games": n_all, "n_analysed": 0, "empty": True}

    scored = [r["score"] for r in rows if r["score"] is not None]
    w = sum(1 for s in scored if s == 1.0)
    d = sum(1 for s in scored if s == 0.5)
    l = sum(1 for s in scored if s == 0.0)
    score_overall = (sum(scored) / len(scored)) if scored else 0.5
    score_pct = round(100.0 * sum(scored) / len(scored), 1) if scored else None
    opp_elos = [r["opp_elo"] for r in rows if r["opp_elo"]]
    avg_opp_elo = round(st.mean(opp_elos)) if opp_elos else None
    perf = None
    if opp_elos and scored:
        p = sum(scored) / len(scored)
        perf = round(st.mean(opp_elos) + 800 * (p - 0.5)) if 0 < p < 1 else round(st.mean(opp_elos) + (400 if p == 1 else -400))

    # Stil/Phasen nur aus Nicht-Kurzpartien (>= 10 Züge), Fallback auf alle falls zu wenige
    srows = [r for r in rows if r["style_ok"]] or rows
    n_s = len(srows)
    own_moves = [m for r in srows for m in r["own_moves"]]
    live_moves = [m for m in own_moves if m["live"]]
    nd_all = [m for m in own_moves if 0.05 <= m["exp_before"] <= 0.95] or own_moves

    ph_nums, weakest_ph = _phase_metrics(own_moves)
    acpl_overall = round(st.mean(min(500.0, float(m["cpl"])) for m in own_moves)) if own_moves else None
    acpl_nd_all = st.mean(min(500.0, float(m["cpl"])) for m in nd_all) if nd_all else None
    loss_nd_all = (100.0 * st.mean(m["loss"] for m in nd_all)) if nd_all else None
    acc_overall = round(st.mean(m["accuracy"] for m in own_moves), 1) if own_moves else None

    inaccuracies = sum(1 for m in own_moves if m["level"] == "inaccuracy")
    mistakes = sum(1 for m in own_moves if m["level"] == "mistake")
    blunders = sum(1 for m in own_moves if m["level"] == "blunder")
    errors_per_100 = round(100.0 * (mistakes + blunders) / len(live_moves), 1) if live_moves else None
    tipping_per_game = round(sum(r["tipping"] for r in srows) / n_s, 2) if n_s else None

    fam_counts = Counter(r["family"] for r in srows)
    top2_share = sum(c for _, c in fam_counts.most_common(2)) / n_s
    rep_div = _shannon_entropy_norm(fam_counts)
    if not is_color:
        # Farbweise berechnen, damit Weiß + Schwarz gemischt nicht künstlich "breit" wirken
        c_conc, c_div = [], []
        for cw in (True, False):
            cr = [r for r in srows if r["is_white"] == cw]
            if len(cr) >= 3:
                fc = Counter(r["family"] for r in cr)
                c_conc.append(sum(c for _, c in fc.most_common(2)) / len(cr))
                c_div.append(_shannon_entropy_norm(fc))
        if c_conc:
            top2_share = st.mean(c_conc)
            rep_div = st.mean(c_div)

    storm_rate = sum(r["flank_pawn_storm"] for r in srows) / n_s
    qtrade_rate = sum(r["early_queen_trade"] for r in srows) / n_s
    opp_c_rate = sum(r["opposite_castling"] for r in srows) / n_s
    endgame_reach = sum(r["endgame_reached"] for r in srows) / n_s
    avg_moves = st.mean(r["total_moves"] for r in srows)
    vols = [r["eval_volatility"] for r in srows if r["eval_volatility"] is not None]
    mid_moves = [r["mid_move"] for r in srows if r["mid_move"] is not None]
    end_moves = [r["end_move"] for r in srows if r["end_move"] is not None]
    eval_ops = [r["eval_after_opening_cp"] for r in srows if r["eval_after_opening_cp"] is not None]
    eval_after_op_cp = round(st.median(eval_ops)) if eval_ops else None
    exp_ops = [r["exp_after_opening"] for r in srows if r["exp_after_opening"] is not None]

    axes = _compute_style_axes({
        "tac_int": st.mean(r["game_tactical"] for r in srows),
        "storm_rate": storm_rate,
        "opp_c_rate": opp_c_rate,
        "eval_vol": st.mean(vols) if vols else None,
        "qtrade_rate": qtrade_rate,
        "endgame_reach": endgame_reach,
        "avg_moves": avg_moves,
        "top2_share": top2_share,
        "rep_div": rep_div,
        "agg_op_rate": sum(r["aggressive_opening"] for r in srows) / n_s,
        "sac_rate": sum(r["had_sacrifice"] for r in srows) / n_s,
        "late_c_rate": sum(r["late_no_castle"] for r in srows) / n_s,
        "draw_rate": (d / len(scored)) if scored else 0.0,
    })

    op_p, mid_p, end_p = ph_nums["Eröffnung"], ph_nums["Mittelspiel"], ph_nums["Endspiel"]
    oob_drop = round(_drop_blend(op_p["loss_pct"], mid_p["loss_pct"], loss_nd_all,
                                 op_p["acpl_nd"], mid_p["acpl_nd"], acpl_nd_all), 2)
    oob_factor = (_oob_factor(mid_p["loss_pct"], op_p["loss_pct"], mid_p["acpl_nd"], op_p["acpl_nd"])
                  if op_p["moves"] and mid_p["moves"] else None)
    endgame_drop = round(_drop_blend(mid_p["loss_pct"], end_p["loss_pct"], loss_nd_all,
                                     mid_p["acpl_nd"], end_p["acpl_nd"], acpl_nd_all), 2)

    skills, skill_details = _compute_skill_scores(
        srows, ph_nums, loss_nd_all, acpl_nd_all, score_overall,
        eval_after_op_cp, endgame_drop,
    )
    arch = _match_archetypes(axes, skills)
    style_tags = _build_style_tags(top2_share, n_s, storm_rate, qtrade_rate, opp_c_rate, endgame_reach, avg_moves)

    return {
        "empty": False,
        "n_games": n_all,
        "n_analysed": len(rows),
        "n_style_games": n_s,
        "w": w, "d": d, "l": l,
        "score_pct": score_pct,
        "avg_opp_elo": avg_opp_elo,
        "performance": perf,
        "confidence": _confidence_badge(len(rows)),
        "skills": skills,
        "axes": axes,
        "archetype": arch,
        "style_tags": style_tags,
        "phase_numbers": {
            "phases": ph_nums,
            "weakest": weakest_ph,
            "avg_mid_move": round(st.mean(mid_moves), 1) if mid_moves else None,
            "avg_end_move": round(st.mean(end_moves), 1) if end_moves else None,
            "endgame_reach_pct": round(100.0 * endgame_reach),
            "eval_after_opening_cp": eval_after_op_cp,
            "exp_after_opening": round(st.mean(exp_ops), 2) if exp_ops else None,
            "oob_drop": oob_drop,
            "oob_factor": oob_factor,
            "endgame_drop": endgame_drop,
        },
        "error_numbers": {
            "acpl_overall": acpl_overall,
            "accuracy_overall": acc_overall,
            "loss_pct_overall": round(loss_nd_all, 2) if loss_nd_all is not None else None,
            "inaccuracies": inaccuracies,
            "mistakes": mistakes,
            "blunders": blunders,
            "live_moves": len(live_moves),
            "errors_per_100": errors_per_100,
            "tipping_per_game": tipping_per_game,
            "sharp_err_ratio": skill_details["sharp_err_ratio"],
            "quiet_err_ratio": skill_details["quiet_err_ratio"],
            "conversion": skill_details["conversion"],
            "resilience": skill_details["resilience"],
        },
    }


def _shrink_to_overall(sub: dict, overall: dict) -> None:
    """Bei < 4 analysierten Partien einer Farbe sanft Richtung Gesamtprofil schrumpfen."""
    n = sub.get("n_analysed", 0)
    if sub.get("empty") or overall.get("empty") or n >= 4:
        return
    w = n / 4.0
    for k in sub["skills"]:
        sub["skills"][k] = round(w * sub["skills"][k] + (1.0 - w) * overall["skills"][k], 1)
    for k, val in sub["axes"].items():
        ov_val = overall["axes"].get(k)
        if val is not None and ov_val is not None:
            sub["axes"][k] = round(w * val + (1.0 - w) * ov_val, 1)
    sub["archetype"] = _match_archetypes(sub["axes"], sub["skills"])


def _build_color_split(white: dict, black: dict, skill_labels: dict[str, str]) -> dict[str, Any]:
    if white.get("empty") or black.get("empty"):
        return {"is_split": False, "max_skill_gap": 0.0, "gap_axis": "", "summary": ""}
    gaps = [(abs(white["skills"][k] - black["skills"][k]), k) for k in white["skills"]]
    max_gap, gap_key = max(gaps, key=lambda x: x[0])
    diff_arch = white["archetype"]["primary_key"] != black["archetype"]["primary_key"]
    is_split = (diff_arch or max_gap >= COLOR_SPLIT_GAP) and min(white["n_analysed"], black["n_analysed"]) >= 4
    w_v, b_v = round(white["skills"][gap_key]), round(black["skills"][gap_key])
    gap_lbl = skill_labels.get(gap_key, gap_key)
    if is_split:
        if diff_arch:
            summary = (f"Weiß spielt als {white['archetype']['primary_short']}, Schwarz als "
                       f"{black['archetype']['primary_short']} · größte Differenz bei {gap_lbl} (W {w_v} vs. S {b_v}).")
        else:
            summary = f"Gleicher Archetyp, aber deutlicher Unterschied bei {gap_lbl} (W {w_v} vs. S {b_v})."
    else:
        summary = f"Konsistentes Profil über beide Farben ({white['archetype']['primary_short']})."
    return {
        "is_split": is_split,
        "max_skill_gap": round(max_gap, 1),
        "gap_axis": gap_lbl,
        "summary": summary,
    }


def build_chess_dna(ident, games: list[dict], ann: dict[str, dict], pos: dict[str, list[dict]] | None = None,
                    source_label: str = "Turnier") -> dict[str, Any]:
    """Erstellt das vollständige Schach-DNA-Profil (Gesamt, Weiß, Schwarz)."""
    _ = pos  # kompatibler optionaler Parameter für bestehende Aufrufer
    rows = [_extract_game(g, ann[g["id"]]) for g in games if g["id"] in ann]
    w_rows = [r for r in rows if r["is_white"]]
    b_rows = [r for r in rows if not r["is_white"]]
    w_total = sum(1 for g in games if g.get("is_white"))
    b_total = len(games) - w_total
    overall = _build_subset(rows, all_count=len(games), is_color=False)
    white = _build_subset(w_rows, all_count=w_total, is_color=True)
    black = _build_subset(b_rows, all_count=b_total, is_color=True)
    _shrink_to_overall(white, overall)
    _shrink_to_overall(black, overall)

    skill_meta = [{"key": k, "label": lbl, "lines": list(lines)} for k, lbl, lines in SKILL_META]
    skill_labels = {k: lbl for k, lbl, _ in SKILL_META}

    split = _build_color_split(white, black, skill_labels)
    if not white.get("empty") and not black.get("empty"):
        headline = (f"Er hat Weiß: {white['archetype']['primary_short']} | "
                    f"Er hat Schwarz: {black['archetype']['primary_short']}")
    elif not white.get("empty"):
        headline = f"Er hat Weiß: {white['archetype']['primary_short']}"
    elif not black.get("empty"):
        headline = f"Er hat Schwarz: {black['archetype']['primary_short']}"
    else:
        headline = ""

    return {
        "meta": {
            "source_label": source_label,
            "n_games": len(games),
            "n_analysed": len(rows),
            "n_white": len(w_rows),
            "n_black": len(b_rows),
            "skill_meta": skill_meta,
            "axis_meta": [{"key": k, "low": lo, "high": hi} for k, lo, hi in AXIS_META],
        },
        "headline": headline,
        "color_split": split,
        "overall": overall,
        "white": white,
        "black": black,
    }
