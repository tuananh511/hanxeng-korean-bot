import json
import re
from typing import Callable, Iterator

import requests

BASE = "https://generativelanguage.googleapis.com/v1beta"
_FLASH = re.compile(r"gemini-(\d+(?:\.\d+)?)-flash")  # chỉ lấy tên "sạch", loại lite/preview/tts...


def discover_latest_flash(api_key: str) -> str | None:
    """Hỏi ListModels, chọn gemini-<version>-flash cao nhất mà key này gọi được."""
    r = requests.get(
        f"{BASE}/models",
        params={"pageSize": 1000},
        headers={"x-goog-api-key": api_key},
        timeout=10,
    )
    r.raise_for_status()
    best = None
    for m in r.json().get("models", []):
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        name = m["name"].removeprefix("models/")
        match = _FLASH.fullmatch(name)
        if not match:
            continue
        version = tuple(int(p) for p in match.group(1).split("."))
        if best is None or version > best[0]:
            best = (version, name)
    return best[1] if best else None


class OutOfQuota(RuntimeError):
    """Mọi model đều trả 429: hết lượt gọi, thử lại ngay cũng vô ích."""

    HINT = ("⏳ Gemini đang hết lượt gọi. Đợi vài phút rồi thử lại; nếu vẫn vậy là đã hết lượt trong ngày, "
            "sẽ có lại sau khoảng 15:00 (mùa hè 14:00) giờ Việt Nam.")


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
