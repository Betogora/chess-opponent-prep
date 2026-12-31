# Architektur

## Drei Stufen, ein Programm
| Stufe | Einstieg | Quellen | Engine | Text | Daten / Report |
|---|---|---|---|---|---|
| scout-fast | `modes/scout.py` (`briefing.py scout`) | inbox (ChessBase, chess-results), chess-results-Abruf mit Zeitlimit | – | Regeln im Programm | `output/players/<slug>/scout/`, `scout_<slug>.html` |
| briefing-medium | `modes/medium.py` (`briefing.py brief`) | wie scout; Lichess-Übertragungen nur als Ersatz | 20 jüngste Partien einer Farbe, Zeitgrenze | Agent, eine oder beide Seiten | `output/players/<slug>/briefing[_ich-weiss]/`, `briefing_<slug>[_ich-weiss].html` |
| research-deep | `pipeline.prepare` (`briefing.py prepare`) | alle | alle Partien | Agent, beide Seiten | `output/players/<slug>/research/`, `research_<slug>.html` |

- `modes/common.py`: `Deadline` (Zeitgrenze ab Start), `timed()` (Netzschritt mit Zeitlimit im Hintergrund-Thread),
  `fast_sources()`, `pull_download()` (ChessBase-PGN aus dem Download-Ordner), `plain_annotation()`/`plain_viewer()`
  (Partien ohne Engine für Baum und Viewer), `write_atomic()`.
- Die Engine bekommt in briefing-medium einen Abbruchzeitpunkt (`engine.analyse_games(deadline=…)`); zurück kommen nur
  fertige Partien. Gleiche Tiefe und gleicher Cache (`output/players/<slug>/analysis/`, `cache/positions.sqlite`) wie research-deep:
  eine spätere volle Recherche rechnet diese Partien nicht noch einmal.
- `dossier.build(tree_games=…)`: Eröffnungsbaum und Linien-Belege aus allen Partien, Engine-Belege aus den analysierten.
- `dossier.mode` steuert Validator (`sides`, `min_plan_steps`) und Renderer (eine Seite, Startfarbe, Plakette).
- `render/html.py`: Abschnitte + `page()` (gemeinsamer Seitenrahmen, atomar geschrieben); `render/scout.py`: Steckbrief.
  `render_player(<ordner>)` wählt die Ansicht nach `dossier.mode`.
- Mannschaft (`modes/team.py`, Skill chess-opponent-team-prep): `lineup.py` liest die Aufstellung (Ligaserver-Seite
  `…/ligen/<liga>-<saison>/m/<id>/`, Bezirksseiten fallen auf nsv-online.de zurück; `team.json`; Liste), wählt Bretter
  (`--boards`, gegen die Spielernummer), setzt die Farbe je Brett und ruft je Spieler `scout.run_result`,
  `medium.run_result` bzw. `pipeline.prepare` auf. `render/team.py` baut daraus eine Seite: Übersicht + Spielerknöpfe,
  jeder Einzelreport gzip/base64 eingebettet und erst beim Umschalten entpackt (iframe `srcdoc`).
  Daten: `output/teams/<mannschaft>/team_<mannschaft>_<stufe>.json`.
- Beide Farben (`--color both`): scout zeigt beide gleichrangig; medium analysiert je Farbe `games/2` Partien,
  Matchplan mit beiden Seiten (`dossier.mode.sides`).
- Neue Stufe: Modul in `modes/` mit `run(...) -> int`, Befehl in `briefing.py`, Ansicht in `render/`, Skill in
  `skills/<name>/` + Verweis in `.claude/skills/<name>/`, Zeile in AGENTS.md und in `modes.STAGES`.

## research-deep im Detail

