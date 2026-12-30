# Kiến trúc

## Hai luồng chạy
**1. Mỗi sáng** — cron-job.org → GET `/` (header `Authorization: Bearer <CRON_SECRET>`, hoặc `?key=` kiểu cũ) → `bot.daily.run_daily()`:
1. Giữ khóa `sent:<ngày>` (NX); đã có thì bỏ qua (chống gửi trùng khi job dự phòng chạy)
2. Chọn chế độ bằng `choose_mode(...)` (Chủ nhật có đủ từ thì là ôn cuối tuần)
3. Chế độ **kiểm tra tổng** → gửi lời mời kèm 2 nút: "Làm bài ngay" / "Để hôm khác" (bài chỉ gửi khi bấm nút)
   Chế độ **kiểm tra nhanh** → `bot.review.send_review()` gửi quiz nghe các từ mới học và từ đến hạn
   Chế độ **ôn cuối tuần** → gửi lời mời: "Nghe ôn" / "Học từ mới" / "Để hôm khác"
   Chế độ **học** → gửi lời mời kèm 2 nút: "Học luôn" / "Để hôm khác"
4. Xong thì đánh dấu `sent:<ngày>` trong 2 ngày; lỗi thì nhả khóa để job dự phòng thử lại

**2. Khi bạn tương tác** — Telegram → POST `/` (header secret) → `bot.webhook.handle_update()`:
- `skip:<ngày>` → sửa tin nhắn, không làm gì thêm
- `learn:<ngày>` → khóa `lesson:<ngày>` (NX) → `bot.lesson.start_lesson()`:
  Gemini soạn cụm → `bot.sound` tính chỗ đổi âm → TTS → gửi tin nhắn + voice cụm (chậm, thật, thật) + voice 2 cụm thay từ → ghi Redis, đẩy từ vào hàng chờ kiểm tra
- `exam:<ngày>` → khóa `exam:<ngày>` (NX) → `bot.exam.send_exam()`:
  chọn ngẫu nhiên tối đa 10 từ trong toàn bộ `ko_seen` → mỗi từ 1 voice + 1 poll → ghi `exam_base`, bỏ các từ đã hỏi khỏi `ko_untested`
- `recap:<ngày>` → khóa `recap:<ngày>` (NX) → `bot.recap.send_recap()`: 1 voice ghép Hàn, Việt, Hàn chậm, Hàn cho từng cụm, kèm danh sách cụm (nghĩa bị che)
- `/model` → `bot.models.ask()`: gửi link trang giá, đặt `model_wait`; tin chữ thường kế tiếp là tên model → `choose_by_text()` dò trong ListModels → lưu `gemini_model`. Tên chưa chắc thì hỏi lại bằng nút `model:<tên>`; `model:auto` là bỏ lựa chọn. Các nút này không hết hạn theo ngày
- `poll_answer` → `bot.srs.record_answer()`: tra `poll:<id>` xem poll hỏi từ nào, cập nhật bậc và ngày hỏi lại
- `message` → `bot.commands.handle_command()`: `/hoc`, `/tiendo`, `/model`, `/help`; chữ thường thì bỏ qua, trừ khi đang chờ tên model
- Nút của ngày cũ, hoặc bấm từ chat khác: bỏ qua

**Khóa chống chạy trùng** (`acquire` / `finish` / `release` trong bot/store.py): lúc đang chạy khóa chỉ sống 330 giây,
xong mới kéo dài thành 2 ngày. Hàm bị ngắt giữa chừng thì khóa tự hết hạn, không kẹt cả ngày.

