# Tiến độ

Cập nhật: 2026-12-30. Phiên bản: 0.8.0.

## Tình trạng một câu

Mã đã đủ tính năng và qua test tự động. Từ 0.7.0 bot dạy theo cụm thay cho từ rời. **Bước tiếp theo bắt buộc là thử `/hoc` với Gemini và giọng đọc thật**, vì phần này mới chỉ chạy với bản giả.

## Đã kiểm chứng

| Điều | Bằng cách nào |
|---|---|
| Chọn chế độ, bài học, quiz, bài tổng, ngắt quãng, lệnh chat, ôn tuần, khóa chống chạy trùng | 90 test trong `tests/`, với Redis và Telegram giả |
| Xác thực cron và webhook, che secret trong lỗi và log | Test gọi HTTP thật vào `api/send.py` trên localhost |
| Lệnh Redis đúng cú pháp, luồng chạy trọn 12 tuần, nút bấm trùng bị chặn | `tools/simulate.py`: Redis **thật**, Telegram **giả**, bỏ qua Gemini và TTS |
| Nhịp học | Cùng mô phỏng, trả lời đúng khoảng 80%: 84 ngày có 41 ngày kiểm tra nhanh, 29 ngày học, 12 ngày ôn tuần, 2 bài tổng; 3 từ cũ đều được nâng thành cụm |
| Luật biến âm | Hơn 50 mẫu trong `tests/test_phrases.py`; so 50 câu hằng ngày với thư viện g2pkk (chạy không có MeCab): 41 câu giống, 9 câu khác đã xem từng câu và giữ cách của bot |
| `uv.lock` chỉ có gói từ PyPI và khớp `pyproject.toml` | `uv sync --locked` |
| Dạng dữ liệu của `poll_answer`, `correct_option_ids`, `/multi-exec` | Đọc tài liệu Telegram và Upstash ngày 2026-12-28 |

## Chưa kiểm chứng

- [ ] Bản 0.8.0 build và chạy được trên Vercel (lần đầu có `uv.lock` trong repo).
- [ ] Webhook thật nhận đủ `callback_query`, `message`, `poll_answer`.
- [ ] Bấm "Học luôn": Gemini thật soạn cụm qua được `is_valid`, tự nhiên, đáp án nhiễu hợp lý; có đủ 2 voice; mất bao lâu (hạn mỗi lần gọi 40 giây).
- [ ] Voice chậm 35% nghe có tự nhiên không, có còn nối âm không.
- [ ] Quiz thật: `sendPoll` nhận cả `correct_option_ids` lẫn tên cũ, đáp án đúng hiện đúng.
- [ ] `/model`: gõ tên thật chép từ trang giá thì bot dò đúng.
- [ ] `/hoc` khi Google quá tải: có chuyển sang Flash-Lite và ra bài không. `thinkingLevel` có được chấp nhận không.
- [ ] Menu "/" tự cập nhật sau khi gửi một lệnh.
- [ ] Trả lời quiz xong, `/tiendo` tăng số câu đúng/sai.
- [ ] Bài kiểm tra tổng: 10 voice + 10 poll trong một lần webhook mất bao lâu, có bị 429 không.
- [ ] Đoạn voice ôn tuần: các mp3 nối thẳng phát liền mạch trên điện thoại. Chưa rõ nếu một phần lấy từ Google TTS (dự phòng) thì có bị lỗi không.
- [ ] cron-job.org gọi bằng header `Authorization: Bearer`.
- [ ] Các bước cài đặt trong `README.md` chưa có người mới làm theo từ đầu.

Cách thử nhanh: đặt `FORCE_MODE` lần lượt là `learn`, `review`, `exam`, `recap`, Redeploy, xóa khóa `sent:<ngày>` rồi gọi cron; xong nhớ bỏ `FORCE_MODE`.

## Hạn chế đã biết

