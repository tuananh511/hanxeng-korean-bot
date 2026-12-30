"""Đăng ký webhook cho bot (chạy 1 lần sau khi deploy).

    uv run --env-file .env python scripts/set_webhook.py https://<project>.vercel.app/   # đăng ký
    uv run --env-file .env python scripts/set_webhook.py info                            # chỉ xem trạng thái

Cần biến môi trường TELEGRAM_BOT_TOKEN và WEBHOOK_SECRET (giống trên Vercel).
"""
import os
import sys

import requests


def call(method: str, **payload):
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}"
    try:
        return requests.post(url, json=payload, timeout=15).json()
    except (requests.RequestException, ValueError) as ex:
        sys.exit(f"{method} lỗi: {type(ex).__name__}")  # không in chi tiết: URL có token


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] != "info":
        print("setWebhook:", call(
            "setWebhook",
            url=sys.argv[1],
            secret_token=os.environ["WEBHOOK_SECRET"],
            allowed_updates=["callback_query", "message", "poll_answer"],
            drop_pending_updates=True,
        ))
        print("setMyCommands:", call("setMyCommands", commands=[
            {"command": "hoc", "description": "Học thêm 1 cụm"},
            {"command": "tiendo", "description": "Xem tiến độ"},
            {"command": "model", "description": "Chọn model Gemini"},
        ]))
    print("getWebhookInfo:", call("getWebhookInfo"))
