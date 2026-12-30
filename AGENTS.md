# Hướng dẫn cho người (hoặc AI) tiếp quản repo

Đọc theo thứ tự: file này, `PROGRESS.md`, `docs/ARCHITECTURE.md`. Ba file là đủ để bắt đầu; các tài liệu khác mở khi cần.

## Dự án là gì

Bot Telegram dạy tiếng Hàn cho người Việt, mỗi ngày khoảng 1 phút, phục vụ một cuộc trò chuyện. Mục tiêu:

1. Dành cho **du khách**: câu ngắn 1 đến 3 từ, thông dụng nhất, dùng được ngay. Không dạy câu dài hay văn viết.
2. Học **cả cụm**, không học từ rời: người học phải nghe ra và nói được từ khi nó nằm trong câu.
3. Học bằng **nghe**: quiz hỏi bằng audio, không ép đọc mặt chữ Hàn.
4. Mỗi sáng nhẹ nhàng: học, kiểm tra ngắn hoặc nghe ôn; không hứng thì bấm bỏ qua.
5. Từ hay sai quay lại sớm, từ đã thuộc giãn dần.
6. Chạy miễn phí, không cần máy chủ: Vercel, Upstash Redis, cron-job.org, Gemini, edge-tts.
7. Repo công khai, ai clone về cũng làm tiếp được mà không cần hỏi lại.

## Kiểm tra trước khi sửa

```sh
uv run python -m unittest discover -s tests          # phải OK; không cần secret hay mạng
uv run --with redis python tools/simulate.py         # mô phỏng 12 tuần; cần có redis-server trên máy
```

## Nguyên tắc bắt buộc

- **Không ghi secret hay dữ liệu định danh** vào mã, tài liệu, test, commit: token, key, chat id, URL có `?key=`, host Upstash, email, đường dẫn máy cá nhân. Thấy secret trong dữ liệu được gửi thì báo ngay để chủ repo thu hồi.
- **Lỗi và log không được chứa token.** URL Telegram có token bot: dùng `TelegramError`, và đi qua `_redact` ở `api/send.py`.
- **Webhook luôn trả 200** sau khi xác thực, kể cả khi xử lý lỗi, để Telegram không gửi lại. Việc chỉ được chạy một lần thì dùng `acquire`/`finish`/`release` trong `bot/store.py`.
- **Chỉ xử lý đúng chat đã cấu hình**: loại cập nhật mới phải qua `_is_ours` trong `bot/webhook.py`.
- **Chỉ ghi trạng thái sau khi gửi xong**, và ghi nhiều khóa thì dùng `store.tx`.
- **Phần chạy mỗi sáng phải ngắn**: cron-job.org ngắt sau khoảng 30 giây. Việc dài thì gửi lời mời kèm nút, chạy trong webhook.
- `api/` chỉ làm HTTP; logic nằm ở `bot/`.
- Hành vi mới phải có test. Test không gọi mạng; dùng `tests/fakes.py`.
- **Bot phải chạy được miễn phí**: không mặc định dùng model hay dịch vụ trả phí.
- Không đoán tên model Gemini, không ghi cứng danh sách model miễn phí: Google đổi liên tục. Tên thật xem bằng `scripts/check_models.py`.
- **Quyết định phụ thuộc bên ngoài phải ghi ngày và lý do** (bảng "Quyết định đã chốt" trong `PROGRESS.md`), để người sau biết khi nào nên làm cách khác.
- Đổi dữ liệu Redis thì giữ tương thích với dữ liệu đang có, hoặc ghi rõ cách chuyển đổi trong `CHANGELOG.md`.

## Việc thường gặp

| Muốn | Làm |
|---|---|
| Đổi nhịp học, xác suất | Hằng số đầu file `bot/daily.py`, `bot/review.py`, `bot/exam.py`, `bot/recap.py`; rồi chạy `tools/simulate.py` xem tỷ lệ các chế độ |
| Đổi khoảng cách ôn lại | `INTERVALS`, `MASTERED` trong `bot/srs.py` |
| Thêm lệnh chat | `COMMANDS` và `handle_command` trong `bot/commands.py`; menu "/" và `/help` tự cập nhật theo `COMMANDS` |
| Thêm nút bấm | Hàng nút trong `bot/daily.py`, xử lý trong `_handle_button` của `bot/webhook.py` bằng `_run_once` |
| Thêm chế độ buổi sáng | `bot/daily.py`: hằng số, `_run_mode`, và danh sách của `FORCE_MODE` |
| Nhận loại cập nhật Telegram mới | `allowed_updates` trong `scripts/set_webhook.py`, xử lý trong `handle_update`; nhắc chủ repo chạy lại script |
| Dùng lệnh Redis mới | Thêm vào `tests/fakes.py`, rồi kiểm tra với Redis thật bằng `tools/simulate.py` |
| Thêm, đổi biến môi trường | `bot/config.py`, `.env.example`, bảng trong `README.md` |
| Sửa cách đọc bị sai của một từ | Thêm vào `LEXICAL` trong `bot/sound.py`, và một dòng trong `HEARD` của `tests/test_phrases.py` |
| Đổi cách chọn model | `bot/models.py` (đọc phần đầu file trước) |
| Đổi độ khó của quiz | `make_question` trong `bot/review.py` |
| Đổi độ dài câu | `PHRASE_MAX`, `SENTENCE_MAX` và các con số trong `build_prompt` ở `bot/lesson.py` |
| Đổi chủ đề, prompt, trường của từ | `TOPICS`, `build_prompt`, `SCHEMA`, `is_valid` trong `bot/lesson.py` |

## Phát hành

Theo [docs/RELEASING.md](docs/RELEASING.md). Push lên `main` là Vercel deploy ngay, nên phải qua test trước.

## Khi kết thúc một phiên làm việc

1. Cập nhật `PROGRESS.md`: việc đã xong, điều đã **kiểm chứng** (bằng cách nào) và điều mới chỉ **suy đoán**. Không ghi "chạy được thật" nếu chưa ai chạy.
2. Ghi thay đổi vào `CHANGELOG.md`; hành vi, khóa Redis hay module đổi thì sửa `docs/ARCHITECTURE.md`.
3. Nói rõ việc phải làm ngoài repo: biến môi trường Vercel (nhớ Redeploy), chạy lại `set_webhook.py`, thao tác Upstash.
4. Không xóa file khi chưa hỏi chủ repo.

Đóng gói để chuyển sang phiên khác: `git archive --format=zip -o hanxeng-bot.zip HEAD` (chỉ gồm file đã commit, không lẫn `.env`).
