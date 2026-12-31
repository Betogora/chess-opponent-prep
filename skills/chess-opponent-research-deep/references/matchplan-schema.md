# matchplan.json – Kompakt-Schema (Standard)

Für den Report unter dem **Schach-DNA (Prep)**-Spinnennetz nutzt `matchplan.json` das kompakte 3-Punkte-Format:

```jsonc
{
  "as_white": {                     // ICH habe Weiß -> Belege nur scope black/all
    "bullets": [                    // 1–3 konkrete Stichpunkte (Pflicht: label, text, evidence)
      {"label": "Eröffnung", "text": "Konkrete Linie + Abweichung mit Zahl.", "evidence": ["F35", "F48"]},
      {"label": "Mittelspiel", "text": "Konkreter Hebel im Mittelspiel mit Zahl.", "evidence": ["F14"]},
      {"label": "Druck & Endspiel", "text": "Verwertung, Widerstand oder Uhrdruck.", "evidence": ["F19", "F20"]}
    ]
  },
  "as_black": {                     // ICH habe Schwarz -> Belege nur scope white/all
    "bullets": [
      {"label": "Eröffnung", "text": "...", "evidence": ["F24"]},
      {"label": "Mittelspiel", "text": "...", "evidence": ["F3"]},
      {"label": "Druck & Endspiel", "text": "...", "evidence": ["F8", "F9"]}
    ]
  }
}
```

Optional darf jeder Stichpunkt ein Feld `"online": {"text": "...", "evidence": ["O..."]}` enthalten (nur wenn ein Online-Account mit Konfidenz ≥ 50 % übernommen wurde).

Beleg-IDs: `F…` Turnier, `E…` Engine-Prüfung (`briefing.py line`), `O…` Online, `P…` Schach-DNA-Profil, `M…` Eigenprofil (`me.json`).

Regeln, die `validate.py` erzwingt:
- Maximal 3 `bullets` je Farbe (`as_white` / `as_black`).
- Perspektive gilt strikt (`as_white` nur `black`/`all`, `as_black` nur `white`/`all`).
- Turnier-Felder zitieren keine `O…`; `online`-Felder zitieren nur `O…`/`E…`.
- In `briefing-medium` darf nur die festgelegte Seite (`dossier.mode.sides`) vorhanden sein.
- Das ältere ausführliche Schema (`headline`, `summary`, `opening`, `plan`, `avoid`) wird weiterhin für Rückwärtskompatibilität validiert und im Report auf maximal 3 Stichpunkte verdichtet.
