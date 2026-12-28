# Bảo mật

## Báo lỗi bảo mật
Vui lòng **không** mở issue công khai. Dùng tab **Security → Report a vulnerability** của repo này.

## Bot tự bảo vệ thế nào
- Cron (GET) cần `CRON_SECRET`; webhook (POST) cần header secret do Telegram gửi kèm (`WEBHOOK_SECRET`). So sánh bằng `hmac.compare_digest`.
- Chỉ xử lý nút bấm, lệnh và câu trả lời quiz từ đúng `TELEGRAM_CHAT_ID`. Nếu đó là một nhóm, mọi thành viên đều dùng được.
- Lỗi trả về và log đã che token, key, host Redis và chat id.
- Thiếu cấu hình thì người lạ chỉ thấy lỗi chung chung; tên biến còn thiếu chỉ có trong log.

## Nếu bạn tự triển khai
- Tạo secret ngẫu nhiên dài: `python -c "import secrets; print(secrets.token_hex(32))"`. Mỗi biến một giá trị khác nhau.
- Chỉ đặt secret trong Environment Variables của Vercel (môi trường **Production**) hoặc `.env` trên máy.
- Gửi `CRON_SECRET` bằng header `Authorization: Bearer ...`. Dạng `?key=` vẫn chạy nhưng URL dễ bị lưu lại trong log và lịch sử.
- Lỡ lộ thì **thu hồi ngay**, xóa commit là không đủ:
  - Token bot: BotFather → `/revoke`, rồi chạy lại `scripts/set_webhook.py`
  - Gemini: xóa key trong Google AI Studio, tạo key mới
  - Upstash: reset token/mật khẩu của database
  - `CRON_SECRET`, `WEBHOOK_SECRET`: đổi trên Vercel, Redeploy, rồi cập nhật cron-job.org và webhook
