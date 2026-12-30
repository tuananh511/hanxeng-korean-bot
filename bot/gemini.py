import json
import re
from typing import Callable, Iterator

import requests

BASE = "https://generativelanguage.googleapis.com/v1beta"
# Google đổi cách đặt tên liên tục (gemini-3.8-flash, gemini-4-hydrogen, gemini-helium), nên không lọc theo
# danh sách tên được phép mà loại những thứ chắc chắn không hợp.
_VERSION = re.compile(r"gemini-(\d+(?:\.\d+)?)-")
_NOT_TEXT = re.compile(
    r"-(image|tts|live|audio|embedding|robotics|computer|transcribe|omni|decision|translate|research)\b")
_UNSTABLE = re.compile(r"-(preview|exp|experimental|latest)\b|-\d{3}$")       # bản thử, tên trỏ động, bản đánh số
_PAID = re.compile(r"-(pro|neon|carbon|argon)\b")  # bảng giá Google 12/2026: không có lượt miễn phí


def available_models(api_key: str) -> list[str]:
    """Hỏi ListModels: các model soạn chữ, ổn định, không thuộc dòng trả phí. Bản mới nhất trước.

    ListModels không cho biết model nào miễn phí với key này; muốn chắc thì dùng probe.
    """
    r = requests.get(
        f"{BASE}/models",
        params={"pageSize": 1000},
        headers={"x-goog-api-key": api_key},
        timeout=10,
    )
    r.raise_for_status()
    names = [
        name for m in r.json().get("models", [])
        if (name := m["name"].removeprefix("models/")).startswith("gemini-")
        and "generateContent" in m.get("supportedGenerationMethods", [])
        and not (_NOT_TEXT.search(name) or _UNSTABLE.search(name) or _PAID.search(name))
    ]

    def newest_first(name: str):
        match = _VERSION.match(name)
        # tên không có số (gemini-helium) là kiểu đặt tên mới nhất
        version = tuple(int(p) for p in match.group(1).split(".")) if match else (float("inf"),)
        return tuple(-p for p in version), name

    return sorted(set(names), key=newest_first)


def automatic_models(api_key: str) -> list[str]:
    """Model tự chọn khi không ai chọn: Flash mới nhất, rồi Flash-Lite mới nhất vì được nhiều lượt miễn phí hơn."""
    names = available_models(api_key)
    picks = (next((n for n in names if n.endswith(tail)), None) for tail in ("-flash", "-flash-lite"))
    return [name for name in picks if name]


OK, BUSY, PAID, CLOSED, UNKNOWN = "ok", "busy", "paid", "closed", "unknown"


def probe(api_key: str, model: str) -> str:
    """Gọi thử một câu rất ngắn (tốn 1 lượt).

    OK dùng được; BUSY hết lượt tạm thời; PAID gói miễn phí không có lượt nào; CLOSED Google không cho key này dùng;
    UNKNOWN không rõ vì lỗi mạng hay máy chủ.
    """
    try:
        r = requests.post(
            f"{BASE}/models/{model}:generateContent",
            headers={"x-goog-api-key": api_key},
            json={"contents": [{"parts": [{"text": "Trả lời đúng một chữ: ok"}]}]},
            timeout=20,
        )
    except requests.RequestException:
        return UNKNOWN
    if r.status_code < 400:
        return OK
    if r.status_code == 429:  # hạn mức bằng 0 nghĩa là model này không có gói miễn phí
        return PAID if re.search(r"limit: 0\b", r.text) else BUSY
    return CLOSED if r.status_code in (400, 403, 404) else UNKNOWN


class OutOfQuota(RuntimeError):
    """Mọi model đều trả 429: hết lượt gọi, thử lại ngay cũng vô ích."""

    HINT = ("⏳ Gemini đang hết lượt gọi. Đợi vài phút rồi thử lại; nếu vẫn vậy là đã hết lượt trong ngày, "
            "sẽ có lại sau khoảng 15:00 (mùa hè 14:00) giờ Việt Nam. "
            "Muốn học ngay thì gõ /model để đổi sang model khác.")


class GeminiClient:
    def __init__(self, api_key: str, models: tuple[str, ...]):
        self._key = api_key
        self._models = models
        self.out_of_quota: set[str] = set()  # model trả 429 trong lần chạy này

    def _candidates(self) -> Iterator[str]:
        seen = set()
        for m in self._models:
            seen.add(m)
            yield m
        # chỉ chạy tới đây khi mọi model cấu hình đều thất bại (generator lazy)
        try:
            automatic = automatic_models(self._key)
        except requests.RequestException:
            automatic = []
        yield from (m for m in automatic if m not in seen)

    def _call(self, model: str, prompt: str, schema: dict) -> dict:
        r = requests.post(
            f"{BASE}/models/{model}:generateContent",
            headers={"x-goog-api-key": self._key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": schema,
                },
            },
            timeout=60,  # model mới suy nghĩ lâu; chỉ gọi trong webhook nên không vướng hạn 30 giây của cron
        )
        r.raise_for_status()
        return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])

    def generate_json(
        self, prompt: str, schema: dict, validate: Callable[[dict], bool]
    ) -> tuple[dict, str]:
        """Trả về (kết quả, tên model đã dùng)."""
        errors = []
        for model in self._candidates():
            for _ in range(2):  # 2 lần/model: đề phòng JSON hỏng hoặc từ trùng
                try:
                    result = self._call(model, prompt, schema)
                except requests.HTTPError as e:
                    errors.append(f"{model}: HTTP {e.response.status_code}")
                    if e.response.status_code == 429:
                        self.out_of_quota.add(model)
                    break  # lỗi HTTP thì sang model khác, không thử lại model này
                except requests.Timeout:
                    errors.append(f"{model}: quá 60 giây")
                    break  # thử lại cũng dễ chậm như vậy: sang model khác cho kịp giới hạn của Vercel
                except (requests.RequestException, ValueError, KeyError, IndexError) as e:
                    errors.append(f"{model}: {type(e).__name__}")
                    continue
                if validate(result):
                    return result, model
                errors.append(f"{model}: bài không hợp lệ hoặc trùng")
        only_quota = errors and all(error.endswith("HTTP 429") for error in errors)
        raise (OutOfQuota if only_quota else RuntimeError)("Gemini thất bại: " + "; ".join(errors))