```
Eingabe (FIDE-ID | Name | Link)
  │ identify.py          FIDE (Lichess-Spiegel), DSB-Suche → Identity (Name, FIDE, Verein, DWZ)
  ▼
Quellen (sources/)       jede Quelle gekapselt; Ausfall wird protokolliert, Lauf geht weiter
  ├ lichess.py           Broadcast-Turniere des FIDE-Spielers (mit [%clk])
  ├ chessbase.py         players.chessbase.com – PGN aus inbox/ (Browser-Schritt) oder direkt
  ├ chessresults.py      chess-results.com – Turnierliste (Spielersuche) + hochgeladene Partien (Partiesuche, PGN-Download);
  │                      bei Bot-Prüfung Browser-Hinweis, PGN dann aus inbox/chessresults_*.pgn
  ├ local.py             output/players/<slug>/inbox/*.pgn (manuelle Importe, z. B. snoopchess_*.pgn), Sammelordner pgn/
  └ nsv.py               Mannschaftsergebnisse nsv-online.de (Niedersachsen; Erweiterungspunkt für andere Verbände)
  ▼
games.py                 PGN → Datensätze, Dublettenabgleich über Quellen hinweg (merge: Monat, Gegner, Farbe, 16 Halbzüge);
                         Partien ohne Datum/Ergebnis (Result "*") laufen mit, Scores zählen nur Partien mit Ergebnis
ratings.py               FIDE-Elo-Verlauf
engine.py                Stockfish: Vorab-Rechnung aller Stellungen (Tiefe 12), verdächtige Züge warm/tief nachgerechnet
                         (Tiefe 16); je Stellung Bewertung, WDL, bester Zug, Hauptvariante; Matt ohne Engine
metrics.py               je Zug: Erwartungswert, Fehlerklasse, Kipp-Punkt, Partiesegmente (angelehnt an Lichess), Uhr;
                         je Farbe/Phase aggregiert
openings.py              Lichess-ECO-Namen (CC0, Stellungsvergleich), Eröffnungsbaum (bis 12 Züge / 24 Halbzüge)
online/                  Online-Accounts und Kurse
  ├ platforms.py         Lichess/Chess.com-Endpunkte, Vollexport (inkrementell), geschichtete Stichprobe, Team-Mitglieder
  ├ lichess_analysis.py  Lichess-Serveranalyse → Stellungsformat von engine.py (kein lokales Stockfish fuer online)
  ├ fingerprint.py       Eröffnungs-Fingerabdruck (Lift gegenüber allen Kandidaten)
  ├ rating_map.py        Online-Wertung → erwartete Elo (nichtlinear je Plattform/Bedenkzeit), DWZ → Elo, Plausibilität (z)
  ├ accounts.py          Kandidaten, Konfidenzformel (WEIGHTS), accounts.json (inkl. username_patterns), Online-Vollbaum,
  │                      Trends, Abgleich, Analyse-Auswahl-Bias-Prüfung, Belege O…; Fallback-Schach-DNA (Schnell/Klassisch)
  └ chessable.py         Accountprüfung, Kurssuche, Kursfamilien-Abgleich (data/course_signatures.json)
chess_dna.py             Schach-DNA (Prep): 6 entkoppelte Kompetenz-Scores (10–90 via tanh, getrennt Weiß/Schwarz),
                         5 Stil-Achsen (-100..+100), 6 Archetypen per Softmax, Partiesegmente, Empirical-Bayes-Glättung
profile.py               Schlanke Fassade auf chess_dna.py: Belege P… + Zielkorridor aus me.json (Belege M…)
dossier.py               Belege F… (mit scope white/black/all), Schlüsselstellungen K…, dossier.md
  ▼
[Agent schreibt matchplan.json]
  ▼
validate.py              Kompakt- (3 Bullets/Farbe) & Legacy-Schema, Perspektive, Online/Turnier-Trennung, Zahlen ↔ Belege
pipeline.validate        + Beleg-Stempel (_evidence_snapshot)
render/                  html.py (5 schlanke Sektionen + Schach-DNA-Spinnennetz), scout.py, team.py, assets/ (CSS/JS)
maintenance.py           setup, doctor, pack
```

## Determinismus
- Engine: Tiefenlimit, `Threads=1`, feste Abschnitte (`ENGINE_CHUNK_PLIES`) mit `ucinewgame` je Abschnitt → gleiche Zahlen
  bei gleicher Stockfish-Version, unabhängig von der Zahl der Prozesse. Caches (Partie-Analyse, `cache/positions.sqlite`)
  sind nach der UCI-Version der Engine verschlüsselt (`engine.engine_id`), ein neues Binary rechnet also neu. Nachgerechnet wird ein Zug, der aus umkämpfter
  Stellung (`TRIAGE_LIVE`) vorab mehr als `TRIAGE_LOSS` Erwartungswert verliert; die Auswahl hängt nur von der Vorab-Rechnung ab.