- Một bản triển khai chỉ phục vụ một chat. Dùng trong nhóm thì chỉ câu trả lời đầu tiên của mỗi quiz được tính.
- Từ đã kiểm tra trước 0.6.0 chỉ vào lịch ngắt quãng khi được hỏi lại ở bài tổng.
- Ôn tuần chỉ tính từ học từ bản 0.6.0 trở đi, vì trước đó không lưu ngày học.
- Không trả lời quiz thì từ quay lại sau 2 ngày; bỏ qua nhiều quiz sẽ làm ngày kiểm tra nhiều lên.
- Gửi lỗi giữa bài mà thử lại thì phần đã gửi sẽ gửi lại.
- Hạn mức Gemini tính theo project, nên các bot khác dùng chung project cũng ăn vào. Bot này gọi tối đa khoảng 6 đến 12 lần mỗi ngày.
- Key đã bật thanh toán thì mọi lượt gọi đều tính tiền; bot không phát hiện được.
- Cụm và câu do AI sinh, chưa có bước đối chiếu từ điển.
- `bot/sound.py` không biết từ loại: âm căng sau gốc động từ ㄴ/ㅁ (신다 → 신따), chen ㄴ, và từ Hán Hàn đọc căng chỉ đúng nếu có trong `LEXICAL`.
- Câu mới của mỗi từ chỉ có một câu, nên từ bậc 3 trở đi là nghe lại câu đó.
- edge-tts và Google Translate TTS là dịch vụ không chính thức.

## Việc tiếp theo, theo thứ tự

1. **Deploy và thử thật**, sửa những gì vỡ, đánh dấu danh sách trên.
2. Xem nhịp học thực tế sau 2 tuần, chỉnh hằng số nếu ngày kiểm tra quá nhiều.
3. **Luyện nói**: từ bậc 4, hiện nghĩa tiếng Việt, người học gửi voice, Gemini chép lại mà không được biết đáp án, bot so khớp. Cần thử trước: Gemini có nhận voice OGG Opus của Telegram không, và có tự "sửa" câu nói sai không.
4. Bài kiểm tra tổng ưu tiên từ hay sai (hiện vẫn ngẫu nhiên hoàn toàn).
5. Tự chạy test khi push bằng GitHub Actions (chờ chủ repo quyết).
6. Tùy chọn bỏ chữ Hangul khỏi tin nhắn.

## Quyết định đã chốt

| Quyết định | Vì sao |
|---|---|
| cron-job.org lên lịch, không dùng GitHub Actions để chạy bot | Chủ repo chọn; Vercel chỉ cần một endpoint |
| Dạy cả cụm, quiz khó dần tới câu mới | Chủ repo nhận ra từ học rời không nghe ra khi vào câu |
| `/model`: xem trang giá của Google rồi gõ tên, bot dò tên kỹ thuật (2026-12-30) | Chủ repo chọn. Google chưa có API cho biết model miễn phí; có rồi thì nên xem lại |
| Chỉ dạy câu ngắn, thông dụng cho du khách | Chủ repo thấy câu của 0.7.0 quá dài |
| Nâng cấp thẳng trên `main`, không tách nhánh | Chủ repo chọn |
| Học bằng nghe, quiz không hiện chữ Hàn | Mục tiêu là nghe hiểu; audio lỗi mới quay về dạng có chữ |
| Gemini sinh từ trực tiếp, không có danh sách soạn sẵn | Không phải bảo trì dữ liệu; đổi trình độ bằng một biến môi trường |
| Tự tìm model Flash mới nhất khi model cấu hình hỏng | Model Gemini hay bị gỡ; bot báo lên Telegram khi phải đổi |
| Bài tổng và ôn tuần chạy qua nút bấm | Quá dài so với giới hạn khoảng 30 giây của cron-job.org |
| Ngắt quãng kiểu Leitner 6 bậc (1, 3, 7, 14, 30, 60 ngày) | Đơn giản, dễ kiểm tra; mỗi quiz chỉ có đúng hoặc sai nên không cần thuật toán phức tạp hơn |
| Ưu tiên bậc thấp, nhưng giữ 2 trong 4 chỗ cho từ mới | Từ cũ dồn lại không được chặn từ mới học |
| Khóa 330 giây khi đang chạy, 2 ngày khi xong | Hàm bị Vercel ngắt thì vẫn thử lại được trong ngày |
| `/hoc` tối đa 5 từ mỗi ngày | Học dồn thì bài ôn cũng dồn |
| Nối mp3 trực tiếp | Vercel không có ffmpeg |
| Vẫn nhận `?key=` ở cron | Không làm hỏng job cũ; tài liệu chỉ hướng dẫn dùng header |
| Giấy phép MIT | Chủ repo chọn |
