"""Học từ mới: Gemini sinh bài, TTS đọc, gửi Telegram, lưu vào hàng đợi chờ kiểm tra."""
import html
import json
import unicodedata

from . import util
from .config import Settings
from .gemini import GeminiClient
from .store import Store
from .telegram import Telegram
from .tts import tts_many

TOPICS = [
    "chào hỏi và giới thiệu bản thân", "số đếm và thời gian", "gia đình",
    "đồ ăn thức uống", "mua sắm và tiền bạc", "đi lại và địa điểm",
    "trường học và công việc", "thời tiết và mùa", "cảm xúc và tính cách",
    "động từ thông dụng", "tính từ thông dụng", "sức khỏe và cơ thể",
]
WORDS_PER_TOPIC = 7  # cứ 7 từ thì đổi chủ đề

TEXT_FIELDS = ("ko", "rom", "vi", "ex_ko", "ex_vi", "tip")

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "ko": {"type": "STRING"},
        "rom": {"type": "STRING"},
        "vi": {"type": "STRING"},
        "ex_ko": {"type": "STRING"},
        "ex_vi": {"type": "STRING"},
        "tip": {"type": "STRING"},
        "wrong_vi": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [*TEXT_FIELDS, "wrong_vi"],
}


def build_prompt(level: str, topic: str, lesson_no: int, recent: list[str]) -> str:
    return (
        f"Bạn là giáo viên tiếng Hàn cho người Việt, trình độ {level}. "
        f"Hãy chọn 1 từ vựng cho bài học số {lesson_no}, chủ đề hiện tại: {topic}. "
        "Trả về: ko (Hangul), rom (Revised Romanization), vi (nghĩa tiếng Việt ngắn), "
        "ex_ko (1 câu ví dụ ngắn, tự nhiên), ex_vi (dịch câu ví dụ), "
        "tip (1 câu mẹo nhớ cách phát âm hoặc nghe của từ, bằng tiếng Việt), "
        "wrong_vi (đúng 3 nghĩa tiếng Việt SAI nhưng nghe hợp lý, cùng loại từ để làm đáp án nhiễu cho quiz). "
        f"KHÔNG dùng các từ đã dạy: {', '.join(recent) or '(chưa có)'}"
    )


def _clean(value) -> str:
    """Gộp khoảng trắng và chuẩn hóa Unicode, để 'ko' so trùng đúng và lời giải không có xuống dòng."""
    return unicodedata.normalize("NFC", " ".join(str(value or "").split()))


def is_valid(w: dict) -> bool:
    """Chuẩn hóa w tại chỗ rồi kiểm tra: đủ trường, và có ít nhất 2 đáp án nhiễu khác nhau, khác đáp án đúng."""
    if not isinstance(w, dict):
        return False
    for k in TEXT_FIELDS:
        w[k] = _clean(w.get(k))
    seen, wrong = {w["vi"].casefold()}, []
    for option in map(_clean, w.get("wrong_vi") or []):
        if option and option.casefold() not in seen:
            seen.add(option.casefold())
            wrong.append(option)
    w["wrong_vi"] = wrong[:3]
    return all(w[k] for k in TEXT_FIELDS) and len(wrong) >= 2


def start_lesson(cfg: Settings, store: Store, tg: Telegram, gemini: GeminiClient | None = None) -> str:
    gemini = gemini or GeminiClient(cfg.gemini_key, cfg.gemini_models)

    learned = store.cmd("SCARD", "ko_seen") or 0
    lesson_no = learned + 1
    topic = TOPICS[(learned // WORDS_PER_TOPIC) % len(TOPICS)]
    recent = store.cmd("LRANGE", "ko_recent", 0, 199) or []

    word, model = gemini.generate_json(
        build_prompt(cfg.level, topic, lesson_no, recent),
        SCHEMA,
        validate=lambda w: is_valid(w) and not store.cmd("SISMEMBER", "ko_seen", w["ko"]),
    )

    if cfg.gemini_models and model != cfg.gemini_models[0]:
        tg.text(
            f"⚠️ Model Gemini '{cfg.gemini_models[0]}' đang lỗi hoặc đã bị gỡ, "
            f"hôm nay bot dùng '{model}'. Hãy kiểm tra và cập nhật GEMINI_MODELS trên Vercel."
        )

    audio_word, audio_ex = tts_many([(word["ko"], cfg.tts_voice), (word["ex_ko"], cfg.tts_voice)])

    e = html.escape
    tg.text(
        f"📚 <b>Từ mới #{lesson_no}</b> · {e(topic)}\n\n"
        f"<b>{e(word['ko'])}</b>  [{e(word['rom'])}]\n"
        f"👉 {e(word['vi'])}\n\n"
        f"💬 {e(word['ex_ko'])}\n<i>{e(word['ex_vi'])}</i>\n\n"
        f"💡 {e(word['tip'])}\n\n"
        "🎧 Bấm nghe voice bên dưới và nói theo 3 lần nhé! Vài hôm nữa mình sẽ kiểm tra nhanh 😉",
        html=True,
    )
    if audio_word:
        tg.voice(audio_word, f"🔊 {word['rom']} — nghe và nói theo")
    if audio_ex:
        tg.voice(audio_ex, "🔊 Câu ví dụ — nghe và nói theo")

    # chỉ ghi trạng thái sau khi gửi thành công
    ko = word["ko"]
    saved = {k: word[k] for k in ("ko", "rom", "vi", "wrong_vi")}
    store.tx(
        ("HSET", "words", ko, json.dumps(saved, ensure_ascii=False)),
        ("SADD", "ko_seen", ko),
        ("ZADD", "ko_learned", util.today_vn().toordinal(), ko),  # để ôn cuối tuần
        ("LPUSH", "ko_recent", ko),
        ("LTRIM", "ko_recent", 0, 299),
        ("RPUSH", "ko_untested", ko),  # chờ tới lần kiểm tra nhanh kế tiếp
    )
    return f"ok: học từ #{lesson_no} {ko} (model: {model}, audio: {'có' if audio_word else 'không'})"
