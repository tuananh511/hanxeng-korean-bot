import asyncio
from concurrent.futures import ThreadPoolExecutor

import requests

EDGE_TIMEOUT = 20  # giây; quá thì chuyển sang Google
SLOW = "-35%"     # nghe rõ chỗ nối âm
EASY = "-15%"     # chậm hơn bình thường một chút
NATURAL = "+0%"   # tốc độ nói thật


def _edge(text: str, voice: str, rate: str) -> bytes:
    import edge_tts

    async def _run():
        parts = []
        async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
            if chunk["type"] == "audio":
                parts.append(chunk["data"])
        return b"".join(parts)

    return asyncio.run(asyncio.wait_for(_run(), EDGE_TIMEOUT))


def _google(text: str, lang: str) -> bytes:
    r = requests.get(
        "https://translate.google.com/translate_tts",
        params={"ie": "UTF-8", "q": text, "tl": lang, "client": "tw-ob"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=10,
    )
    r.raise_for_status()
    return r.content


def tts(text: str, voice: str, rate: str = EASY) -> bytes | None:
    """Thử edge-tts trước, lỗi thì dùng Google (không chỉnh được tốc độ). Cả hai lỗi trả None."""
    for fn in (lambda: _edge(text, voice, rate), lambda: _google(text, voice.split("-")[0])):
        try:
            data = fn()
            if data:
                return data
        except Exception:
            continue
    return None


def tts_many(items: list[tuple]) -> list[bytes | None]:
    """Đọc nhiều (đoạn, giọng[, tốc độ]) song song để tiết kiệm thời gian (giữ nguyên thứ tự)."""
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
        return list(pool.map(lambda item: tts(*item), items))
