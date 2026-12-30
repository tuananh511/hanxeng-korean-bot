import json
import re
import time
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

    ListModels không cho biết model nào miễn phí với key này; model nào hóa ra không miễn phí thì bot ghi nhớ khi dùng (xem models.remember_unusable).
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


CALL_TIMEOUT = 40   # giây mỗi lần gọi. Gói miễn phí có lúc treo rất lâu: bỏ sớm để kịp thử model khác
BUSY_WAIT = 2       # giây nghỉ trước khi thử lại model đang quá tải
OVERLOADED = (500, 502, 503, 504)


def _unusable(status: int, body: str) -> bool:
    """Model này key không dùng miễn phí được, chờ cũng vậy: đã bị gỡ, không có quyền, hoặc hạn mức bằng 0."""
    return status in (403, 404) or (status == 429 and re.search(r"limit: 0\b", body) is not None)


def _reason(status: int, body: str) -> str:
    """Lý do lỗi để hiện cho người dùng."""
    if status == 429:
        return "không có lượt miễn phí (429)" if _unusable(status, body) else "hết lượt miễn phí (429)"
    if status in OVERLOADED:
        return f"Google đang quá tải ({status})"
    if status in (403, 404):
        return f"đã bị gỡ hoặc không mở cho key này ({status})"
    return f"lỗi HTTP {status}"


class GeminiError(RuntimeError):
    """Mọi model đều không soạn được. `hint` là lời giải thích cho người dùng."""

    def __init__(self, failures: dict[str, str]):
        super().__init__("Gemini thất bại: " + "; ".join(f"{m}: {why}" for m, why in failures.items()))
        details = "\n".join(f"• {m}: {why}" for m, why in failures.items())
        self.hint = f"⚠️ Chưa soạn được bài. Mình đã thử:\n{details}\n\n"
        if failures and all("hết lượt" in why for why in failures.values()):
            self.hint += ("Đợi vài phút rồi thử lại; nếu vẫn vậy là đã hết lượt trong ngày, "
                          "sẽ có lại sau khoảng 15:00 (mùa hè 14:00) giờ Việt Nam.")
        else:
            self.hint += "Đợi vài phút rồi thử lại, hoặc gõ /model để đổi model."


class GeminiClient:
    def __init__(self, api_key: str, models: tuple[str, ...]):
        self._key = api_key
        self._models = models
        self.failures: dict[str, str] = {}   # model → lý do lỗi trong lần chạy này
        self.unusable: set[str] = set()      # model không dùng miễn phí được, nên ẩn khỏi /model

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
        config = {"responseMimeType": "application/json", "responseSchema": schema}
        # soạn một cụm không cần suy nghĩ lâu. Model cũ không hiểu thinkingLevel thì trả 400: gọi lại không kèm
        for extra in ({"thinkingConfig": {"thinkingLevel": "low"}}, {}):
            r = requests.post(
                f"{BASE}/models/{model}:generateContent",
                headers={"x-goog-api-key": self._key},
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": config | extra},
                timeout=CALL_TIMEOUT,
            )
            if r.status_code != 400:
                break
        r.raise_for_status()
        return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])

    def generate_json(
        self, prompt: str, schema: dict, validate: Callable[[dict], bool]
    ) -> tuple[dict, str]:
        """Trả về (kết quả, tên model đã dùng)."""
        for model in self._candidates():
            for attempt in range(2):  # lần 2: đề phòng quá tải thoáng qua, JSON hỏng hoặc từ trùng
                try:
                    result = self._call(model, prompt, schema)
                except requests.HTTPError as e:
                    status, body = e.response.status_code, str(e.response.text)
                    self.failures[model] = _reason(status, body)
                    if _unusable(status, body):
                        self.unusable.add(model)
                    if status in OVERLOADED and attempt == 0:
                        time.sleep(BUSY_WAIT)
                        continue
                    break
                except requests.Timeout:
                    self.failures[model] = f"quá {CALL_TIMEOUT} giây không trả lời"
                    break  # thử lại cũng dễ treo như vậy: sang model khác cho kịp giới hạn của Vercel
                except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
                    self.failures[model] = f"trả lời hỏng ({type(e).__name__})"
                    continue
                if validate(result):
                    return result, model
                self.failures[model] = "bài soạn không đạt hoặc trùng từ cũ"
        raise GeminiError(self.failures)
