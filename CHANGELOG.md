# Nhật ký thay đổi

Phiên bản theo [SemVer](https://semver.org/lang/vi/).

## 0.6.0 - 2026-12-28

**Khi nâng cấp phải chạy lại `scripts/set_webhook.py`** để bot nhận được lệnh chat và câu trả lời quiz. Dữ liệu Redis cũ dùng tiếp được.

- Lặp lại ngắt quãng: bot nhớ câu trả lời quiz, từ sai mai hỏi lại, từ đúng giãn dần tới 60 ngày.
- Lệnh `/hoc` học thêm từ mới (tối đa 5 từ/ngày) và `/tiendo` xem tiến độ.
- Chủ nhật: nghe ôn các từ trong tuần bằng một đoạn voice Hàn, Việt, Hàn.
- Cron xác thực bằng header `Authorization: Bearer`; dạng `?key=` vẫn chạy.
- Lỗi và log không còn chứa token, key, host Redis hay chat id.
- Tự chờ và gửi tiếp khi Telegram giới hạn tốc độ (429).
- Khóa chống bấm đúp tự nhả sau 330 giây nếu hàm bị ngắt giữa chừng, thay vì kẹt 2 ngày.
- `sendPoll` dùng `correct_option_ids` của Bot API 9.6, vẫn gửi kèm tên cũ.
- Loại từ có đáp án nhiễu trùng nhau; chuẩn hóa Unicode để không dạy trùng từ.
- Gộp lệnh Redis, giữ kết nối HTTP để chạy nhanh hơn.
- Thêm `scripts/get_chat_id.py`, `SECURITY.md`, giấy phép MIT, `uv.lock`.

## 0.4.0 - 2026-12-19

- Ngày kiểm tra tổng ngẫu nhiên sau khi học thêm từ 10 từ.

## 0.3.0 - 2026-12-05

- Lời mời học kèm nút bấm qua Telegram webhook; ngày học và ngày kiểm tra chọn ngẫu nhiên.

## 0.2.0 - 2026-12-04

- Bản đầu: Gemini sinh từ, đọc bằng TTS, quiz nghe, chạy trên Vercel với Upstash Redis.