## Học theo cụm (từ 0.7)
Đơn vị theo dõi vẫn là **từ khóa** (`ko`), nhưng thứ được nghe và hỏi là cụm hoặc câu chứa nó.
- `lesson_count` chẵn: soạn lại một từ cũ chưa có `phrase` hoặc `phrase` dài hơn `PHRASE_MAX` (bậc thấp trước), giữ bậc và nghĩa. Lẻ, hoặc hết từ cũ: dạy từ mới.
- Mỗi bài gợi ý Gemini một luật biến âm, xoay vòng theo `TEACH_ORDER`. Cụm không có luật đó thì bài giải thích luật có thật trong cụm.
- Câu hỏi theo bậc (`make_question`): bậc 0 cụm đã học, chậm 15%; bậc 1 cụm gốc hoặc cụm thay từ, tốc độ thật; bậc 2 trở lên câu mới `new_ko`, tốc độ thật. Từ chưa có `phrase` thì vẫn hỏi từ rời.
- `bot/sound.py`: `spoken` (cách nghe, bằng Hangul), `reading` (phiên âm cả cụm, ‿ là chỗ nối sang từ sau), `shifts` (chỗ đổi âm). Luật đều thì tính; từ đọc khác lệ nằm ở `LEXICAL`. Sau trợ từ 은/는/을/를 coi như có ngắt nhẹ, không nối.

## Lặp lại ngắt quãng (bot/srs.py)
- Mỗi từ có một bậc 0..5, hỏi lại sau 1, 3, 7, 14, 30, 60 ngày. Đúng: lên 1 bậc. Sai: về bậc 0. Từ bậc 4 trở lên tính là đã thuộc.
- Gửi poll xong là hẹn lại sau 2 ngày phòng khi bạn không trả lời; `ZADD GT` nên không kéo từ đã thuộc về sớm hơn.
- `GETDEL poll:<id>` để Telegram gửi lại cùng câu trả lời cũng chỉ tính 1 lần.
- Kiểm tra nhanh 4 từ: giữ tối thiểu 2 chỗ cho từ mới học (nếu có), còn lại là từ đến hạn, bậc thấp trước.

## Quy tắc chọn chế độ (bot/daily.py)
- Chủ nhật và có ≥ RECAP_MIN (3) từ để ôn → ôn cuối tuần
- Đã học thêm ≥ EXAM_MIN (10) từ kể từ lần kiểm tra tổng trước → mỗi sáng 25% (EXAM_PROB) là ngày kiểm tra tổng;
  học thêm tới EXAM_FORCE (15) từ mà chưa gặp thì bắt buộc
- Không có từ chờ (mới học chưa kiểm tra, hoặc đến hạn ôn lại) → học
- Từ mới chưa kiểm tra ≥ REVIEW_MAX (4), hoặc tổng số từ chờ ≥ REVIEW_FORCE (8) → kiểm tra nhanh bắt buộc
- Còn lại → 50% kiểm tra nhanh, 50% học (seed theo ngày nên chạy lại vẫn cùng kết quả)
- Kiểm tra tổng hỏi EXAM_QUESTIONS (10) từ ngẫu nhiên trong TẤT CẢ từ đã học; xong thì bộ đếm "từ học thêm" về 0
- Bấm "Để hôm khác" ở lời mời kiểm tra tổng thì bài chưa tính là đã làm, các ngày sau vẫn đủ điều kiện
- Kiểm tra nhanh hỏi tối đa REVIEW_MAX từ; từ còn dư để lần sau
- Học bài mới không có quiz cuối bài; quiz chỉ có ở ngày kiểm tra

