import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot.gemini import BASE, discover_latest_flash  # noqa: E402

key = os.environ["GEMINI_API_KEY"]
r = requests.get(
    f"{BASE}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": key}, timeout=15
)
r.raise_for_status()
for m in r.json().get("models", []):
    if "generateContent" in m.get("supportedGenerationMethods", []):
        print(m["name"].removeprefix("models/"))
print("\nTự chọn:", discover_latest_flash(key))
