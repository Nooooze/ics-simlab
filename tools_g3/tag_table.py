#!/usr/bin/env python3
"""Print a Markdown table of all tags from the Historian API."""
import json
import urllib.request

URL = "http://127.0.0.1:8000/api/state"

with urllib.request.urlopen(URL, timeout=5) as resp:
    state = json.load(resp)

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
