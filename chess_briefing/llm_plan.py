"""Stufe B (token-minimal): Headless Single-Shot-Erzeugung von matchplan.json.

Ruft ein kleines Sprachmodell genau einmal zustandslos ueber HTTP (requests, ohne neue
Pakete) mit der kompakten dossier.md und strengem JSON-Schema auf, prueft sofort lokal
mit validate_briefing() (maximal 1 Reparatur-Aufruf bei Fehlern/Warnungen), stempelt
die Belege und rendert den Report neu.

Unterstuetzte Keys in Umgebung oder .env:
  * GEMINI_API_KEY     (Standardmodell: gemini-2.5-flash)
  * OPENAI_API_KEY     (Standardmodell: gpt-4o-mini)
  * ANTHROPIC_API_KEY  (Standardmodell: claude-3-5-haiku-latest)
Optionale Overrides:
  * BRIEFING_LLM_PROVIDER = gemini | openai | anthropic
  * BRIEFING_LLM_MODEL    = <Modellname>
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

from . import config, paths as P, pipeline
from .dossier import write_brief
from .util import log, read_json, write_json
from .validate import validate_briefing

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
}
KEY_VARS = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}

SYSTEM_PROMPT = (
    "Du bist ein präziser Schach-Sekundant. Erzeuge ausschließlich gültiges JSON im "
    "Kompakt-Schema für matchplan.json auf Deutsch. Regeln:\n"
    "- Je geforderter Seite (as_white / as_black) genau 3 kurze, konkrete Stichpunkte "
    "in `bullets` (label: 'Eröffnung', 'Mittelspiel', 'Druck & Endspiel').\n"
    "- Perspektive strikt einhalten: as_white nutzt nur Belege mit scope black/all; "
    "as_black nutzt nur Belege mit scope white/all.\n"
    "- Jede Zahl > 10 und jede Dezimalzahl im Text MUSS exakt in einem der zitierten Belege vorkommen.\n"
    "- Turnier-Felder zitieren keine O…-Belege; optionale `online`-Felder zitieren nur O…/E…-Belege.\n"
    "- Kein Fettdruck, keine Ausrufezeichen, keine Emojis, keine Floskeln "
    "(nicht: grundsätzlich, durchaus, spannend, es ist wichtig, im Auge behalten, "
    "nicht unterschätzen, vielseitig, unter Druck setzen)."
)


def _read_env() -> dict[str, str]:
    vals: dict[str, str] = {}
    env_file = config.ROOT / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("BRIEFING_LLM_PROVIDER", "BRIEFING_LLM_MODEL", *KEY_VARS.values()):
        if os.environ.get(k):
            vals[k] = os.environ[k].strip()
    return vals


def has_api_key() -> tuple[str | None, str | None]:
    """Gibt (provider, model) zurueck, falls ein unterstuetzter API-Key gesetzt ist, sonst (None, None)."""
    env = _read_env()
    forced = env.get("BRIEFING_LLM_PROVIDER", "").lower()
    order = [forced] if forced in KEY_VARS else ["gemini", "openai", "anthropic"]
    for prov in order:
        if env.get(KEY_VARS[prov]):
            model = env.get("BRIEFING_LLM_MODEL") or DEFAULT_MODELS[prov]
            return prov, model
    return None, None


def _get_credentials() -> tuple[str, str, str]:
    env = _read_env()
    prov, model = has_api_key()
    if not prov or not model:
        raise RuntimeError("Kein LLM-API-Key konfiguriert.")
    return prov, model, env[KEY_VARS[prov]]


def _gemini_schema(sides: tuple[str, ...], online_active: bool) -> dict[str, Any]:
    bullet_props: dict[str, Any] = {
        "label": {"type": "STRING"},
        "text": {"type": "STRING"},
        "evidence": {"type": "ARRAY", "items": {"type": "STRING"}},
    }
    if online_active:
        bullet_props["online"] = {
            "type": "OBJECT",
            "properties": {
                "text": {"type": "STRING"},
                "evidence": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": ["text", "evidence"],
        }
    side_schema = {
        "type": "OBJECT",
        "properties": {
            "bullets": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": bullet_props,
                    "required": ["label", "text", "evidence"],
                },
            }
        },
        "required": ["bullets"],
    }
    return {
        "type": "OBJECT",
        "properties": {s: side_schema for s in sides},
        "required": list(sides),
    }


def _extract_json(text: str) -> dict[str, Any]:
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if m:
        t = m.group(1)
    return json.loads(t)


def _call_provider(provider: str, model: str, api_key: str, system_prompt: str, user_prompt: str,
                   sides: tuple[str, ...], online_active: bool) -> tuple[dict[str, Any], dict[str, int]]:
    """Zustandsloser Einmal-API-Aufruf; gibt (plan_dict, usage_dict) zurueck."""
    usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseSchema": _gemini_schema(sides, online_active),
            },
        }
        r = requests.post(url, json=payload, timeout=90)
        r.raise_for_status()
        data = r.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        um = data.get("usageMetadata") or {}
        usage = {
            "input_tokens": int(um.get("promptTokenCount") or 0),
            "output_tokens": int(um.get("candidatesTokenCount") or 0),
            "total_tokens": int(um.get("totalTokenCount") or 0),
        }
        return _extract_json(text), usage

    if provider == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        r = requests.post(url, json=payload, headers={"Authorization": f"Bearer {api_key}"}, timeout=90)
        r.raise_for_status()
        data = r.json()
        text = data["choices"][0]["message"]["content"]
        um = data.get("usage") or {}
        usage = {
            "input_tokens": int(um.get("prompt_tokens") or 0),
            "output_tokens": int(um.get("completion_tokens") or 0),
            "total_tokens": int(um.get("total_tokens") or 0),
        }
        return _extract_json(text), usage

    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": model,
            "max_tokens": 1200,
            "temperature": 0.2,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        hdr = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        r = requests.post(url, json=payload, headers=hdr, timeout=90)
        r.raise_for_status()
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content") or [] if b.get("type") == "text")
        um = data.get("usage") or {}
        inp_t = int(um.get("input_tokens") or 0)
        out_t = int(um.get("output_tokens") or 0)
        usage = {"input_tokens": inp_t, "output_tokens": out_t, "total_tokens": inp_t + out_t}
        return _extract_json(text), usage

    raise ValueError(f"Unbekannter LLM-Provider: {provider}")


def _sufficient_data(d: dict) -> bool:
    data = d.get("data") or {}
    n_otb = int(data.get("analysed") if data.get("analysed") is not None else (data.get("games") or 0))
    onl = d.get("online") or {}
    n_onl = int(onl.get("n_games") or 0) if onl.get("active") else 0
    return n_otb >= 5 or n_onl >= 20


def _merge_usage(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    return {k: int(a.get(k, 0)) + int(b.get(k, 0)) for k in ("input_tokens", "output_tokens", "total_tokens")}


def generate_plan(slug_or_dir: str, *, fallback_auto: bool = False, render_html: bool = True) -> int:
    """Erzeugt matchplan.json per Single-Shot-LLM-Call, validiert, stempelt und rendert HTML."""
    pdir = P.data_dir(slug_or_dir)
    d = read_json(pdir / "dossier.json")
    if not d:
        log(f"!! {slug_or_dir}: dossier.json fehlt – zuerst scout/brief/prepare ausführen.")
        return 1
    if not _sufficient_data(d):
        log(f"   ! {slug_or_dir}: zu wenige Partien (< 5 analysiert und kein Online-Account >= 20) – kein Matchplan erzeugt.")
        return 0 if fallback_auto else 1

    brief_path = pdir / P.AGENT_BRIEF
    if not brief_path.exists():
        write_brief(d, brief_path, slim=True)
    brief_text = brief_path.read_text(encoding="utf-8")

    prov, model = has_api_key()
    if not prov or not model:
        if fallback_auto:
            log(f"   · {slug_or_dir}: kein API-Key in .env – nutze deterministischen Auto-Kurzplan (0 Tokens).")
            if render_html:
                from .render.html import render_player
                out = render_player(pdir)
                log(f"   -> {out}")
            return 0
        log("!! Kein API-Key in .env (GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY) – "
            "entweder in .env eintragen, --fallback-auto nutzen oder dossier.md per Single-Shot-Subagent auswerten.")
        return 2

    _, _, api_key = _get_credentials()
    sides = tuple((d.get("mode") or {}).get("sides") or ("as_white", "as_black"))
    online_active = bool((d.get("online") or {}).get("active"))
    d_val = dict(d, facts=pipeline.all_facts(pdir))

    user_prompt = (
        f"Erzeuge matchplan.json ausschließlich für die Seite(n): {', '.join(sides)}.\n"
        + ("Ein Online-Account ist aktiv: ergänze `online` in passenden Bullets mit O…-Belegen.\n" if online_active
           else "Kein Online-Account aktiv: kein `online`-Feld verwenden.\n")
        + "\n" + brief_text
    )
    usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    try:
        plan, u1 = _call_provider(prov, model, api_key, SYSTEM_PROMPT, user_prompt, sides, online_active)
        usage = _merge_usage(usage, u1)
    except Exception as ex:  # noqa: BLE001
        log(f"   ! {slug_or_dir}: LLM-Aufruf fehlgeschlagen ({type(ex).__name__}: {ex})")
        if fallback_auto:
            if render_html:
                from .render.html import render_player
                out = render_player(pdir)
                log(f"   -> {out}")
            return 0
        return 1

    problems, warnings = validate_briefing(plan, d_val)
    if problems or warnings:
        feedback = "\n".join([*(f"FEHLER: {x}" for x in problems), *(f"WARNUNG: {x}" for x in warnings)])
        repair_prompt = (
            "Korrigiere das folgende matchplan.json, sodass ALLE Fehler und Warnungen verschwinden. "
            "Ändere nur das Nötigste und gib ausschließlich das korrigierte JSON zurück.\n\n"
            f"Prüfergebnisse:\n{feedback}\n\n"
            f"Bisheriger Entwurf:\n{json.dumps(plan, ensure_ascii=False, indent=1)}\n\n"
            f"Belegbasis:\n{brief_text}"
        )
        try:
            plan2, u2 = _call_provider(prov, model, api_key, SYSTEM_PROMPT, repair_prompt, sides, online_active)
            usage = _merge_usage(usage, u2)
            p2, w2 = validate_briefing(plan2, d_val)
            if len(p2) <= len(problems):
                plan, problems, warnings = plan2, p2, w2
        except Exception as ex:  # noqa: BLE001
            log(f"   ! {slug_or_dir}: Reparatur-Aufruf fehlgeschlagen ({type(ex).__name__}: {ex})")

    if problems:
        log(f"   ! {slug_or_dir}: Matchplan nach Prüfung noch ungültig ({len(problems)} Problem(e)): " + "; ".join(problems[:3]))
        if fallback_auto:
            log(f"   · {slug_or_dir}: Rückfall auf Auto-Kurzplan.")
            if render_html:
                from .render.html import render_player
                out = render_player(pdir)
                log(f"   -> {out}")
            return 0
        return 1

    write_json(pdir / P.MATCHPLAN, plan)
    rc = pipeline.validate(slug_or_dir, restamp=True)
    log(f"   Tokens ({prov}/{model}): Eingabe: {usage['input_tokens']} Tokens, "
        f"Ausgabe: {usage['output_tokens']} Tokens, Gesamt: {usage['total_tokens']} Tokens")
    if render_html and rc == 0:
        from .render.html import render_player
        out = render_player(pdir)
        log(f"   -> {out}")
    return rc
