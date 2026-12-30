"""Xem model Gemini nào dùng được miễn phí với key này. Gọi thử mỗi model 1 lần.

    uv run --env-file .env python scripts/check_models.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot.gemini import automatic_models, available_models, probe  # noqa: E402
from bot.models import PROBLEMS  # noqa: E402

key = os.environ["GEMINI_API_KEY"]
for name in available_models(key):
    print(f"{name}: {PROBLEMS.get(probe(key, name), 'dùng được')}")
print("\nTự chọn:", ", ".join(automatic_models(key)))
