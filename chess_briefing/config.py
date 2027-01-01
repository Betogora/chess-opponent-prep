"""Pfade, Schwellen und Engine-Einstellungen an einer Stelle."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"          # lokale Ausgaben (privat): output/players/<slug>/, output/teams/<mannschaft>/
PLAYERS_DIR = OUTPUT_DIR / "players"
TEAMS_DIR = OUTPUT_DIR / "teams"
CACHE_DIR = ROOT / "cache"
DATA_DIR = Path(__file__).resolve().parent / "data"
ASSETS_DIR = Path(__file__).resolve().parent / "render" / "assets"
SHARED_PGN_DIR = ROOT / "pgn"         # optional: Sammel-PGNs, werden beim Einlesen nach dem Spieler gefiltert


def find_engine() -> Path | None:
    """Stockfish suchen: Umgebungsvariable, tools/stockfish, PATH."""
    env = os.environ.get("BRIEFING_ENGINE")
    if env and Path(env).exists():
        return Path(env)
    local = ROOT / "tools" / "stockfish"
    if local.exists():
        for p in sorted(local.rglob("stockfish*.exe")) + sorted(local.rglob("stockfish*")):
            if p.is_file() and (p.suffix in (".exe", "") and "stockfish" in p.name.lower()):
                return p
    from shutil import which
    w = which("stockfish")
    return Path(w) if w else None


# --- Engine ---
# Tiefenlimit statt Zeitlimit: reproduzierbar (Threads=1) und unabhängig von der aktuellen Systemlast.
ENGINE_DEPTH = 16                # verdächtige Züge (Fehlerklassen, Win%-Loss)
ENGINE_SHALLOW_DEPTH = 12        # Vorab-Rechnung aller Stellungen
TRIAGE_LIVE = (0.10, 0.90)       # nachgerechnet wird ein Zug aus umkämpfter Stellung, ...
TRIAGE_LOSS = 0.03               # ... der vorab mehr als 3 Prozentpunkte Erwartungswert verliert
ENGINE_CHUNK_PLIES = 24          # feste Abschnitte je Partie -> auch wenige Partien nutzen alle Kerne
ENGINE_HASH_MB = 128
# Alle Kerne nutzen: Stockfish läuft mit Priorität "niedriger als normal", Windows bleibt bedienbar.
# Auf Hybrid-CPUs (z. B. Core Ultra: Kerne 0-3 schnell, 4-7 sparsam) wäre ein ausgesparter Kern 0 ein schneller Kern.
ENGINE_WORKERS = max(1, int(os.environ.get("BRIEFING_WORKERS", 0) or (os.cpu_count() or 2)))
EVAL_CAP_CP = 1500               # Bewertungen für CPL auf +-15 Bauern deckeln (Matt-Ausreißer)
CPL_CAP_CP = 1000                # CPL je Zug maximal 10 Bauern

# --- Fehlerklassen (Erwartungswert) ---
EXP_INACCURACY = 0.05
EXP_MISTAKE = 0.15
EXP_BLUNDER = 0.30
LIVE_MIN, LIVE_MAX = 0.15, 0.85  # nur in noch offenen Stellungen sind Fehler sinnvoll messbar
TIPPING_PERSIST = 2              # mindestens zwei eigene Folgezüge unter 0.5 => Kipp-Punkt hat Bestand

# --- Spielphasen (angelehnt an Lichess Divider) ---
PHASE_OPENING_MAX_MOVE = 15      # spätestens hier endet die Eröffnung
PHASE_MIDDLE_PIECES = 10         # Leicht- + Schwerfiguren <= 10 => Mittelspiel
PHASE_END_PIECES = 6             # <= 6 => Endspiel

# --- Datenlage ---
THIN_GAMES = 10                  # darunter gilt eine Farbe als dünn belegt
THIN_MOVES_PHASE = 100
STALE_YEARS = 3

CHESSBASE_MAX_AGE_DAYS = 7       # ChessBase-PGN aus inbox/ wiederverwenden; älter -> Hinweis zum Neuladen
TREE_MAX_PLY = 24                # Eröffnungsbaum bis 12 volle Züge

# --- Online-Accounts ---
ONLINE_WINDOW_DAYS = 3 * 365     # nur Partien der letzten 3 Jahre
ONLINE_POOL_MAX = 10000          # alle Partien des Zeitraums (ohne Bullet) für die Zählung je Stellung ...
ONLINE_SAMPLE = 100              # ... daraus 100 für die Analyse: gleichmäßig über die Zeit, lange Bedenkzeit zuerst
ONLINE_MIN_RECENT = 20           # weniger aktuelle Partien -> Rückfall auf Fund-Partien (als veraltet markiert)
ONLINE_BUDGET_S = 240            # Zeitbudget für breite Kandidatenschritte (Verein/Club); Namens-, Muster- und
                                 # accounts.json-Kandidaten werden immer vollständig geprüft
TEAM_TOURNAMENTS_MAX = 40        # Lichess-Vereinsteam: nur die neuesten Turniere laden (Team-Battle-Export oft > 10 s)
ONLINE_HARD_LIMIT_S = 900        # spätestens dann wartet prepare nicht mehr auf die Online-Suche (ab ihrem Start)

# --- Eigenprofil (profile.py) ---
ME_MAX_PLAN_STEPS = 2            # höchstens so viele Plan-Schritte/Bullets je Farbe dürfen M-Belege zitieren