- Stufen je Partie: base (alle Stellungen) → deep (verdächtige Züge) → alt. Verdächtige Züge, deren beide Stellungen
  im selben Abschnitt liegen, rechnet der base-Auftrag gleich danach mit warmem Hash nach (gemessen 16 % schneller);
  nur Paare über eine Abschnittsgrenze laufen als eigener deep-Auftrag. Der zweitbeste Zug (MultiPV 2) wird nur
  dort gerechnet, wo `profile.move_class` ihn auswertet (`engine.alt_positions`: eigener Zug ab `PROFILE_MIN_MOVE`,
  umkämpft, nicht Endspiel); geprüft an 91 Partien: identische Profilwerte bei 31 % der bisherigen alt-Stellungen.
- Last: `ENGINE_WORKERS` = alle Kerne (Umgebungsvariable `BRIEFING_WORKERS` überschreibt), Priorität „niedriger als
  normal“, Windows-Energiedrosselung (EcoQoS) für die Engine aus. Parallele `prepare`-Läufe (auch mehrere Gegner in einem
  Aufruf, `pipeline.prepare_many`, bis zu 3 gleichzeitig) teilen sich die Plätze über Sperrdateien in `cache/engine_slots/`.
- Stellungs-Cache `cache/positions.sqlite` (Engine, Tiefe, MultiPV, FEN ohne Zugnummer): wiederkehrende Stellungen
  (Eröffnungen, Neuläufe, andere Gegner) kosten keine Engine-Zeit. Ein Treffer stammt aus einem anderen Abschnitt mit
  anderem Hash-Inhalt; die Zahlen können daher in der letzten Stelle von einem kalten Lauf abweichen.
- Cache: Analysen in voller Tiefe 18 (ältere Läufe) bleiben gültig; fehlt der zweitbeste Zug, wird nur er ergänzt.
- Netz: Online-Kandidatensuche (`accounts.discover`) läuft in `pipeline.prepare` parallel zur Engine. Gleichzeitige
  Anfragen je Host über `util.host_gate` (Lichess 1, Chess.com 4); breite Schritte (Vereinsmitglieder, Chess.com-Club)
  enden nach `ONLINE_BUDGET_S`, Namens-, Muster- und accounts.json-Kandidaten werden immer vollständig geprüft.
- Sortierungen mit vollständigem Schlüssel (Gleichstand → Zugfolge/ID), damit Beleg-IDs stabil bleiben.
- Online-Stichprobe: `sample_stratified` (12 Zeitabschnitte, gleiche Quote, lange Bedenkzeit und analysierte Partien zuerst, kein Zufall).
- Online-Baum: alle Partien; Knoten unter `min(5, Partien/400)` Partien entfallen, außer sie liegen auf einer Stichprobenpartie.
- Caches: `cache/` (HTTP 1–365 Tage je nach Quelle; `cache/chessresults/` 24 h), `output/players/<slug>/analysis/` (Engine je Partie).

## Erweiterungspunkte
- Weitere Landesverbände: neues Modul in `sources/` nach dem Muster `nsv.py` (liefert PGN-Text, Ergebniszeilen, Protokoll).
- Weitere Partiequelle: Modul in `sources/` mit `collect(ident, inbox) -> (PGN-Text, Protokoll)`, in `pipeline.prepare`
  eintragen. Quellen mit Bot-Prüfung melden `status: browser_noetig` + `hint` (`open`, `fetch_in_page` oder `steps`,
  `save_as`) und lesen danach ihre Datei aus `inbox/` (Präfix in `local.py` ausschließen).
- Dienste mit Login (SnoopChess, Premium-Datenbanken): nicht anbinden, sondern manuell importieren (PGN in `inbox/`,
  Account-Hinweise als `username_patterns`).
- Neue Online-Plattform: Funktionen in `online/platforms.py` + Kandidatensuche in `online/accounts.discover`.
- Neue Kennzahl: in `metrics.color_stats` berechnen, als Beleg in `dossier.build` ausgeben, ggf. im Renderer zeigen.
- Schwellen und Gewichte: `config.py` (Fehlerklassen, Phasen, Stichprobe) und `online/accounts.WEIGHTS`.

