"""Bài học: mỗi bài một CỤM nói được ngay, không dạy từ rời.

Gemini soạn cụm, bot/sound.py tính cách nghe thực tế, TTS đọc chậm rồi đọc tốc độ thật.
Từ học trước bản 0.7 (chỉ có từ rời) được nâng dần thành cụm, xen kẽ với từ mới.
"""
import html
import json
import unicodedata

from . import util
from .config import Settings
from .gemini import GeminiClient
from .sound import RULES, TEACH_ORDER, is_hangul, romanize, shifts, spoken
from .store import Store
from .telegram import Telegram
from .tts import NATURAL, SLOW, tts_many

TOPICS = [
    "chào hỏi và giới thiệu bản thân", "số đếm và thời gian", "gia đình",
    "đồ ăn thức uống", "mua sắm và tiền bạc", "đi lại và địa điểm",
    "trường học và công việc", "thời tiết và mùa", "cảm xúc và tính cách",
    "động từ thông dụng", "tính từ thông dụng", "sức khỏe và cơ thể",
]
WORDS_PER_TOPIC = 7   # cứ 7 từ thì đổi chủ đề
PHRASE_MAX = 25       # số ký tự tối đa của cụm: dài hơn thì khó nói liền một hơi
SHIFTS_SHOWN = 3      # số chỗ đổi âm tối đa hiện trong bài

_STR = {"type": "STRING"}
_PAIR = {"type": "OBJECT", "properties": {"ko": _STR, "vi": _STR}, "required": ["ko", "vi"]}
_STRINGS = {"type": "ARRAY", "items": _STR}
TEXT_FIELDS = ("ko", "vi", "form", "phrase", "phrase_vi", "new_ko", "new_vi", "tip")
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        **{k: _STR for k in TEXT_FIELDS},
        "swaps": {"type": "ARRAY", "items": _PAIR},
        "wrong_phrase_vi": _STRINGS,
        "wrong_new_vi": _STRINGS,
    },
    "required": [*TEXT_FIELDS, "swaps", "wrong_phrase_vi", "wrong_new_vi"],
}


def build_prompt(level: str, topic: str, recent: list[str], rule: str, old: dict | None = None) -> str:
    if old:
        task = (
            f"Người học đã biết từ '{old['ko']}' (nghĩa: {old['vi']}) nhưng mới chỉ nghe từ đó đọc rời. "
            f"Hãy soạn một cụm chứa từ này. Trường ko ghi đúng '{old['ko']}'. "
        )
    else:
        task = (
            f"Hãy chọn 1 từ khóa mới thuộc chủ đề: {topic}, rồi soạn một cụm chứa từ đó. "
            f"KHÔNG dùng các từ khóa đã dạy: {', '.join(recent) or '(chưa có)'}. "
        )
    name, meaning = RULES[rule]
    return (
        f"Bạn là giáo viên tiếng Hàn cho người Việt, trình độ {level}. "
        "Người học cần nói được và nghe ra cả cụm, không học từ rời. "
        f"{task}"
        "Mọi câu phải là tiếng Hàn người bản địa thật sự nói hằng ngày, đuôi -요 lịch sự, chỉ viết bằng Hangul "
        "(số cũng viết bằng chữ), không có chữ Latin. Trả về:\n"
        "- ko: từ khóa (động từ, tính từ để dạng từ điển -다); vi: nghĩa tiếng Việt ngắn\n"
        f"- phrase: cụm 2 đến 4 từ, tối đa {PHRASE_MAX} ký tự, dùng được ngay trong đời thường; phrase_vi: dịch tự nhiên\n"
        "- form: từ khóa đúng như nó xuất hiện trong phrase (đã chia), phải chép y nguyên từ phrase\n"
        "- swaps: đúng 2 cụm giữ nguyên khung của phrase, chỉ thay một từ, kèm nghĩa\n"
        "- new_ko: một câu MỚI, khác phrase và swaps, có dùng từ khóa, còn lại toàn từ rất cơ bản; new_vi: dịch\n"
        "- wrong_phrase_vi: đúng 3 nghĩa SAI cho phrase; wrong_new_vi: đúng 3 nghĩa SAI cho new_ko. "
        "Nghĩa sai phải cùng kiểu câu, cùng độ dài với nghĩa đúng, chỉ khác ở từ khóa hoặc hành động\n"
        "- tip: 1 câu tiếng Việt, cụm này dùng khi nào hoặc nói với ai. Không nói về phát âm\n"
        f"Nếu tự nhiên thì chọn phrase có hiện tượng '{name}' ({meaning}); đừng gượng ép."
    )


