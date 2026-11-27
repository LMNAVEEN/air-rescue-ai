"""LLM wrapper. The LLM only EXPLAINS - it never decides. Every call has a template fallback,
so the app runs with no API key and no internet.

Provider order: Groq (GROQ_API_KEY) -> Gemini (GEMINI_API_KEY) -> templates."""
import json
import os
import urllib.request

from .. import config

GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
TIMEOUT_S = 8
SYSTEM_RULE = ("You are explaining a transport recovery decision that was already made by a deterministic "
               "optimiser. Use ONLY the numbers and facts in the supplied JSON. Do not invent numbers, "
               "flights, or passengers. Be concise (max 3 sentences).")


def provider() -> str:
    if config.GROQ_API_KEY:
        return "groq"
    if config.GEMINI_API_KEY:
        return "gemini"
    return "template"


def available() -> bool:
    return provider() != "template"


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "air-rescue-ai", **headers})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read())


def _groq(prompt: str) -> str:
    data = _post("https://api.groq.com/openai/v1/chat/completions",
                 {"model": GROQ_MODEL, "temperature": 0.2, "max_tokens": 220,
                  "messages": [{"role": "system", "content": SYSTEM_RULE}, {"role": "user", "content": prompt}]},
                 {"Authorization": f"Bearer {config.GROQ_API_KEY}"})
    return data["choices"][0]["message"]["content"].strip()


def _gemini(prompt: str) -> str:
    data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}",
                 {"contents": [{"parts": [{"text": f"{SYSTEM_RULE}\n\n{prompt}"}]}]}, {})
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def model_name() -> str | None:
    return {"groq": GROQ_MODEL, "gemini": GEMINI_MODEL}.get(provider())


def chat(system: str, user: str, fallback: str) -> tuple[str, str]:
    """Free-form call with a custom system prompt. Returns (text, source); falls back to `fallback`."""
    p = provider()
    if p == "template":
        return fallback, "template"
    try:
        if p == "groq":
            data = _post("https://api.groq.com/openai/v1/chat/completions",
                         {"model": GROQ_MODEL, "temperature": 0.3, "max_tokens": 300,
                          "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                         {"Authorization": f"Bearer {config.GROQ_API_KEY}"})
            text = data["choices"][0]["message"]["content"].strip()
        else:
            text = _gemini(f"{system}\n\n{user}")
        return (text, p) if text else (fallback, "template")
    except Exception:
        return fallback, "template"


def generate(facts: dict, instruction: str, fallback: str) -> tuple[str, str]:
    """Return (text, source) where source is 'groq', 'gemini' or 'template'."""
    p = provider()
    if p == "template":
        return fallback, "template"
    prompt = f"Task: {instruction}\n\nFACTS:\n{json.dumps(facts, default=str)}"
    try:
        text = _groq(prompt) if p == "groq" else _gemini(prompt)
        return (text, p) if text else (fallback, "template")
    except Exception:
        return fallback, "template"
