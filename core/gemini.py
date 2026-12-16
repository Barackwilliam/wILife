"""
Google Gemini (generativelanguage API) — Kiswahili kizuri, na free tier.

Key: GEMINI_API_KEY (aistudio.google.com → Get API key). Model ikiondolewa na
Google (HTTP 404), tunauliza orodha ya model zilizopo na kuchagua "flash" bora.
"""

import logging
import re
import time

import requests
from django.conf import settings

log = logging.getLogger("core.agent")

BASE = "https://generativelanguage.googleapis.com/v1beta"
# Desemba 2026: gemini-2.5-* inarudisha 404 kwa key mpya; Google inapendekeza 3.8 Flash.
DEFAULT_MODEL = "gemini-3.8-flash"
PREFERRED = ("gemini-3.8-flash", "gemini-3.1-pro-preview", "gemini-flash-latest", "gemini-2.5-flash",
             "gemini-2.0-flash", "gemini-2.5-pro")
_replacements = {}
# Seva za Google zimejaa ("high demand") au kikomo cha dakika: jaribu tena baada ya
# sekunde hizi, kisha jaribu model nyingine ya Gemini kabla ya kumwachia Groq.
BUSY = (429, 500, 503)
RETRY_WAITS = (2, 5)
_models_cache = {"at": 0.0, "ids": []}
last_used = {"model": ""}   # model ya Gemini iliyojibu mara ya mwisho (kwa kitufe cha "Jaribu")


class GeminiError(Exception):
    pass


def enabled():
    return bool(getattr(settings, "GEMINI_API_KEY", ""))


def _key():
    return {"key": settings.GEMINI_API_KEY}


def available_models(timeout=10):
    if _models_cache["ids"] and time.monotonic() - _models_cache["at"] < 3600:
        return list(_models_cache["ids"])
    r = requests.get(f"{BASE}/models", params=_key(), timeout=timeout)
    if r.status_code != 200:
        raise GeminiError(f"gemini models HTTP {r.status_code}: {r.text[:200]}")
    ids = [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
           if "generateContent" in m.get("supportedGenerationMethods", [])]
    _models_cache.update(at=time.monotonic(), ids=ids)
    return ids


def _version(name):
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def replacement_models(current, error_text=""):
    """
    Model za kujaribu badala ya iliyoondolewa: kwanza ile Google inayoipendekeza
    kwenye ujumbe wa 404 ("... use models/gemini-3.8-flash"), kisha za familia
    ileile (flash/pro) kutoka orodha ya Google, mpya zaidi kwanza.
    """
    out = []
    m = re.search(r"use (?:models/)?(gemini-[\w.\-]+)", error_text or "")
    if m:
        out.append(m.group(1).rstrip("."))
    try:
        ids = available_models()
    except (GeminiError, requests.RequestException):
        ids = []
    family = "pro" if "pro" in current else "flash"
    special = ("tts", "image", "audio", "live", "embedding", "thinking", "exp", "lite")
    same = [n for n in ids if family in n and not any(x in n for x in special)]
    same.sort(key=lambda n: ("preview" not in n, _version(n)), reverse=True)
    out += same + [n for n in PREFERRED if n in ids]
    seen = set()
    return [n for n in out if not (n in seen or seen.add(n)) and n != current]


def backup_models(current):
    """
    Model nyingine za Gemini za kujaribu pale `current` imejaa (503/429): flash
    nyingine mpya zaidi, kisha flash-lite, kisha pro. Haziwekwi kama mbadala wa
    kudumu — msongamano ni wa muda.
    """
    try:
        ids = available_models()
    except (GeminiError, requests.RequestException):
        ids = []
    special = ("tts", "image", "audio", "live", "embedding", "thinking", "exp", "computer", "robotics")
    usable = [n for n in ids if n.startswith("gemini-") and n != current and not any(x in n for x in special)
              and _version(n) >= 3]
    usable.sort(key=lambda n: _version(n), reverse=True)
    flash = [n for n in usable if "flash" in n and "lite" not in n]
    lite = [n for n in usable if "flash" in n and "lite" in n]
    pro = [n for n in usable if "pro" in n]
    return (flash + lite + pro)[:3]