## Module
| File | Trách nhiệm |
|---|---|
| api/send.py | HTTP handler mỏng: GET cho cron, POST cho webhook; xác thực; che secret trong lỗi |
| bot/config.py | Đọc biến môi trường thành Settings |
| bot/daily.py | Chọn chế độ mỗi sáng (học / kiểm tra nhanh / kiểm tra tổng / ôn cuối tuần), gửi lời mời, điều phối kiểm tra nhanh |
| bot/lesson.py | Bài học theo cụm: chủ đề, prompt, schema, validate, nâng từ cũ, start_lesson() |
| bot/sound.py | Biến âm: cách nghe thực tế, phiên âm, chỗ đổi âm và luật |
| bot/review.py | Kiểm tra nhanh bằng audio các cụm chờ kiểm tra; `make_question()` chọn độ khó, `ask_words()` dùng chung với kiểm tra tổng |
| bot/exam.py | Kiểm tra tổng: đếm từ học thêm, chọn ngẫu nhiên trong toàn bộ từ đã học, gửi bài |
| bot/recap.py | Ôn cuối tuần bằng voice |
| bot/srs.py | Lặp lại ngắt quãng: ghi câu trả lời, tính ngày hỏi lại, tìm từ yếu |
| bot/commands.py | Lệnh /hoc, /tiendo, /model, /help |
| bot/models.py | Đổi model trong chat: dò tên người dùng gõ ra tên kỹ thuật; thứ tự model để thử |
| bot/webhook.py | Kiểm tra đúng chat, phân loại cập nhật, xử lý nút bấm, khóa chống bấm đúp |
| bot/gemini.py | Gọi Gemini, danh sách model, tự phát hiện model, thử lại |
| bot/tts.py | edge-tts (chính), Google Translate TTS (dự phòng), ba tốc độ SLOW, EASY, NATURAL; đọc song song |
| bot/telegram.py | sendMessage (kèm nút) / editMessageText / answerCallbackQuery / sendVoice / sendPoll; chờ và thử lại khi bị 429; lỗi không chứa token |
| bot/store.py | Upstash Redis qua REST: `cmd` (1 lệnh), `tx` (nhiều lệnh trong 1 transaction), khóa chống chạy trùng |
| bot/util.py | Ngày theo giờ Việt Nam |
| scripts/ | get_chat_id.py, set_webhook.py, check_models.py, local_run.py |
| tools/simulate.py | Mô phỏng nhiều tuần với Redis thật và Telegram giả |
| tests/ | test_core.py: luồng bot với FakeStore (Redis giả); test_learning.py: ngắt quãng, lệnh, ôn tuần; test_phrases.py: biến âm, bài theo cụm, độ khó quiz; test_infra.py: HTTP endpoint, Telegram, Upstash, che secret |

## Khóa Redis
| Khóa | Kiểu | Ý nghĩa |
|---|---|---|
| sent:<yyyy-mm-dd> | string, TTL 330 giây rồi 2 ngày | Hôm nay đã gửi lời mời hoặc kiểm tra |
| lesson:<yyyy-mm-dd> | string, TTL 330 giây rồi 2 ngày | Hôm nay đã soạn bài mới (khóa chống bấm đúp) |
| exam:<yyyy-mm-dd> | string, TTL 330 giây rồi 2 ngày | Hôm nay đã gửi bài kiểm tra tổng (khóa chống bấm đúp) |
| recap:<yyyy-mm-dd> | string, TTL 330 giây rồi 2 ngày | Hôm nay đã gửi bài ôn tuần |
| extra:<yyyy-mm-dd> | string (số), TTL 2 ngày | Số từ đã học thêm bằng /hoc hôm nay (tối đa 5) |
| extra_running | string, TTL 330 giây | Đang soạn bài cho /hoc |
| update:<id> | string, TTL 330 giây | Tin nhắn đã xử lý (Telegram có thể gửi lại) |
| poll:<id> | string JSON {ko, correct}, TTL 30 ngày | Poll hỏi từ nào, đáp án đúng ở vị trí nào |
| ko_box | hash ko → bậc 0..5 | Mức độ thuộc |
| ko_due | zset ko → số thứ tự ngày | Ngày hỏi lại |
| ko_learned | zset ko → số thứ tự ngày | Ngày học (từ v0.6) |
| ko_wrong | zset ko → số lần sai | Tìm từ hay sai |
| stat_right, stat_wrong | string (số) | Tổng số câu đúng, sai |
| exam_base | string (số) | Số từ đã học (SCARD ko_seen) tại lần kiểm tra tổng gần nhất; chưa có = 0 |
| ko_seen | set | Mọi từ đã dạy (chống trùng, đếm số bài) |
| ko_recent | list (300 từ gần nhất) | Đưa vào prompt để Gemini tránh |
| ko_untested | list | Từ đã học nhưng chưa kiểm tra, theo thứ tự học |
| words | hash ko → JSON {ko, rom, vi, wrong_vi}; từ 0.7 thêm form, phrase, phrase_vi, swaps, new_ko, new_vi, wrong_phrase_vi, wrong_new_vi, tip | Dữ liệu để tạo quiz. Không có `phrase` là từ cũ chưa nâng. `wrong_vi` giữ lại cho trường hợp rollback |
| gemini_model | string | Model chọn bằng /model; không có = theo GEMINI_MODELS hoặc tự động |
| model_wait | string, TTL 10 phút | Vừa gõ /model, đang chờ tên model |
| command_menu | string JSON | Menu lệnh đã đăng ký với Telegram; khác `COMMANDS` thì đăng ký lại |
| lesson_count | string (số) | Số bài đã học từ 0.7, để xen kẽ từ cũ và từ mới |

