# Schreibregeln für den Matchplan

Der Leser sitzt vor der Partie und hat zwei Minuten. Jede Zeile muss eine Entscheidung am Brett verändern.

## Inhalt
1. **Konkret statt allgemein.** Nicht „aktiv spielen“, sondern „d4–d5 zwischen Zug 9 und 20“. Züge, Felder, Zugnummern, Strukturen.
2. **Jede Empfehlung ist belegt.** Partie-Beleg (F…) oder Engine-Beleg (E…). Theorie aus dem eigenen Wissen nur mit `line`-Prüfung und Etikett `basis: "theorie"`.
3. **Muster suchen, nicht Einzelfälle aufzählen.** Mehrere Schlüsselstellungen mit derselben Widerlegung (z. B. zentraler Hebel, Springer auf Vorposten) sind der wertvollste Befund.
4. **Gegenbefunde ernst nehmen.** Schwacher Endspiel-Score bei 0 Endspielfehlern heißt „Partie war vorher entschieden“.
5. **Aktualität gewichten.** Partien älter als 3 Jahre oder deutlich unter heutiger Spielstärke nur als Hinweis. Elo-Verlauf beachten.
6. **Drei Stichpunkte statt Prosa.** Jeder Stichpunkt (`Eröffnung`, `Mittelspiel`, `Druck & Endspiel`) benennt eine
   konkrete Entscheidung:
   - `Eröffnung`: seine tatsächlichen Linien (Baum) → erster Fehler/Abweichpunkt → was ich spiele.
   - `Mittelspiel`: Phase mit Stärken/Schwächen, Kipp-Punkte und gewünschter Stellungstyp.
   - `Druck & Endspiel`: tauschen und abwickeln oder komplex halten, Vorteils-Verwertung und Zähigkeit.
7. **Perspektive:** `as_white` beschreibt, was ICH mit Weiß tue, gestützt auf SEINE Schwarzpartien (`scope: black/all`).
8. **Schach-DNA (Prep) statt Teil-Elo:** Die 6 Kompetenzen (`Eröffnung`, `Taktik-Schärfe`, `Ruhige Position`,
   `Endspiel-Technik`, `Vorteils-Verwertung`, `Zähigkeit`) sind unabhängig voneinander (10–90, neutral = 50).
   Ein Spieler kann sowohl taktisch als auch positionell stark (oder schwach) sein – keine künstliche Wippe annehmen!
   Beachte die Vertrauens-Ampel je Farbe (`Belastbar` ≥ 20, `Tendenz` 10–19, `Dünn` < 10).
9. **Eigenprofil (M…) nur moderat:** Der Zielkorridor gibt die Richtung (ruhig ↔ scharf), der Plan bleibt ein Plan gegen
   IHN. Höchstens 2 Stichpunkte je Farbe stützen sich auf M… (Validator). Im Eröffnungs-Stichpunkt zuerst auf die Linie
   eingehen, die das Repertoire des Nutzers trifft. Nutzerangaben sind Annahmen: „nach deiner Angabe …“.

## Sprache
- Deutsch, aktiv, Imperativ oder Infinitiv („Zentrum öffnen …“). Keine Anrede-Floskeln.
- Zahlen mit Stichprobe: „13 Kipp-Punkte bei 133 Zügen“, „5 von 5 Partien“.
- Verboten (Validator warnt): „es ist wichtig“, „im Auge behalten“, „nicht unterschätzen“, „Schlüssel zum Erfolg“, „grundsätzlich“, „durchaus“, „insgesamt“, „spannend“, „unter Druck setzen“ ohne Konkretisierung.
- Keine Wiederholung derselben Zahl über mehrere Stichpunkte.
- Kein Fettdruck, keine Ausrufezeichen, keine Emojis.

## Umfang (Kompakt-Format)
- Je Farbe (`as_white`, `as_black`) maximal **3 kurze, konkrete Stichpunkte** in `bullets` (`Eröffnung`, `Mittelspiel`,
  `Druck & Endspiel`). Keine Wiederholung derselben Zahl, keine Floskeln.
