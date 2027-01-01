"""Gemini helper for the LangGraph version."""

import json
import os
import re
import urllib.parse
import urllib.request

from langchain_google_genai import ChatGoogleGenerativeAI

import config

# Tried in order if we cannot get the model list from Google.
FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
]

_models_cache = None   # model names Google lists for this key
_dead = set()          # model names that failed with "not found"
_announced = None      # last model name we printed


def os_environ_key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


def get_key():
    key = config.GEMINI_API_KEY or os_environ_key()
    if not key:
        raise RuntimeError(
            "Missing Gemini key. Put it in gemini_key.txt next to the bot, "
            "or set GEMINI_API_KEY in your terminal."
        )
    return key


def list_models(key):
    """Ask Google which Gemini models this key can use right now."""
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models?key="
        + urllib.parse.quote(key, safe="")
    )
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:
        print(f"  [ai] could not list Gemini models: {exc}")
        return []
    names = []
    for item in data.get("models", []):
        methods = item.get("supportedGenerationMethods") or []
        name = (item.get("name") or "").replace("models/", "")
        if methods and "generateContent" not in methods:
            continue
        if name.startswith("gemini"):
            names.append(name)
    return names


def _model_score(name):
    """Higher is better. Prefer fast, cheap flash models, newest first."""
    low = name.lower()
    bad = (
        "image", "tts", "audio", "embedding", "robotics",
        "computer-use", "veo", "native-audio", "learnlm",
    )
    if any(word in low for word in bad):
        return -100
    score = 0
    if "flash" in low:
        score += 20
    if "lite" in low:
        score += 4
    if "preview" in low or "exp" in low:
        score -= 5
    if "latest" in low:
        score += 2
    ver = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
    if ver:
        score += (int(ver.group(1)) * 10 + int(ver.group(2) or 0)) / 100.0
    return score


def known_models():
    global _models_cache
    if _models_cache is None:
        _models_cache = list_models(get_key())
    return _models_cache


def choose_model():
    names = [n for n in known_models() if n not in _dead]
    if names:
        names.sort(key=_model_score, reverse=True)
        return names[0]
    for name in [config.GEMINI_MODEL] + FALLBACK_MODELS:
        if name and name not in _dead:
            return name
    return config.GEMINI_MODEL or FALLBACK_MODELS[0]


def get_llm(temperature=0.0, model=None):
    return ChatGoogleGenerativeAI(
        model=model or choose_model(),
        google_api_key=get_key(),
        temperature=temperature,
    )


def _model_gone(exc):
    text = str(exc)
    low = text.lower()
    return any(
        part in low
        for part in (
            "not_found",
            "not found",
            "no longer available",
            "not available",
            "does not exist",
        )
    )


def _invoke(messages, temperature=0.0):
    """Call Gemini. If Google says the model is gone, pick another and retry."""
    global _announced
    last = None
    for _ in range(4):
        model = choose_model()
        try:
            reply = get_llm(temperature, model=model).invoke(messages)
        except Exception as exc:
            if not _model_gone(exc):
                raise
            _dead.add(model)
            last = exc
            print(f"  [ai] model {model} is not usable, trying another...")
            continue
        if _announced != model:
            _announced = model
            print(f"  [ai] using Gemini model: {model}")
        return reply
    raise last if last else RuntimeError("No working Gemini model found")


def _text(reply):
    content = reply.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content)


def ask_text(prompt, system=""):
    messages = []
    if system:
        messages.append(("system", system))
    messages.append(("human", prompt))
    reply = _invoke(messages)
    return _text(reply).strip()


def ask_json(prompt, system=""):
    text = ask_text(prompt + "\n\nReply with only valid JSON.", system=system)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise ValueError(f"No JSON in model reply: {text[:200]}")
        return json.loads(match.group(0))


def pick(question, options):
    """Ask Gemini to choose from a numbered list. Return the chosen positions (0-based).

    Used when the fixed steps do not find the right link or button on a page.
    """
    if not options:
        return []
    numbered = "\n".join(f"{i + 1}. {o}" for i, o in enumerate(options))
    prompt = (
        f"{question}\n\nChoices:\n{numbered}\n\n"
        'Reply with only JSON: {"picks": [numbers of the best choices]}'
    )
    try:
        data = ask_json(
            prompt,
            system="You pick the best choices from a numbered list. Reply with only JSON.",
        )
    except Exception as exc:
        print(f"  [ai] could not get an answer: {exc}")
        return []
    raw = data.get("picks", [])
    if not isinstance(raw, list):
        raw = [raw]
    chosen = []
    for item in raw:
        try:
            i = int(item) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(options) and i not in chosen:
            chosen.append(i)
    return chosen