## Ordner eines Gegners (`output/players/<slug>/`)
| Datei | Inhalt |
|---|---|
Namen stehen zentral in `chess_briefing/paths.py`; alte Namen (vor 1.1) liest das Programm weiter,
`python briefing.py migrate` stellt sie um. Farbe im Namen nur, wenn sie den Inhalt einschränkt (`ich-weiss` = Nutzer hat Weiß).

| Datei | Inhalt |
|---|---|
| `scout_<slug>.html`, `briefing_<slug>[_ich-weiss\|_ich-schwarz].html`, `research_<slug>.html` | fertige Reports je Stufe |
| `identity.json` | Identifikation mit Notizen und Alternativen (gemeinsam) |
| `inbox/` | manuell oder per Browser geholte PGNs (`chessbase_*`, `chessresults_*` lesen ihre Quellen, alles andere `local.py`) |
| `analysis/` | Engine-Cache je Partie (gemeinsam für briefing und research) |
| `me.json` | optional: Eigenprofil nur für diesen Gegner (überlagert `me.json` in der Projektwurzel) |
| `scout/`, `briefing[_ich-weiss\|_ich-schwarz]/`, `research/` | Datenordner je Stufe, darin: |
| … `dossier.json`, `viewer.json` | Kennzahlen, Bäume, Belege / Zugdaten für den Viewer |
| … `dossier.md` | Schreibgrundlage für den Matchplan (Vorlage für den Agenten) |
| … `matchplan.json` | Matchplan (vom Agenten) |
| … `engine_checks.json` | Belege E… |
| … `me_used.json` | tatsächlich verwendetes Eigenprofil (Nachvollziehbarkeit) |
| `research/games.pgn`, `sources.json`, `team_results.json` | zusammengeführte Turnierpartien, Quellenprotokoll, Mannschaftsergebnisse |
| `research/online_accounts.json` | Kandidaten mit Konfidenz und Begründung, Stichprobe |
| `research/accounts.json` | manuelle Entscheidungen (Accounts, Teams, Clubs, `extra_candidates`, `username_patterns`) |

Projektwurzel: `me.json` (Voreinstellung Eigenprofil, privat, nicht in `pack`).
`docs/Schach_DNA_6_Eigenschaften_Uebersicht.pdf` (1-seitige Methodenreferenz).

## Schach-DNA (Prep)
Vollständige Methodenreferenz auf 1 Seite DIN A4: `docs/Schach_DNA_6_Eigenschaften_Uebersicht.pdf`.
- **Partiesegmente (angelehnt an Lichess):** dynamisch über Leicht-/Schwerfiguren, ausgedünnte Grundreihe und 2×2-Durchmischung (> 150) sowie Endspiel ab `<= 6` Figuren.
- **6 entkoppelte Kompetenz-Scores (10–90 via `50 + 40 * tanh(z)`):**
  1. `Eröffnung` (55 % relativer Fehler in Eröffnung + 45 % Bewertung am Übergang)
  2. `Taktik-Schärfe` (55 % relative Fehlerquote im scharfen Drittel vs. `1.15` + 45 % geglätteter Score vs. Gesamtschnitt; **kein** Out-of-Book-Drop, **keine** Wippe)
  3. `Ruhige Position` (55 % relative Fehlerquote im ruhigen Drittel vs. `0.85` + 45 % geglätteter Score vs. Gesamtschnitt; **kein** Endspiel-Drop, **keine** Wippe)
  4. `Endspiel-Technik` (55 % Genauigkeitsentwicklung Mittelspiel → Endspiel + 45 % Score in echten Endspielen `<= 6` Figuren vs. Gesamtschnitt; **`0 %` früher Damentausch**)
  5. `Vorteils-Verwertung` (Empirical-Bayes-geglättete Gewinnquote bei `>= +2,0` Bauern gegen `70 %`)
  6. `Zähigkeit & Uhr` (62 % Rettung bei `<= -2,0` gegen `24 %` + 38 % Zeitnot-Fehlerfaktor gegen `1,5×`; ohne Uhrdaten `100 %` Verteidigung)
- **Zielkorridor (`me.json`):** vergleicht `Taktik-Schärfe` vs. `Ruhige Position` (plus `goal` und `style` jeweils ±1).
