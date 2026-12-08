"""Verify the server's Groq API key and configured model without printing secrets."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import requests
from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)

API_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"
TASK_MODEL_DEFAULTS = {
    "GROQ_SUMMARY_MODEL": "openai/gpt-oss-20b",
    "GROQ_DETAILED_NOTES_MODEL": "openai/gpt-oss-120b",
    "GROQ_QUIZ_MODEL": "openai/gpt-oss-20b",
    "GROQ_CHAT_MODEL": None,
}


def main() -> int:
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    local_values = dotenv_values(PROJECT_ROOT / ".env")
    if not api_key:
        api_key = (local_values.get("GROQ_API_KEY") or "").strip()

    base_model = (os.getenv("GROQ_MODEL") or local_values.get("GROQ_MODEL") or DEFAULT_MODEL).strip()
    model_names = {base_model}
    for env_name, default_model in TASK_MODEL_DEFAULTS.items():
        configured = os.getenv(env_name) or local_values.get(env_name) or default_model or base_model
        model_names.add(str(configured).strip())
    model_names.discard("")

    if not api_key:
        print("FAIL: GROQ_API_KEY is missing from the server environment and local .env file.")
        return 2

    try:
        response = requests.get(
            f"{API_BASE_URL}/models",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=(5, 15),
        )
    except requests.RequestException as exc:
        print(f"FAIL: Could not reach Groq ({exc.__class__.__name__}). Check server internet/DNS/firewall access.")
        return 3

    if response.status_code == 401:
        print("FAIL: Groq rejected GROQ_API_KEY (HTTP 401). Create a new active Groq API key and update the server secret.")
        return 4
    if response.status_code == 403:
        print("FAIL: Groq denied access (HTTP 403). Check the key's project/account permissions.")
        return 5
    if response.status_code == 429:
        print("FAIL: Groq rate-limited the model-list request (HTTP 429). Try again later.")
        return 6
    if not response.ok:
        print(f"FAIL: Groq model-list request returned HTTP {response.status_code}.")
        return 7

    try:
        payload = response.json()
        models = {
            item.get("id")
            for item in payload.get("data", [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
    except (ValueError, AttributeError, TypeError):
        print("FAIL: Groq returned an unexpected model-list response.")
        return 8

    missing_models = sorted(model_names - models)
    if missing_models:
        print("FAIL: API key was accepted, but these configured models are unavailable: " + ", ".join(missing_models))
        return 9

    print("OK: Groq accepted the configured API key.")
    for model_name in sorted(model_names):
        print(f"OK: Configured model '{model_name}' is available to this key.")
    print("The key itself is never displayed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