def thinking_config(name):
    """
    Kiwango cha chini cha "kufikiri" kinachokubalika na model (kasi + tokens chache).
    2.5 Flash: thinkingBudget 0 (zima). Gemini 3+ haikubali thinkingBudget 0 (inarudisha
    400), kwa hiyo tunatumia thinkingLevel: 'minimal' kwa Lite, 'low' kwa nyingine.
    """
    if _version(name) < 3:
        return None if "pro" in name else {"thinkingBudget": 0}
    return {"thinkingLevel": "minimal" if "lite" in name else "low"}


def generation_config(name, temperature, max_tokens, json_mode=False, thinking=True):
    config = {"temperature": temperature, "maxOutputTokens": max_tokens}
    think = thinking_config(name) if thinking else None
    if "pro" in name:
        config["maxOutputTokens"] = max_tokens + 2048       # Pro "hufikiri" kabla ya kujibu
    elif think and "thinkingLevel" in think:
        config["maxOutputTokens"] = max_tokens + 1024       # tokens za kufikiri zinahesabiwa ndani ya kikomo
    if think:
        config["thinkingConfig"] = think
    if json_mode:
        config["responseMimeType"] = "application/json"
    return config


def _daily_quota_gone(r):
    """429 ya kikomo cha siku haitapona kwa kusubiri sekunde chache."""
    return r.status_code == 429 and "perday" in r.text.replace("_", "").replace(" ", "").lower()


def _when_busy(post, current, r):
    """
    Gemini imejibu 503/500/429: subiri kidogo ujaribu tena model ileile, kisha
    jaribu model nyingine za Gemini. Inarudisha jibu la mwisho (200 au kosa).
    """
    if not _daily_quota_gone(r):
        for wait in RETRY_WAITS:
            log.warning("gemini %s busy (HTTP %s); retrying in %ss", current, r.status_code, wait)
            time.sleep(wait)
            r = post(current)
            if r.status_code not in BUSY:
                return r
    for name in backup_models(current):
        log.warning("gemini %s busy (HTTP %s); trying %s", current, r.status_code, name)
        r2 = post(name)
        if r2.status_code == 200:
            return r2
        if r2.status_code in BUSY or r2.status_code == 404:
            r = r2 if r2.status_code != 404 else r
            continue
        return r2
    return r


def chat(system, user_content, model=None, max_tokens=900, temperature=0.3, timeout=30, json_mode=False):
    """Rudisha jibu la maandishi. GeminiError kwa kosa lolote."""
    if not enabled():
        raise GeminiError("GEMINI_API_KEY is not set")
    wanted = model or getattr(settings, "GEMINI_MODEL", "") or DEFAULT_MODEL
    current = _replacements.get(wanted, wanted)

    def post(name, thinking=True):
        config = generation_config(name, temperature, max_tokens, json_mode, thinking)
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user_content}]}],
                "generationConfig": config}
        r = requests.post(f"{BASE}/models/{name}:generateContent", params=_key(), json=body, timeout=timeout)
        if r.status_code == 400 and thinking and thinking_config(name):
            # model hii haikubali thinkingConfig tuliyotuma -> jaribu tena bila
            log.warning("gemini %s rejected thinkingConfig; retrying without", name)
            r = post(name, thinking=False)
        if r.status_code == 200:
            last_used["model"] = name
        return r

    r = post(current)
    tried = {current}
    for _ in range(3):   # model imeondolewa (404) -> jaribu iliyopendekezwa na Google / mpya zaidi
        if r.status_code != 404:
            break
        replacement = next((n for n in replacement_models(current, r.text) if n not in tried), None)
        if not replacement:
            break
        log.warning("gemini model %s is unavailable; trying %s", current, replacement)
        tried.add(replacement)
        current = replacement
        r = post(replacement)
        if r.status_code == 200:
            _replacements[wanted] = replacement
    if r.status_code in BUSY:
        r = _when_busy(post, current, r)
    if r.status_code != 200:
        raise GeminiError(f"gemini HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise GeminiError(f"gemini returned nothing ({reason})")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        raise GeminiError(f"gemini empty reply ({candidates[0].get('finishReason', '?')})")
    return text
