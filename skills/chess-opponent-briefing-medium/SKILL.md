---
name: chess-opponent-briefing-medium
description: "Gegnervorbereitung für genau eine Partie mit feststehender Farbe (Stufe 2 von 3, Programm höchstens 5 min, mit Matchplan meist unter 10 min). Alle schnell verfügbaren Partien seiner Farbe (ChessBase, chess-results, inbox) für Eröffnungsbaum und Partien-Viewer, Stockfish nur für die 20 jüngsten davon, kurzer belegter Matchplan nur für die Farbe des Nutzers; keine Online-Accounts. Auslöser: „Vorbereitung auf …, ich habe Weiß/Schwarz“, „Briefing für morgen gegen …“, „mittlere Vorbereitung“."
version: 1.1.0
---

# chess-opponent-briefing-medium

Stufe 2 von 3 ([scout-fast](../chess-opponent-scout-fast/SKILL.md) · [research-deep](../chess-opponent-research-deep/SKILL.md)).
Rechnen macht `briefing.py` mit fester Zeitgrenze; der Agent schreibt nur den kurzen Matchplan.

Ergebnis: `output/players/<slug>/briefing_<slug>_ich-weiss.html` bzw. `_ich-schwarz.html`, bei beiden Farben ohne
Zusatz `briefing_<slug>.html` (Daten in `output/players/<slug>/briefing_ich-weiss/` bzw. `briefing/`). `ich-weiss` = du hast Weiß. Die Engine-Analysen landen im gemeinsamen Cache und werden von
research-deep später wiederverwendet.

## Ablauf
| # | Schritt | Fertig, wenn |
|---|---|---|
| 1 | Farbe erfragen, falls nicht genannt („Welche Farbe hast du – oder beide?“) | Farbe steht fest oder „beide“ |
| 2 | `python briefing.py brief "<Eingabe>" --color white\|black\|both -q [--llm-plan]` | „fertig: …html“ und „Zeiten: …“ |
| 3 | ChessBase-PGN beschaffen, nur wenn gemeldet (wie [scout-fast](../chess-opponent-scout-fast/SKILL.md#chessbase-pgn-beschaffen)), dann Schritt 2 erneut | Partien da |
| 4 | Datengrundlage prüfen: < 5 analysierte Partien → kein Matchplan, Nutzer informieren, scout-HTML genügt | – |
| 5 | **Direkte Matchplan-Erzeugung:** Mit `.env`-Key erledigt `--llm-plan` bzw. `python briefing.py plan <slug>/briefing[_ich-weiss]`; ohne Key die kompakte `dossier.md` lesen und `matchplan.json` in einem Zug schreiben – **nur** `as_white` bzw. `as_black`, bei `both` beide Seiten | Datei da |
| 6 | `python briefing.py validate <slug>/briefing_ich-weiss` und `python briefing.py render <slug>/briefing_ich-weiss` (beide Farben: `<slug>/briefing`) | „✓ Matchplan gültig“, HTML |
| 7 | Bericht: Pfad, analysierte/alle Partien, Zeiten, drei Kernpunkte | – |

Beide Farben (`--color both`): je Farbe bis zu 10 Partien analysiert (insgesamt `--games`), Datenordner `briefing/`,
Report `briefing_<slug>.html`, Matchplan mit `as_white` **und** `as_black`.
Optionen: `--games 20` (so viele jüngste Partien analysieren), `--budget 300` (Sekunden bis zur fertigen HTML,
vom Programm eingehalten: was bis dahin nicht analysiert ist, läuft ohne Engine mit).
Theorie-Empfehlungen prüfen: `python briefing.py line <slug>/briefing_ich-weiss "<SAN>" --scope black` (Nutzer hat Weiß)
bzw. `--scope white`.

## Matchplan kurz halten
Kompakt-Format ([matchplan-schema.md](../chess-opponent-research-deep/references/matchplan-schema.md),
[writing-guide.md](../chess-opponent-research-deep/references/writing-guide.md)): je Farbe des Nutzers (`as_white` bzw. `as_black`)
maximal **3 kurze, konkrete Stichpunkte** in `bullets` (`label`, `text`, `evidence`).
Kein `online`, keine zweite Farbe (der Validator lehnt sie ab).

## Grenzen offen nennen
- Engine-Belege (Fehler, Partiesegmente, Schach-DNA) stammen aus höchstens 20 Partien, oft weniger:
  die Vertrauens-Ampel („Belastbar“ ≥ 20, „Tendenz“ 10–19, „Dünn“ < 10) zeigt die Stichprobengröße je Farbe.
- Eröffnungsbaum und Linien-Scores kommen aus allen Partien seiner Farbe, ohne Lichess-Übertragungen (nur als Ersatz,
  wenn ChessBase zu wenige liefert) und ohne Online-Partien.
