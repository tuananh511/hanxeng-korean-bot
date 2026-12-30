# Nhật ký thay đổi

Phiên bản theo [SemVer](https://semver.org/lang/vi/).

## 0.8.0 - 2026-12-30

- `/model` đổi cách làm: bot gửi link trang giá của Google, bạn xem model nào miễn phí rồi gửi tên, bot tự dò ra tên kỹ thuật. Tên chưa chắc thì hỏi lại bằng nút.
- Dùng được cả bản preview và Gemma nếu trang giá ghi miễn phí.
- Tài liệu ghi ngày và lý do chọn cách này, để người fork biết khi nào nên đổi.
- Khóa Redis: thêm `model_wait`, bỏ `unusable_models`. Model đã chọn trước đó giữ nguyên.

## 0.7.4 - 2026-12-30

- Dạy câu ngắn cho du khách: 1 đến 3 từ, tối đa 14 ký tự. Câu dài hơn bị loại.
- Chủ đề đổi thành 12 tình huống du lịch (gọi món, hỏi giá, hỏi đường, taxi, khách sạn...), cứ 3 từ đổi một lần.
- Cụm dài đã học ở các bản trước được soạn lại thành câu ngắn, xen kẽ với từ mới, giữ nguyên tiến độ.
- Phiên âm giữ nguyên hình từ khi nối âm: `hwajangsil‿eodiyeyo` thay cho `hwajangsi reodiyeyo`.

## 0.7.3 - 2026-12-30

- Sửa lỗi `/model` không chọn được model nào khi Google quá tải: chọn là lưu ngay, không gọi thử nữa. Mở menu cũng không tốn lượt.
- Google quá tải (503) hoặc treo thì bot thử lại rồi chuyển sang model khác, chốt cuối là Flash-Lite, để vẫn có bài.
- Báo lý do thật của từng model (quá tải, hết lượt, treo, bị gỡ) thay cho câu chung chung.
- Yêu cầu Gemini suy nghĩ ít hơn để trả lời nhanh hơn.
- Model không miễn phí hoặc đã bị gỡ được ghi nhớ khi soạn bài và ẩn khỏi `/model` trong 7 ngày.
- Khóa Redis `free_models` không còn dùng, thay bằng `unusable_models`.

## 0.7.2 - 2026-12-30

- `/model` chỉ hiện model **miễn phí**: bỏ Pro, Neon, Carbon, rồi gọi thử từng model còn lại. Kết quả nhớ 1 ngày, có nút kiểm tra lại.
- Thấy được các model đặt tên kiểu mới như `gemini-helium`, `gemini-4-hydrogen`; bản 0.7.1 bỏ sót.
- Menu lệnh khi gõ "/" tự cập nhật sau khi deploy, không cần chạy `scripts/set_webhook.py`.
- Chế độ tự động: hết lượt Flash thì dùng tiếp Flash-Lite.
- Chờ Gemini tối đa 60 giây vì model mới suy nghĩ lâu hơn; quá giờ thì sang model khác. Bỏ tham số `temperature`, model mới không dùng.
- Khóa Redis mới: `free_models`, `command_menu`.

## 0.7.1 - 2026-12-30

- Hết lượt gọi Gemini (429) được báo đúng là hết lượt, kèm giờ có lại, thay vì "model bị gỡ" hoặc "bấm lại để thử".
- Lệnh `/model`: chọn model Gemini ngay trong chat, từ danh sách Google đang mở. Bot gọi thử rồi mới lưu. Không cần sửa biến môi trường hay Redeploy.
- Khóa Redis mới: `gemini_model`. Chạy lại `scripts/set_webhook.py` là **tùy chọn**, chỉ để `/model` hiện trong menu lệnh.

## 0.7.0 - 2026-12-30

Học theo **cụm** thay cho từ rời: từ học riêng thường không nghe ra khi nằm trong câu. Không phải đổi biến môi trường. Dữ liệu Redis cũ dùng tiếp được; quay lại bản 0.6.0 cũng được.

- Mỗi bài là một cụm nói được ngay, kèm 2 cụm thay từ. Voice đọc chậm một lần rồi tốc độ thật hai lần.
- Bài học chỉ ra chỗ nào đổi âm khi nói liền (밥 먹는: bap·meok → bam·meong) và một luật biến âm. Tính bằng luật trong `bot/sound.py`, không do AI đoán.
- Quiz khó dần theo bậc: cụm đã học, rồi phân biệt cụm thay từ ở tốc độ thật, rồi câu mới chưa từng nghe.
- Từ đã học trước đây được nâng dần thành cụm, xen kẽ với từ mới, giữ nguyên bậc.
- Ôn tuần và "hay nghe nhầm" trong `/tiendo` dùng cả cụm.
- Loại bài có lẫn chữ Latin hay chữ số, vì cách đọc tính ra sẽ sai.
- Khóa Redis mới: `lesson_count`. Mục trong `words` có thêm trường, xem `docs/ARCHITECTURE.md`.
- Chạy lại `scripts/set_webhook.py` là **tùy chọn**, chỉ để đổi chữ mô tả lệnh `/hoc`.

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
