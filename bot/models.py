"""Lệnh /model: người dùng xem model miễn phí trên trang của Google, gõ tên vào chat, bot dò ra tên kỹ thuật.

HƯỚNG ĐI NÀY CHỌN NGÀY 2026-12-30 (bản 0.8.0). Lúc đó Google không có API nào cho biết model nào miễn phí:
ListModels chỉ trả tên và khả năng, không có giá hay hạn mức. Đã thử và bỏ:
  - lọc theo tên (0.7.1): Google đổi kiểu đặt tên (gemini-3.8-flash → gemini-helium) nên bỏ sót;
  - gọi thử từng model (0.7.2): tốn lượt, và bị chặn mỗi khi gói miễn phí quá tải.
Nếu sau này Google công bố giá hoặc hạn mức qua API, nên quay lại kiểu hiện danh sách nút bấm: chỉ cần thay `ask`.

Lựa chọn nằm ở Redis và được ưu tiên hơn GEMINI_MODELS. Model đã chọn mà lỗi thì vẫn chuyển sang các model sau.
"""
import difflib
import re

import requests

from .config import Settings
from .gemini import list_models
from .store import Store
from .telegram import Telegram

PRICING_URL = "https://ai.google.dev/gemini-api/docs/pricing"
QUOTA_URL = "https://aistudio.google.com/rate-limit"

KEY = "gemini_model"
WAITING = "model_wait"
WAIT_TTL = 600       # giây chờ người dùng gõ tên sau /model
AUTO = "auto"        # nút "Tự động": bỏ lựa chọn, quay về GEMINI_MODELS hoặc tự tìm
MAX_SUGGESTED = 6
NAME_MAX = 60        # dài hơn thì không phải tên model


def preferred(cfg: Settings, store: Store) -> tuple[str, ...]:
    """Thứ tự model để thử: bạn chọn bằng /model, rồi GEMINI_MODELS. Sau đó GeminiClient tự tìm thêm."""
    chosen = store.cmd("GET", KEY)
    return tuple(dict.fromkeys([*([chosen] if chosen else []), *cfg.gemini_models]))


def is_waiting(store: Store) -> bool:
    return bool(store.cmd("GET", WAITING))


def ask(cfg: Settings, store: Store, tg: Telegram) -> str:
    chosen = store.cmd("GET", KEY)
    if chosen:
        current = f"{chosen} (bạn chọn)"
    elif cfg.gemini_models:
        current = f"{cfg.gemini_models[0]} (theo GEMINI_MODELS)"
    else:
        current = "tự động"
    store.cmd("SET", WAITING, "1", "EX", WAIT_TTL)
    tg.text(
        f"🤖 Model soạn bài: {current}\n\n"
        "Muốn đổi:\n"
        f"1. Mở trang giá của Google, tìm model có cột Free Tier ghi \"Free of charge\":\n{PRICING_URL}\n"
        "2. Gửi tên model vào đây, ví dụ: Gemini 3.5 Flash-Lite. Không cần đúng từng dấu, mình tự dò.\n\n"
        f"Xem bạn còn bao nhiêu lượt: {QUOTA_URL}",
        rows=[[("🔄 Để bot tự chọn", f"model:{AUTO}")]],
    )
    return "ok: hỏi tên model"


def _compact(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _tokens(name: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?|[a-z]+", name.lower()))


def find(query: str, available: dict[str, str]) -> tuple[str | None, list[str]]:
    """Dò tên người dùng gõ → (tên kỹ thuật chắc chắn đúng hoặc None, các tên gần giống để hỏi lại).

    `available`: tên kỹ thuật → tên hiển thị. Chỉ tự quyết khi khớp trọn hoặc chỉ một model có đủ các chữ đã gõ.
    """
    query = re.sub(r"(?<=\d),(?=\d)", ".", query.strip().removeprefix("models/"))  # 3,5 → 3.5
    wanted = _compact(query)
    if not wanted:
        return None, []
    for name, title in available.items():
        if wanted in (_compact(name), _compact(title)) or "gemini" + wanted == _compact(name):
            return name, []

    words = _tokens(query)
    matches = sorted(name for name in available if words <= _tokens(name))
    if len(matches) == 1:
        return matches[0], []
    if not matches:
        by_key = {_compact(name): name for name in available}
        guess = wanted if wanted.startswith("gem") else "gemini" + wanted
        matches = [by_key[k] for k in difflib.get_close_matches(guess, by_key, n=MAX_SUGGESTED, cutoff=0.8)]
    return None, sorted(matches, key=len)[:MAX_SUGGESTED]


def choose_by_text(cfg: Settings, store: Store, tg: Telegram, query: str) -> str:
    try:
        available = list_models(cfg.gemini_key)
    except requests.RequestException:
        tg.text("⚠️ Chưa hỏi được Google danh sách model. Lát nữa gửi lại tên nhé.")
        return "failed: không có danh sách model"

    name, similar = find(query, available) if len(query) <= NAME_MAX else (None, [])
    if name:
        _save(store, name)
        tg.text(_saved_text(name))
        return f"ok: chọn {name}"
    store.cmd("SET", WAITING, "1", "EX", WAIT_TTL)  # chờ gõ lại
    if similar:
        tg.text("Bạn muốn model nào?", rows=[[(n, f"model:{n}")] for n in similar])
        return f"ok: hỏi lại {len(similar)} model"
    tg.text(
        "Mình không tìm thấy model soạn chữ nào có tên đó. "
        f"Bạn chép đúng tên trên trang này rồi gửi lại nhé:\n{PRICING_URL}"
    )
    return "failed: không tìm thấy model"


def press(cfg: Settings, store: Store, tg: Telegram, callback_id: str, message_id, name: str) -> str:
    """Bấm nút: để bot tự chọn, hoặc chọn một trong các tên gần giống."""
    if name == AUTO:
        store.cmd("DEL", KEY, WAITING)
        tg.answer_callback(callback_id, "Đã chuyển về tự động")
        source = "theo GEMINI_MODELS" if cfg.gemini_models else "bản Flash mới nhất"
        tg.edit_text(message_id, f"✅ Từ giờ bot tự chọn model ({source}).")
        return "ok: model tự động"
    if not re.fullmatch(r"gem[a-z0-9.-]+", name):
        tg.answer_callback(callback_id, "Nút này đã cũ, gõ /model lại nhé")
        return "ignored: tên model lạ"
    _save(store, name)
    tg.answer_callback(callback_id, "Đã chọn")
    tg.edit_text(message_id, _saved_text(name))
    return f"ok: chọn {name}"


def _save(store: Store, name: str) -> None:
    store.tx(("SET", KEY, name), ("DEL", WAITING))


def _saved_text(name: str) -> str:
    return (f"✅ Đã chọn {name}. Gõ /hoc để thử ngay.\n"
            "Nếu model này không miễn phí hoặc đang nghẽn, mình sẽ báo và dùng model khác.")
