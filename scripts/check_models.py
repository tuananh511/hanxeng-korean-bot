"""Xem model nào đang dùng được với key này: soạn thử một bài thật bằng từng model (tốn 1 đến 2 lượt mỗi model).

Thử cả model trả phí, nên key đã bật thanh toán sẽ bị tính tiền.

    uv run --env-file .env python scripts/check_models.py
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot.gemini import GeminiClient, GeminiError, automatic_models, list_models  # noqa: E402
from bot.lesson import SCHEMA, build_prompt, is_valid  # noqa: E402

key = os.environ["GEMINI_API_KEY"]
prompt = build_prompt("TOPIK I (người mới bắt đầu)", "đồ ăn thức uống", [], "noi")
print("Tự chọn:", ", ".join(automatic_models(key)), "\n")
for name in sorted(list_models(key)):
    client, start = GeminiClient(key, (name,)), time.monotonic()
    client._candidates = lambda name=name: iter([name])  # chỉ thử đúng model này, không chuyển sang model khác
    try:
        word, _ = client.generate_json(prompt, SCHEMA, is_valid)
        result = f"dùng được, ví dụ: {word['phrase']} = {word['phrase_vi']}"
    except GeminiError:
        result = client.failures[name]
    print(f"{name} ({time.monotonic() - start:.0f} giây): {result}")
