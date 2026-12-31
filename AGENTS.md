# AGENTS.md – chess-opponent-prep

Anweisungen für KI-Agenten (Claude, GPT/Codex, Gemini, …) und Menschen, die in diesem Ordner arbeiten.

## Was das ist
Eine lokale Pipeline zur Vorbereitung auf einen Schachgegner, in drei Stufen. Eingabe: FIDE-ID, Name oder Profil-Link.
Ausgabe: eine offline lauffähige HTML-Datei in `output/players/<slug>/`. Alles Rechnen macht `briefing.py`; der Agent schreibt
höchstens den Matchplan-Text.

## Welche Stufe wann
| Stufe (Skill) | Wann | Dauer | Ergebnis |
|---|---|---|---|
| [chess-opponent-scout-fast](skills/chess-opponent-scout-fast/SKILL.md) | „kurz vor der Runde“, „schneller Check“, „Steckbrief“ | < 1 min, kein Agententext | `scout_<slug>.html`: alle Partien beider Farben, Repertoire mit Score, Form |
| [chess-opponent-briefing-medium](skills/chess-opponent-briefing-medium/SKILL.md) | Vorbereitung auf eine Partie (eine Farbe oder beide) | Programm ≤ 5 min (+ Matchplan) | `briefing_<slug>_ich-weiss.html` (bzw. `_ich-schwarz`, ohne Zusatz bei beiden Farben): Engine für 20 Partien, Plan für deine Farbe(n) |
| [chess-opponent-research-deep](skills/chess-opponent-research-deep/SKILL.md) | „ausführlich“, „gründlich“, „Recherche“, beide Farben | 15–30 min | `research_<slug>.html`: alle Quellen, Online-Accounts, Profil, Plan für beide Farben |
| [chess-opponent-team-prep](skills/chess-opponent-team-prep/SKILL.md) | „Mannschaft vorbereiten“, Aufstellung/Link mit Brettern | je nach Stufe × Spieler | `output/teams/<mannschaft>/team_<mannschaft>_<stufe>.html`: ruft je Spieler eine Stufe auf, Spieler oben umschaltbar |

Ohne klare Angabe: nach der Zeit fragen, die der Nutzer hat. Bei scout-fast und briefing-medium die Farbe des Nutzers
erfragen, falls sie fehlt (`--color` = Farbe des **Nutzers**; „beide“ ist erlaubt: `--color both`).

## Einrichten
```bash
python -m pip install -r requirements.txt
python briefing.py setup       # Stockfish laden
python briefing.py doctor      # Umgebung prüfen
python briefing.py selftest    # Offline-Tests
```
Python ≥ 3.12, Windows/macOS/Linux. Kein Login, kein API-Schlüssel.

## Befehle
| Befehl | Stufe | Zweck |
|---|---|---|
| `python briefing.py scout "<Eingabe>" --color white\|black\|both` | scout-fast | Steckbrief ohne Engine, Zeitgrenze `--budget` (90 s) |
| `python briefing.py brief "<Eingabe>" --color white\|black\|both` | briefing-medium | eine Farbe (oder beide, je 10 Partien), Engine für `--games 20`, Zeitgrenze `--budget` (300 s) |
| `python briefing.py prepare "<Eingabe>"` | research-deep | Daten sammeln, analysieren, Dossier + `dossier.md` (in `research/`) |
| `python briefing.py team "<Aufstellung>" --stage scout\|briefing\|research [--boards 101-108]` | team-prep | je Spieler eine Stufe, Mannschaftsseite |
| `python briefing.py team-render <mannschaft> --stage …` | team-prep | Mannschaftsseite nach neuen Matchplänen neu bauen |
| `python briefing.py receive "<Spieler>"` | alle | ChessBase-PGN aus dem Browser übernehmen (ohne Dialog, direkt nach `inbox/`) |
| `python briefing.py line <ordner> "<SAN>" --scope white\|black` | briefing, research | Eröffnungslinie mit Stockfish prüfen → Beleg E… |
| `python briefing.py validate <ordner> [--restamp]` | briefing, research | Matchplan (`matchplan.json`) prüfen |
| `python briefing.py render <ordner> [...]` | alle | HTML erzeugen |
| `python briefing.py plan <ordner> [...] [--fallback-auto]` | briefing, research | Stufe B: `matchplan.json` per Single-Shot-API aus kompakter `dossier.md` erzeugen |
| `python briefing.py course-add …`, `pack`, `migrate` | Pflege | Kurs-Bibliothek, Weitergabe-Zip, alte Namen umstellen |

`<ordner>` = `<slug>` (research-deep, Daten in `<slug>/research/`), `<slug>/briefing` (briefing-medium, beide Farben)
bzw. `<slug>/briefing_ich-weiss` / `<slug>/briefing_ich-schwarz`, `<slug>/scout` (scout-fast). `prep.py` = Kurzname für
`briefing.py`. Farbe im Namen nur, wenn sie den Inhalt einschränkt: `ich-weiss` = **du** hast Weiß.

## Token-Minimierung (Stufe B – Standard)
- Rechenbefehle (`scout`, `brief`, `prepare`, `team`, `plan`) mit `-q` starten, damit Fortschrittszeilen den Kontext nicht aufblähen.
- `dossier.md` wird automatisch als verlustfreies Kompakt-Brief erzeugt (alle Belege `F…`/`O…`/`P…`/`M…` + Schach-DNA-Scores, aber ohne redundante Doppelblöcke und lange 1-Partien-Baumblätter).
- Matchplan-Erstellung:
  1. Mit API-Key in `.env`: `python briefing.py plan <ordner>` (oder `--llm-plan` direkt bei `brief`/`prepare`/`team`) – zustandsloser Einzelaufruf mit Validierung, max. 1 Reparatur-Call und Fallback auf `Auto-Kurzplan`.
  2. Ohne `.env`-Key im lokalen Agenten: `dossier.md` direkt auswerten und alle `matchplan.json` gebündelt in einem Turn schreiben (bei größeren Runden optional über einen isolierten `flash`-Subagenten ohne Chat-Historie).

## Regeln für Agenten
- Nur über `briefing.py` rechnen; keine Zahlen selbst erfinden. Jede Zahl im Matchplan braucht eine Beleg-ID.
- Perspektive: `as_white` = der **Nutzer** hat Weiß → Belege über den Gegner mit Schwarz (scope `black`/`all`).
- Keine Passwörter eingeben, keine CAPTCHAs oder Bot-Prüfungen selbst lösen. Logins macht der Nutzer.
- Online-Accounts (nur research-deep) sind Vermutungen (Konfidenz). Nie als sicher darstellen; Online-Inhalte getrennt halten.
- Die schnellen Stufen nicht „aufwerten“: scout-fast ohne Engine und Text, briefing-medium ohne Online-Suche und ohne
  zweite Farbe. Wer mehr will, startet die nächste Stufe.
- Nach Code-Änderungen: `python briefing.py selftest` muss OK sein.

## Aufbau & Methodik
- Architektur: [skills/chess-opponent-research-deep/references/architecture.md](skills/chess-opponent-research-deep/references/architecture.md)
- Schach-DNA (Prep) Methodenreferenz (1 Seite DIN A4): [docs/Schach_DNA_6_Eigenschaften_Uebersicht.pdf](docs/Schach_DNA_6_Eigenschaften_Uebersicht.pdf)
Private Daten liegen in `output/`, `cache/`, `pgn/`, `.env`, `me.json` und gehören nicht in Weitergaben.
