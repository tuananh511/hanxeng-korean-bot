import json
import re
from typing import Callable, Iterator

import requests

BASE = "https://generativelanguage.googleapis.com/v1beta"
# chỉ lấy tên "sạch" của bản ổn định, loại preview, tts, image...
_NAME = re.compile(r"gemini-(\d+(?:\.\d+)?)-(flash|flash-lite|pro)")


def model_kind(name: str) -> str | None:
    """'flash', 'flash-lite' hoặc 'pro'; None nếu không phải tên model bot dùng được."""
    match = _NAME.fullmatch(name)
    return match.group(2) if match else None


def available_models(api_key: str) -> list[str]:
    """Hỏi ListModels: các model ổn định đang có, bản mới nhất trước.

    Có trong danh sách chưa chắc còn lượt gọi; muốn chắc thì dùng try_model.
    """
    r = requests.get(
        f"{BASE}/models",
        params={"pageSize": 1000},
        headers={"x-goog-api-key": api_key},
        timeout=10,
    )
    r.raise_for_status()
    found = []
    for m in r.json().get("models", []):
        match = _NAME.fullmatch(m["name"].removeprefix("models/"))
        if match and "generateContent" in m.get("supportedGenerationMethods", []):
            found.append((tuple(int(p) for p in match.group(1).split(".")), match.group(0)))
    return [name for _, name in sorted(found, key=lambda item: item[0], reverse=True)]


def discover_latest_flash(api_key: str) -> str | None:
    return next((name for name in available_models(api_key) if model_kind(name) == "flash"), None)


def try_model(api_key: str, model: str) -> str | None:
    """Gọi thử một câu rất ngắn. None là dùng được, không thì trả lý do bằng tiếng Việt."""
    try:
        r = requests.post(
            f"{BASE}/models/{model}:generateContent",
            headers={"x-goog-api-key": api_key},
            json={"contents": [{"parts": [{"text": "Trả lời đúng một chữ: ok"}]}]},
            timeout=30,
        )
    except requests.RequestException:
        return "không kết nối được hoặc trả lời quá chậm"
    if r.status_code < 400:
        return None
    return {
        429: "đang hết lượt, hoặc gói của bạn không có lượt cho model này",
        404: "Google không còn mở model này",
        403: "key không có quyền dùng",
    }.get(r.status_code, f"lỗi HTTP {r.status_code}")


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
            auto = discover_latest_flash(self._key)
        except requests.RequestException:
            auto = None
        if auto and auto not in seen:
            yield auto

    def _call(self, model: str, prompt: str, schema: dict) -> dict:
        r = requests.post(
            f"{BASE}/models/{model}:generateContent",
            headers={"x-goog-api-key": self._key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": schema,
                    "temperature": 1.0,
                },
            },
            timeout=30,  # bài học dài; chỉ gọi trong webhook nên không vướng hạn 30 giây của cron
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
                except (requests.RequestException, ValueError, KeyError, IndexError) as e:
                    errors.append(f"{model}: {type(e).__name__}")
                    continue
                if validate(result):
                    return result, model
                errors.append(f"{model}: bài không hợp lệ hoặc trùng")
        only_quota = errors and all(error.endswith("HTTP 429") for error in errors)
        raise (OutOfQuota if only_quota else RuntimeError)("Gemini thất bại: " + "; ".join(errors))