## Quyết định thiết kế
- Không dùng GitHub Actions; cron-job.org lên lịch, Vercel làm endpoint.
- Vercel Python runtime mới bắt buộc `[tool.vercel] entrypoint = "api.send:handler"` trong pyproject.toml.
- Bài học sinh live bằng Gemini; số bài và chủ đề tính theo số từ đã học, không theo lịch (bỏ ngày nào cũng không lệch). Cứ 3 từ đổi tình huống.
- Học theo cụm: từ rời đổi âm khi vào câu nên học riêng thì không nghe ra.
- Biến âm tính bằng luật, không hỏi Gemini, vì sai là dạy sai. Không dùng thư viện g2p vì cần MeCab, khó chạy trên Vercel.
- Học bằng nghe: quiz hỏi bằng audio, không hiện chữ Hàn; audio lỗi thì quiz quay về dạng có chữ.
- Nút hỏi hứng cần webhook; webhook luôn trả 200 để Telegram không gửi lại cú bấm, lỗi xử lý bằng khóa NX + nhả khóa khi lỗi.
- Model Gemini: model chọn bằng /model → GEMINI_MODELS → tự động: Flash mới nhất, rồi Flash-Lite mới nhất → báo Telegram khi phải đổi.
- **Người dùng tự xem model miễn phí trên trang giá rồi gõ tên (chọn ngày 2026-12-30).** ListModels lúc đó không cho biết giá hay hạn mức. Đã bỏ: lọc theo tên (0.7.1, sót khi Google đổi kiểu đặt tên), gọi thử từng model (0.7.2, tốn lượt và hỏng khi quá tải). Xem lại khi Google có API về giá hoặc hạn mức.
- Gói miễn phí hay trả 503 hoặc treo: mỗi lần gọi chờ tối đa 40 giây, 503 thử lại 1 lần, treo thì sang model khác ngay, chốt cuối là Flash-Lite. `thinkingLevel: low` cho nhanh; model trả 400 thì gọi lại không kèm.
- Secret chỉ nằm ở Vercel env (hoặc `.env` trên máy), không bao giờ commit. Xem SECURITY.md.
- sendPoll gửi cả `correct_option_ids` (Bot API ≥ 9.6) lẫn `correct_option_id` (tên cũ).

## Ràng buộc
- Bài kiểm tra tổng (10 voice + 10 poll) chạy trong webhook chứ không chạy trong cron, vì dễ vượt 30 giây của cron-job.org.
- cron-job.org timeout khoảng 30 giây/request; GET mỗi sáng gồm kiểm tra tối đa 4 từ (TTS chạy song song) nên thường dưới ngưỡng này.
- Telegram khuyến nghị tối đa khoảng 1 tin/giây mỗi chat; bài kiểm tra tổng gửi hơn 20 tin nên phải chịu được lỗi 429.
- Vercel không có ffmpeg → audio dùng mp3 trực tiếp từ TTS.
- Ngày tính theo giờ Việt Nam (UTC+7).
- Đăng ký webhook (setWebhook) vô hiệu hóa getUpdates của bot này.
