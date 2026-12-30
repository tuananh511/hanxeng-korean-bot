"""Lệnh /model: chọn model Gemini MIỄN PHÍ ngay trong chat.

Google không có API nào nói model nào miễn phí, nên bot loại các dòng trả phí đã biết rồi gọi thử từng model còn lại:
hạn mức bằng 0 thì ẩn. Kết quả nhớ 1 ngày để mở menu nhiều lần không tốn lượt.
Lựa chọn nằm ở Redis và được ưu tiên hơn GEMINI_MODELS. Model đã chọn mà lỗi thì vẫn chuyển sang các model sau.
"""
import json
from concurrent.futures import ThreadPoolExecutor

import requests

from . import gemini
from .config import Settings
from .store import Store
from .telegram import Telegram

KEY = "gemini_model"
CACHE = "free_models"
CACHE_TTL = 86400
AUTO = "auto"        # nút "Tự động": bỏ lựa chọn, quay về GEMINI_MODELS hoặc tự tìm
RESCAN = "scan"      # nút "Kiểm tra lại": bỏ kết quả đã nhớ
MAX_SHOWN = 8
PROBLEMS = {
    gemini.BUSY: "đang hết lượt miễn phí, thử lại sau",
    gemini.PAID: "không có lượt miễn phí",
    gemini.CLOSED: "Google không mở model này cho key của bạn",
    gemini.UNKNOWN: "Google chưa trả lời được, thử lại sau",
}


def preferred(cfg: Settings, store: Store) -> tuple[str, ...]:
    """Thứ tự model để thử: bạn chọn bằng /model, rồi GEMINI_MODELS. Trống thì GeminiClient tự tìm."""
    chosen = store.cmd("GET", KEY)
    return tuple(dict.fromkeys([*([chosen] if chosen else []), *cfg.gemini_models]))


def free_models(cfg: Settings, store: Store, tg: Telegram) -> list[str]:
    cached = store.cmd("GET", CACHE)
    if cached:
        return json.loads(cached)
    names = gemini.available_models(cfg.gemini_key)[:MAX_SHOWN]
    if not names:
        return []
    tg.text("⏳ Đang kiểm tra model nào miễn phí…")
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        results = list(pool.map(lambda name: gemini.probe(cfg.gemini_key, name), names))
    free = [name for name, result in zip(names, results) if result not in (gemini.PAID, gemini.CLOSED)]
    if free and gemini.UNKNOWN not in results:  # chưa rõ hết thì lần sau kiểm tra lại
        store.cmd("SET", CACHE, json.dumps(free), "EX", CACHE_TTL)
    return free


def send_menu(cfg: Settings, store: Store, tg: Telegram) -> str:
    try:
        names = free_models(cfg, store, tg)
    except requests.RequestException:
        tg.text("⚠️ Chưa lấy được danh sách model từ Google. Lát nữa gõ /model lại nhé.")
        return "failed: không có danh sách model"
    if not names:
        tg.text("⚠️ Không thấy model miễn phí nào cho key này. Kiểm tra tại aistudio.google.com/rate-limit nhé.")
        return "failed: không có model miễn phí"

    chosen = store.cmd("GET", KEY)
    if chosen:
        current = f"{chosen} (bạn chọn)"
        if chosen not in names:
            current += "\n⚠️ Model này không còn trong danh sách miễn phí, bạn nên chọn cái khác."
    elif cfg.gemini_models:
        current = f"{cfg.gemini_models[0]} (theo GEMINI_MODELS)"
    else:
        current = "tự động"
    rows = [[(("✅ " if name == chosen else "") + name, f"model:{name}")] for name in names]
    rows.append([(("" if chosen else "✅ ") + "🔄 Tự động", f"model:{AUTO}"), ("🔍 Kiểm tra lại", f"model:{RESCAN}")])
    tg.text(
        f"🤖 Model soạn bài: {current}\n\n"
        "Các model miễn phí, mới nhất ở trên. Hay hết lượt thì chọn bản có chữ flash-lite: "
        "nhẹ hơn nhưng thường được nhiều lượt hơn hẳn.",
        rows=rows,
    )
    return f"ok: menu {len(names)} model"


def choose(cfg: Settings, store: Store, tg: Telegram, callback_id: str, message_id, name: str) -> str:
    if name == AUTO:
        store.cmd("DEL", KEY)
        tg.answer_callback(callback_id, "Đã chuyển về tự động")
        source = "theo GEMINI_MODELS" if cfg.gemini_models else "bản Flash mới nhất"
        tg.edit_text(message_id, f"✅ Từ giờ bot tự chọn model ({source}).")
        return "ok: model tự động"
    if name == RESCAN:
        tg.answer_callback(callback_id, "Đang kiểm tra lại…")
        tg.edit_text(message_id, "🔍 Danh sách mới ở tin nhắn dưới.")
        store.cmd("DEL", CACHE)
        return send_menu(cfg, store, tg)
    if not name.startswith("gemini-"):
        tg.answer_callback(callback_id)
        return "ignored: tên model lạ"

    tg.answer_callback(callback_id, "Đang thử…")
    tg.edit_text(message_id, f"⏳ Đang thử {name}…")
    result = gemini.probe(cfg.gemini_key, name)
    if result != gemini.OK:
        if result in (gemini.PAID, gemini.CLOSED):
            store.cmd("DEL", CACHE)
        tg.edit_text(message_id, f"⚠️ {name}: {PROBLEMS[result]}.\nBot giữ model cũ. Gõ /model để chọn cái khác.")
        return f"failed: {name}: {result}"
    store.cmd("SET", KEY, name)
    tg.edit_text(message_id, f"✅ Từ bài sau, {name} sẽ soạn bài.")
    return f"ok: chọn {name}"
