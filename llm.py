"""Gemini helper for the LangGraph version."""

import json
import re

from langchain_google_genai import ChatGoogleGenerativeAI

import config


def get_llm(temperature=0.0):
    key = config.GEMINI_API_KEY or os_environ_key()
    if not key:
        raise RuntimeError(
            "Missing Gemini key. Put it in gemini_key.txt next to the bot, "
            "or set GEMINI_API_KEY in your terminal."
        )
    return ChatGoogleGenerativeAI(
        model=config.GEMINI_MODEL,
        google_api_key=key,
        temperature=temperature,
    )


def os_environ_key():
    import os

    return os.environ.get("GEMINI_API_KEY", "")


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
    reply = get_llm().invoke(messages)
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