def _clean(value) -> str:
    """Gộp khoảng trắng và chuẩn hóa Unicode, để so trùng đúng và lời giải không có xuống dòng."""
    return unicodedata.normalize("NFC", " ".join(str(value or "").split()))


def _korean(text: str) -> bool:
    """Có Hangul và không lẫn chữ khác hay chữ số, để cách đọc tính ra là đúng."""
    return any(map(is_hangul, text)) and not any(ch.isalnum() and not is_hangul(ch) for ch in text)


def _distractors(options, *right: str) -> list[str]:
    seen, wrong = {r.casefold() for r in right}, []
    for option in map(_clean, options if isinstance(options, list) else []):
        if option and option.casefold() not in seen:
            seen.add(option.casefold())
            wrong.append(option)
    return wrong[:3]


def is_valid(w: dict) -> bool:
    """Chuẩn hóa w tại chỗ rồi kiểm tra đủ trường, đúng tiếng Hàn, và đáp án nhiễu không trùng đáp án đúng."""
    if not isinstance(w, dict):
        return False
    for k in TEXT_FIELDS:
        w[k] = _clean(w.get(k))
    swaps = w.get("swaps") if isinstance(w.get("swaps"), list) else []
    w["swaps"] = [{"ko": _clean(s.get("ko")), "vi": _clean(s.get("vi"))} for s in swaps if isinstance(s, dict)][:2]
    w["wrong_phrase_vi"] = _distractors(w.get("wrong_phrase_vi"), w["phrase_vi"])
    w["wrong_new_vi"] = _distractors(w.get("wrong_new_vi"), w["new_vi"])

    variants = [{"ko": w["phrase"], "vi": w["phrase_vi"]}, *w["swaps"]]
    return (
        all(w[k] for k in TEXT_FIELDS)
        and len(w["wrong_phrase_vi"]) >= 2 and len(w["wrong_new_vi"]) >= 2
        and len(variants) == 3
        and all(_korean(text) for text in (w["ko"], w["new_ko"], *(v["ko"] for v in variants)))
        and all(v["vi"] for v in variants)
        and len({v["ko"] for v in variants} | {w["new_ko"]}) == 4        # 4 câu khác nhau
        and len({v["vi"].casefold() for v in variants}) == 3             # quiz nghe phân biệt cần nghĩa khác nhau
        and len(w["phrase"]) <= PHRASE_MAX
        and w["form"] in w["phrase"]
    )


def old_word(store: Store) -> dict | None:
    """Từ học trước bản 0.7 chưa có cụm, từ yếu nhất trước. Hết từ cũ thì None."""
    words = [w for w in map(json.loads, store.cmd("HVALS", "words") or []) if not w.get("phrase")]
    words = [w for w in words if _korean(w["ko"])]
    if not words:
        return None
    boxes = store.cmd("HMGET", "ko_box", *(w["ko"] for w in words))
    return min(zip(words, boxes), key=lambda pair: int(pair[1] or 0))[0]


def _sound_lines(phrase: str, focus: str) -> list[str]:
    """Phần 'nghe thực tế': phiên âm cả cụm, chỗ nào đổi âm, và một luật để nhớ."""
    e = html.escape
    lines = [f"👂 Nghe liền: <b>{e(romanize(spoken(phrase)))}</b>"]
    found = list(dict.fromkeys(shifts(phrase)))
    if not found:
        return [*lines, "Cụm này đọc đúng như viết, không đổi âm."]
    lines += [f"• {e(s.written)}: {e(s.alone)} → <b>{e(s.heard)}</b>" for s in found[:SHIFTS_SHOWN]]
    shown = [s.rule for s in found[:SHIFTS_SHOWN]]
    name, meaning = RULES[focus if focus in shown else shown[0]]
    return [*lines, f"📐 <b>{e(name)}</b>: {e(meaning)}"]


