"""Upstash Redis qua REST, kèm khóa chống chạy trùng."""
import requests

LOCK_TTL = 330       # giây; dài hơn thời gian chạy tối đa mặc định (300s) của Vercel Function
DONE_TTL = 172800    # 2 ngày


class Store:
    """Mỗi lệnh là 1 POST với body là mảng lệnh."""

    def __init__(self, url: str, token: str):
        self._url = url.rstrip("/")
        self._http = requests.Session()  # giữ kết nối, khỏi bắt tay TLS lại cho từng lệnh
        self._http.headers["Authorization"] = f"Bearer {token}"

    def _post(self, url: str, body: list):
        r = self._http.post(url, json=body, timeout=10)
        r.raise_for_status()
        return r.json()

    def cmd(self, *args):
        return self._post(self._url, list(args))["result"]

    def tx(self, *commands):
        """Chạy nhiều lệnh trong 1 request, dạng transaction (MULTI/EXEC)."""
        reply = self._post(f"{self._url}/multi-exec", [list(c) for c in commands])
        items = [reply] if isinstance(reply, dict) else reply
        errors = [i["error"] for i in items if "error" in i]
        if errors:
            raise RuntimeError(f"Redis transaction lỗi: {errors[0]}")
        return [i["result"] for i in items]


def acquire(store, key: str) -> bool:
    """Giữ khóa ngắn hạn. Nếu hàm bị ngắt giữa chừng, khóa tự hết hạn nên vẫn thử lại được."""
    return bool(store.cmd("SET", key, "running", "NX", "EX", LOCK_TTL))


def finish(store, key: str) -> None:
    """Đánh dấu đã xong trong ngày."""
    store.cmd("SET", key, "done", "EX", DONE_TTL)


def release(store, key: str) -> None:
    """Nhả khóa sau khi lỗi. Redis cũng lỗi thì bỏ qua: khóa sẽ tự hết hạn."""
    try:
        store.cmd("DEL", key)
    except requests.RequestException:
        pass
