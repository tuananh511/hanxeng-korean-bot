"""Tìm TELEGRAM_CHAT_ID: nhắn cho bot 1 tin bất kỳ, rồi chạy

    uv run --env-file .env python scripts/get_chat_id.py

Chỉ dùng được khi CHƯA đăng ký webhook (webhook làm getUpdates ngừng hoạt động).
"""
from set_webhook import call

reply = call("getUpdates")
if not reply.get("ok"):
    raise SystemExit(f"getUpdates lỗi: {reply.get('description')}")
chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("type") for u in reply["result"] if "message" in u}
for chat_id, kind in chats.items():
    print(f"TELEGRAM_CHAT_ID={chat_id}  ({kind})")
if not chats:
    print("Chưa thấy tin nhắn nào. Hãy nhắn cho bot 1 tin rồi chạy lại.")
