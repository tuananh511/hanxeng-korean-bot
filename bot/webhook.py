"""Xử lý những gì Telegram gửi tới webhook: nút bấm, lệnh trong chat, và câu trả lời quiz."""
from typing import Callable

from . import models, srs, util
from .commands import handle_command, sync_menu
from .config import Settings
from .daily import exam_invite_rows, invite_rows, recap_invite_rows
from .exam import send_exam
from .gemini import GeminiClient, GeminiError
from .lesson import start_lesson
from .recap import send_recap
from .store import Store, acquire, finish, release
from .telegram import Telegram


def handle_update(
    cfg: Settings,
    update: dict,
    store: Store | None = None,
    tg: Telegram | None = None,
    gemini: GeminiClient | None = None,
) -> str:
    if not _is_ours(cfg, update):
        return "ignored: sai chat"

    store = store or Store(cfg.redis_url, cfg.redis_token)
    tg = tg or Telegram(cfg.telegram_token, cfg.chat_id)
    sync_menu(store, tg)

    if answer := update.get("poll_answer"):
        return srs.record_answer(store, answer["poll_id"], answer.get("option_ids") or [], util.today_vn())
    if message := update.get("message"):
        return handle_command(
            cfg, store, tg, gemini, message.get("text") or "", update.get("update_id"), util.today_vn())
    if cq := update.get("callback_query"):
        return _handle_button(cfg, store, tg, gemini, cq)
    return "ignored"


def _is_ours(cfg: Settings, update: dict) -> bool:
    """Chỉ nhận từ đúng chat đã cấu hình."""
    ours = str(cfg.chat_id)
    if answer := update.get("poll_answer"):
        # poll_answer không có chat. Chat riêng: chat id = user id. Nhóm (id âm): poll lạ sẽ bị loại ở bước sau.
        return ours.startswith("-") or str((answer.get("user") or {}).get("id")) == ours
    msg = update.get("message") or (update.get("callback_query") or {}).get("message") or {}
    return str((msg.get("chat") or {}).get("id")) == ours


def _handle_button(cfg: Settings, store: Store, tg: Telegram, gemini: GeminiClient | None, cq: dict) -> str:
    action, _, day = (cq.get("data") or "").partition(":")
    message_id = cq["message"].get("message_id")
    today = util.today_vn().isoformat()

    if action == "model":  # nút chọn model không gắn với ngày; phần sau dấu : là tên model
        return models.choose(cfg, store, tg, cq["id"], message_id, day)

    if day != today:
        tg.answer_callback(cq["id"], "Nút này đã hết hạn")
        tg.edit_text(message_id, "⌛ Lời mời này đã hết hạn.")
        return "expired"

    if action == "skip":
        tg.answer_callback(cq["id"], "Ok, hẹn bạn hôm sau!")
        tg.edit_text(message_id, "😴 Ok, hôm nay nghỉ. Hẹn bạn hôm sau!")
        return "skipped"

    if action == "learn":
        return _run_once(
            store, tg, cq["id"], message_id,
            lock_key=f"lesson:{today}",
            job=lambda: start_lesson(cfg, store, tg, gemini),
            name="bài mới",
            rows=invite_rows(today),
        )

    if action == "exam":
        return _run_once(
            store, tg, cq["id"], message_id,
            lock_key=f"exam:{today}",
            job=lambda: send_exam(cfg, store, tg),
            name="bài kiểm tra tổng",
            rows=exam_invite_rows(today),
        )

    if action == "recap":
        return _run_once(
            store, tg, cq["id"], message_id,
            lock_key=f"recap:{today}",
            job=lambda: send_recap(cfg, store, tg, util.today_vn()),
            name="bài ôn tuần",
            rows=recap_invite_rows(today),
        )

    tg.answer_callback(cq["id"])
    return "ignored"


def _run_once(
    store: Store, tg: Telegram, callback_id: str, message_id, *,
    lock_key: str, job: Callable[[], str | None], name: str, rows,
) -> str:
    """Chạy job tối đa 1 lần mỗi ngày; chặn bấm đúp và Telegram gửi lại. Lỗi thì trả lại nút để bấm lại."""
    if not acquire(store, lock_key):
        tg.answer_callback(callback_id, f"Hôm nay đã gửi hoặc đang soạn {name} rồi")
        return "duplicate"

    tg.answer_callback(callback_id, f"Đang soạn {name}…")
    tg.edit_text(message_id, f"⏳ Đang soạn {name}…")
    try:
        result = job()
    except Exception as ex:
        release(store, lock_key)
        text = ex.hint if isinstance(ex, GeminiError) else f"⚠️ Soạn {name} bị lỗi. Bấm lại để thử lần nữa nhé."
        tg.edit_text(message_id, text, rows=rows)
        raise

    if result is None:
        release(store, lock_key)
        tg.edit_text(message_id, "Chưa có từ nào để ôn, mai mình học cụm mới nhé!")
        return "empty"
    finish(store, lock_key)
    tg.edit_text(message_id, f"✅ Đã gửi {name} hôm nay.")
    return result