def _message(w: dict, title: str, focus: str) -> str:
    e = html.escape
    key = f"🔑 {e(w['ko'])} = {e(w['vi'])}"
    if w["form"] != w["ko"]:
        key += f", vào cụm thành <b>{e(w['form'])}</b>"
    return "\n".join([
        title, "",
        f"<b>{e(w['phrase'])}</b>", f"👉 {e(w['phrase_vi'])}", key, "",
        *_sound_lines(w["phrase"], focus), "",
        "🔁 Thay một từ là có câu khác:",
        *(f"• {e(s['ko'])} [{e(romanize(spoken(s['ko'])))}] = {e(s['vi'])}" for s in w["swaps"]), "",
        f"💡 {e(w['tip'])}", "",
        "🎧 Nghe voice rồi nói theo cả cụm liền một hơi, đừng tách từng từ nhé!",
    ])


def start_lesson(cfg: Settings, store: Store, tg: Telegram, gemini: GeminiClient | None = None) -> str:
    gemini = gemini or GeminiClient(cfg.gemini_key, cfg.gemini_models)

    learned = store.cmd("SCARD", "ko_seen") or 0
    topic = TOPICS[(learned // WORDS_PER_TOPIC) % len(TOPICS)]
    recent = store.cmd("LRANGE", "ko_recent", 0, 199) or []
    lesson_count = int(store.cmd("GET", "lesson_count") or 0)
    focus = TEACH_ORDER[lesson_count % len(TEACH_ORDER)]
    # bài chẵn nâng một từ cũ thành cụm, bài lẻ dạy từ mới; hết từ cũ thì toàn từ mới
    old = old_word(store) if lesson_count % 2 == 0 else None

    def acceptable(w: dict) -> bool:
        if old and isinstance(w, dict):
            w.update(ko=old["ko"], vi=old["vi"])  # giữ đúng từ đã học, dù Gemini viết khác đi
        return is_valid(w) and (bool(old) or not store.cmd("SISMEMBER", "ko_seen", w["ko"]))

    word, model = gemini.generate_json(
        build_prompt(cfg.level, topic, recent, focus, old), SCHEMA, validate=acceptable)

    if cfg.gemini_models and model != cfg.gemini_models[0]:
        first = cfg.gemini_models[0]
        if first in gemini.out_of_quota:
            tg.text(f"ℹ️ Model '{first}' đang hết lượt gọi nên bài này do '{model}' soạn. Bạn không cần làm gì.")
        else:
            tg.text(
                f"⚠️ Model Gemini '{first}' đang lỗi hoặc đã bị gỡ, "
                f"hôm nay bot dùng '{model}'. Hãy kiểm tra và cập nhật GEMINI_MODELS trên Vercel."
            )

    voice = cfg.tts_voice
    slow, natural, *swaps = tts_many([
        (word["phrase"], voice, SLOW), (word["phrase"], voice, NATURAL),
        *((s["ko"], voice, NATURAL) for s in word["swaps"]),
    ])

    title = "♻️ <b>Từ cũ, giờ học cả cụm</b>" if old else f"📚 <b>Cụm mới #{learned + 1}</b> · {html.escape(topic)}"
    tg.text(_message(word, title, focus), html=True)
    main = [clip for clip in (slow, natural, natural) if clip]  # mp3 nối thẳng được nên không cần ffmpeg
    if main:
        tg.voice(b"".join(main), "🔊 Chậm một lần, tốc độ thật hai lần. Nói theo nhé!")
    if any(swaps):
        tg.voice(b"".join(clip for clip in swaps if clip), "🔊 Hai cụm thay từ, tốc độ thật")

    # chỉ ghi trạng thái sau khi gửi thành công
    ko = word["ko"]
    saved = {k: word[k] for k in (*TEXT_FIELDS, "swaps", "wrong_phrase_vi", "wrong_new_vi")}
    saved["rom"] = romanize(spoken(ko))
    saved["wrong_vi"] = word["wrong_phrase_vi"]  # bản trước 0.7 cần trường này, phòng khi phải rollback
    commands = [
        ("HSET", "words", ko, json.dumps(saved, ensure_ascii=False)),
        ("ZADD", "ko_learned", util.today_vn().toordinal(), ko),  # để ôn cuối tuần
        ("LREM", "ko_untested", 0, ko),
        ("RPUSH", "ko_untested", ko),  # chờ tới lần kiểm tra nhanh kế tiếp
        ("INCR", "lesson_count"),
    ]
    if not old:
        commands += [("SADD", "ko_seen", ko), ("LPUSH", "ko_recent", ko), ("LTRIM", "ko_recent", 0, 299)]
    store.tx(*commands)
    what = f"nâng từ cũ {ko}" if old else f"học cụm #{learned + 1} {ko}"
    return f"ok: {what} (model: {model}, audio: {'có' if main else 'không'})"
