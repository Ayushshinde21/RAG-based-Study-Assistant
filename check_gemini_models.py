"""List Gemini models accessible to this API key and verify one model.

Place this file beside the RAG project's .env file, then run:
    python check_gemini_models.py

Uses only Python's standard library. On a successful live test, it updates the
four Gemini model settings in .env and creates a backup first.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

BASE_URL = "https://generativelanguage.googleapis.com/v1/models"
ENV_PATH = Path(__file__).resolve().parent / ".env"
TIMEOUT_SECONDS = 35


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def get_api_key() -> str:
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if key:
        return key
    return (read_env_file(ENV_PATH).get("GEMINI_API_KEY") or "").strip()


def api_request(api_key: str, url: str, payload: dict | None = None) -> dict:
    headers = {"x-goog-api-key": api_key}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    request = Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {}
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            details = json.loads(body).get("error", {})
            message = details.get("message") or body[:700]
            status = details.get("status") or "HTTP_ERROR"
        except (ValueError, AttributeError):
            message = body[:700] or str(exc)
            status = "HTTP_ERROR"
        raise RuntimeError(f"HTTP {exc.code} ({status}): {message}") from None
    except URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from None
    except TimeoutError:
        raise RuntimeError("Request timed out. Check your internet connection and retry.") from None


def list_accessible_models(api_key: str) -> list[dict]:
    models: list[dict] = []
    page_token = None

    # The current project uses google-genai 3.x, whose Gemini Developer API
    # default is v1. Query the same API version used by the application.
    for _ in range(20):
        params = {"pageSize": 1000}
        if page_token:
            params["pageToken"] = page_token
        result = api_request(api_key, f"{BASE_URL}?{urlencode(params)}")
        models.extend(result.get("models") or [])
        page_token = result.get("nextPageToken")
        if not page_token:
            break

    return models


def get_generation_methods(model: dict) -> list[str]:
    methods = (
        model.get("supportedGenerationMethods")
        or model.get("supported_generation_methods")
        or model.get("supportedActions")
        or model.get("supported_actions")
        or []
    )
    if isinstance(methods, str):
        return [methods]
    return [str(item) for item in methods]


def supports_generate_content(model: dict) -> bool:
    methods = {item.replace("_", "").lower() for item in get_generation_methods(model)}
    return "generatecontent" in methods


def model_id(model: dict) -> str:
    name = str(model.get("name") or "").strip()
    return name.removeprefix("models/")


def token_limit(value) -> str:
    try:
        return f"{int(value):,}" if value is not None else "-"
    except (TypeError, ValueError):
        return "-"


def test_model(api_key: str, selected_model: str) -> str:
    url = f"{BASE_URL}/{quote(selected_model, safe='-_.')}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": "Reply with exactly: OK"}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 8},
    }
    result = api_request(api_key, url, payload)
    candidates = result.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    text = " ".join(str(part.get("text") or "") for part in parts).strip()
    if not text:
        prompt_feedback = result.get("promptFeedback") or {}
        block_reason = prompt_feedback.get("blockReason")
        raise RuntimeError(
            f"The API call returned no text. Block reason: {block_reason or 'not reported'}"
        )
    return text


def update_env(path: Path, selected_model: str) -> Path | None:
    updates = {
        "AI_PROVIDER": "auto",
        "GEMINI_MODEL": selected_model,
        "GEMINI_SUMMARY_MODEL": selected_model,
        "GEMINI_DETAILED_NOTES_MODEL": selected_model,
        "GEMINI_LECTURE_MAP_MODEL": selected_model,
    }

    original = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    lines = original.splitlines()
    found: set[str] = set()
    new_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        candidate = stripped[7:].strip() if stripped.startswith("export ") else stripped
        if "=" in candidate and not candidate.startswith("#"):
            key = candidate.split("=", 1)[0].strip()
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                found.add(key)
                continue
        new_lines.append(line)

    if new_lines and new_lines[-1].strip():
        new_lines.append("")
    for key, value in updates.items():
        if key not in found:
            new_lines.append(f"{key}={value}")

    updated = "\n".join(new_lines).rstrip() + "\n"
    if updated == original:
        return None

    backup_path = None
    if path.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = path.with_name(f".env.backup_{stamp}")
        shutil.copy2(path, backup_path)

    path.write_text(updated, encoding="utf-8", newline="\n")
    return backup_path


def main() -> int:
    print("=" * 68)
    print("GEMINI API KEY MODEL CHECKER")
    print("=" * 68)
    print(f".env file: {ENV_PATH}")

    api_key = get_api_key()
    if not api_key:
        print("\nGEMINI_API_KEY was not found.")
        print("Add GEMINI_API_KEY=your_key to the .env file beside this script.")
        return 1

    print("\nChecking models accessible to this API key (Gemini API v1)...")
    try:
        all_models = list_accessible_models(api_key)
    except RuntimeError as exc:
        print(f"\nCould not list models: {exc}")
        print("Check that the key came from Google AI Studio and that the Gemini API is enabled.")
        return 1

    usable = [item for item in all_models if model_id(item) and supports_generate_content(item)]
    usable.sort(key=lambda item: ("flash" not in model_id(item).lower(), model_id(item).lower()))

    if not usable:
        print("\nThe API returned no models advertising generateContent support.")
        print(f"Models returned: {len(all_models)}")
        print("Check the API key's project access and try again.")
        return 1

    print(f"\nFound {len(usable)} model(s) that advertise text generation support:\n")
    print(f"{'No.':<5} {'Model ID':<44} {'Input tokens':>14} {'Output tokens':>15}")
    print("-" * 84)
    for number, item in enumerate(usable, start=1):
        print(
            f"{number:<5} {model_id(item):<44} "
            f"{token_limit(item.get('inputTokenLimit') or item.get('input_token_limit')):>14} "
            f"{token_limit(item.get('outputTokenLimit') or item.get('output_token_limit')):>15}"
        )

    flash_count = sum("flash" in model_id(item).lower() for item in usable)
    print(f"\nFlash-family text models found: {flash_count}")
    print("A model appearing here means the key's model catalogue lists it; the live test checks actual generation access.")

    default_choice = 1
    choice_text = input(
        f"\nEnter model number to run a tiny live test and update .env [default {default_choice}], or Q to quit: "
    ).strip()
    if choice_text.lower() == "q":
        print("\nNo .env settings were changed.")
        return 0
    choice_text = choice_text or str(default_choice)
    try:
        choice = int(choice_text)
        if not 1 <= choice <= len(usable):
            raise ValueError
    except ValueError:
        print("Invalid model number. No .env settings were changed.")
        return 1

    selected = model_id(usable[choice - 1])
    print(f"\nTesting {selected} with a very small prompt...")
    try:
        response_text = test_model(api_key, selected)
    except RuntimeError as exc:
        print(f"\nLIVE TEST FAILED: {exc}")
        print("No model settings were written to .env. Choose another listed model and retry.")
        return 1

    print(f"LIVE TEST PASSED. Model response: {response_text[:120]}")
    try:
        backup = update_env(ENV_PATH, selected)
    except OSError as exc:
        print(f"\nModel works, but .env could not be updated: {exc}")
        print("Add the following lines to your .env manually:")
        print_env_settings(selected)
        return 1

    print(f"\nUpdated .env with model: {selected}")
    if backup:
        print(f"Previous .env backed up to: {backup.name}")
    else:
        print("No backup was needed because the settings already matched.")
    print("\nConfigured settings:")
    print_env_settings(selected)
    print("\nRestart the FastAPI server after this script finishes.")
    return 0


def print_env_settings(selected: str) -> None:
    print(f"AI_PROVIDER=auto")
    print(f"GEMINI_MODEL={selected}")
    print(f"GEMINI_SUMMARY_MODEL={selected}")
    print(f"GEMINI_DETAILED_NOTES_MODEL={selected}")
    print(f"GEMINI_LECTURE_MAP_MODEL={selected}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nCancelled by user.")
        raise SystemExit(130)
