#!/usr/bin/env python3
"""Print a Markdown table of all tags from the Historian API.

The address comes from HISTORIAN_URL in the .env file (default: http://127.0.0.1:8000).
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def env_value(name: str, default: str) -> str:
    """Read a setting: real environment variable first, then .env, then the default."""
    if os.environ.get(name):
        return os.environ[name]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key.strip() == name and value.strip():
                return value.strip().strip('"').strip("'")
    return default


URL = env_value("HISTORIAN_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/state"

try:
    with urllib.request.urlopen(URL, timeout=5) as resp:
        state = json.load(resp)
except (urllib.error.URLError, OSError) as err:
    sys.exit(f"Cannot reach the Historian API at {URL} ({err}).\n"
             f"Is Group 1's simulation running? Check HISTORIAN_URL in .env.")

print(f"Plant mode: {state.get('plant_mode')}, overall quality: {state.get('quality')}\n")
print("| PLC | Tag | Unit | State kind | Current value | Alarm | Quality | Source |")
print("|---|---|---|---|---|---|---|---|")

count = 0
for plc, tags in state["plcs"].items():
    for tag_id, t in tags.items():
        count += 1
        print(
            f"| {plc} | {tag_id} | {t.get('unit') or '-'} | {t.get('state')} | "
            f"{t.get('value')} | {t.get('alarm')} | {t.get('quality')} | "
            f"{t.get('source') or '-'} |"
        )
print(f"\nTotal tags: {count}")
