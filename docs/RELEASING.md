# Phát hành

Push lên `main` là Vercel deploy ngay. Deploy lỗi thì bản cũ vẫn chạy.

1. Chạy test và mô phỏng theo [AGENTS.md](../AGENTS.md).
2. Sửa `version` trong `pyproject.toml`, rồi chạy `uv lock`.
3. Ghi `CHANGELOG.md`, cập nhật `PROGRESS.md`.
4. Xem lại trước khi commit: `git status` không được có `.env`; `git diff` không được có secret.
5. Push lên `main`, đợi Vercel báo deploy thành công.
6. Làm việc ngoài repo nếu `CHANGELOG.md` yêu cầu: biến môi trường (rồi Redeploy), chạy lại `scripts/set_webhook.py`.
7. Thử trên Telegram: `/tiendo`, `/hoc`, và chế độ vừa sửa bằng `FORCE_MODE`.
8. Đánh dấu phiên bản, thay `X.Y.Z`:

   ```sh
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

## Khi bản mới bị lỗi

- Quay lại nhanh: trên Vercel mở Deployments, chọn bản trước, bấm Instant Rollback.
- Xem lỗi: Vercel → Logs. Log đã che secret nhưng vẫn nên đọc lại trước khi dán ra ngoài.

## Bẫy đã gặp

- Thiếu `[tool.vercel] entrypoint = "api.send:handler"` trong `pyproject.toml` thì build báo `PYTHON_ENTRYPOINT_NOT_FOUND`.
- Sửa biến môi trường trên Vercel chỉ có hiệu lực sau khi Redeploy.
- Phản hồi HTTP phải có `charset=utf-8`, nếu không tiếng Việt hiển thị hỏng.
- Đăng ký webhook làm `getUpdates` ngừng hoạt động, nên `scripts/get_chat_id.py` chỉ chạy được trước đó.
