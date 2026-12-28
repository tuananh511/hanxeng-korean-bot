"""Chạy phần "mỗi sáng" một lần trên máy (gửi tin thật lên Telegram, dùng Redis thật).

Cần đủ biến môi trường như .env.example. Muốn thử riêng một chế độ: đặt FORCE_MODE=learn, review, exam hoặc recap.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot.config import load_settings  # noqa: E402
from bot.daily import run_daily  # noqa: E402

print(run_daily(load_settings()))
