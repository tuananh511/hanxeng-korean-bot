# HanXeng_bot 🇰🇷

Bot Telegram dạy người Việt những câu tiếng Hàn **ngắn, thông dụng khi đi du lịch**: gọi món, hỏi giá, hỏi đường. Mỗi ngày khoảng 1 phút, học **cả câu** và chủ yếu bằng **nghe**.

*A Telegram bot that teaches Vietnamese speakers short, ready-to-say Korean travel phrases, showing how sounds change in connected speech. Runs serverless on Vercel with Gemini, edge-tts and Upstash Redis.*

## Bot làm gì
Mỗi sáng bot tự chọn một trong các chế độ:

| Chế độ | Nội dung |
|---|---|
| 📚 Học | Hỏi bạn có hứng học không. Bấm "Học luôn" thì nhận 1 cụm nói được ngay, voice đọc chậm rồi tốc độ thật, 2 cụm thay từ, và chỗ nào đổi âm khi nói liền |
| 🧠 Kiểm tra nhanh | Quiz nghe chọn nghĩa, tối đa 4 câu: cụm mới học và cụm đến hạn ôn lại |
| 📝 Kiểm tra tổng | Khi đã học thêm từ 10 từ: 10 câu ngẫu nhiên trong toàn bộ từ đã học |
| 🎧 Ôn cuối tuần | Chủ nhật: một đoạn voice đọc lại các cụm trong tuần và vài cụm hay sai, chỉ nghe, không có câu hỏi |

### Vì sao học cả cụm
Trong tiếng Hàn, âm đổi khi đứng cạnh nhau: 밥 đọc riêng là *bap*, nhưng 밥 먹는 중이에요 nghe là *bam meongneun jungieyo*. Học từng từ rời thì vào câu không nhận ra. Vì vậy quiz khó dần:

1. Nghe lại cụm đã học, hơi chậm.
2. Tốc độ thật, phân biệt cụm gốc với cụm đã thay một từ.
3. Nghe một câu mới, chưa từng gặp, có từ khóa bên trong.

Bot nhớ bạn trả lời đúng hay sai để **lặp lại ngắt quãng**: từ sai quay lại vào ngày mai, từ đã thuộc giãn dần tới 60 ngày.

Bot phục vụ **một** cuộc trò chuyện (chat id của bạn). Muốn dùng, bạn triển khai một bản riêng theo hướng dẫn dưới.

## Lệnh trong chat
| Lệnh | Việc |
|---|---|
| `/hoc` | Học thêm 1 cụm ngay, tối đa 5 cụm/ngày |
| `/tiendo` | Xem tiến độ |
| `/model` | Đổi model Gemini soạn bài |

### Chọn model Gemini
Không cần sửa biến môi trường hay Redeploy:

1. Gõ `/model`. Bot gửi link [trang giá của Google](https://ai.google.dev/gemini-api/docs/pricing).
2. Trên trang đó, tìm model có cột **Free Tier** ghi **"Free of charge"**.
3. Gửi tên model vào chat, ví dụ `Gemini 3.5 Flash-Lite`. Không cần đúng từng dấu: bot tự dò ra tên kỹ thuật `gemini-3.5-flash-lite`. Chưa chắc thì bot hỏi lại bằng nút bấm.

Gõ gộp cũng được: `/model 3.5 flash-lite`. Bấm **🔄 Để bot tự chọn** để quay về `GEMINI_MODELS`, hoặc bản Flash mới nhất rồi Flash-Lite.

Nên chọn bản nào: bản mới nhất soạn hay hơn nhưng hay quá tải và ít lượt; bản có chữ Flash-Lite ổn định và nhiều lượt hơn.

**Khi Google quá tải.** Gói miễn phí hay gặp lỗi 503 hoặc treo. Bot thử lại, rồi lần lượt chuyển sang model khác, cuối cùng là Flash-Lite, và báo lý do thật. Chỉ khi mọi model đều hỏng thì mới không có bài.

> [!WARNING]
> Chỉ miễn phí khi project của key **chưa bật thanh toán**. Đã bật thì mọi lượt gọi đều tính tiền, kể cả model ghi "Free of charge".

Quiz và ôn tuần không gọi Gemini, mỗi bài học thường tốn 1 lượt. Hạn mức tính theo project Google, nên các bot dùng chung project sẽ chia nhau; xem mức của bạn ở [AI Studio](https://aistudio.google.com/rate-limit).

> [!NOTE]
> **Dành cho người fork.** Cách "xem trang giá rồi gõ tên" được chọn ngày **30/12/2026**, vì lúc đó Google không có API nào cho biết model nào miễn phí. Bot từng thử lọc theo tên (bỏ sót khi Google đổi kiểu đặt tên) và gọi thử từng model (tốn lượt, hỏng khi Google quá tải). Nếu bạn đọc dòng này về sau và Google đã công bố giá hay hạn mức qua API, bạn có thể thay bằng danh sách bấm chọn: phần cần sửa nằm gọn trong [`bot/models.py`](bot/models.py).

## Cách hoạt động
```mermaid
flowchart LR
    C[cron-job.org] -- GET mỗi sáng --> V[Vercel<br/>api/send.py]
    T[Telegram] -- POST: nút bấm, lệnh, đáp án quiz --> V
    V -- tin nhắn, voice, quiz --> T
    V --> G[Gemini<br/>soạn cụm]
    V --> S[edge-tts<br/>giọng đọc]
    V <--> R[(Upstash Redis<br/>tiến độ)]
```
Chi tiết luồng, module và khóa Redis: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Cài đặt
Cần có: [uv](https://docs.astral.sh/uv/), tài khoản Vercel, Upstash, cron-job.org và API key từ [Google AI Studio](https://aistudio.google.com/).

**1. Tạo bot và lấy cấu hình**

Tạo bot với [@BotFather](https://t.me/BotFather), tạo một database Redis trên Upstash, rồi:
```bash
cp .env.example .env      # điền giá trị vào .env; file này đã được gitignore
python -c "import secrets; print(secrets.token_hex(32))"   # chạy 2 lần: CRON_SECRET và WEBHOOK_SECRET
```
Nhắn cho bot một tin bất kỳ rồi lấy chat id:
```bash
uv run --env-file .env python scripts/get_chat_id.py
```

**2. Deploy lên Vercel**

Fork repo, import vào Vercel, đặt các biến trong bảng dưới ở *Settings → Environment Variables* (chọn môi trường Production). Sửa biến xong phải Redeploy.

**3. Đăng ký webhook** (một lần, để nút bấm, lệnh và quiz hoạt động)
```bash
uv run --env-file .env python scripts/set_webhook.py https://<project>.vercel.app/
```
Kết quả `getWebhookInfo` phải có `url` đúng và không có `last_error_message`.

**4. Lên lịch**

Trên cron-job.org tạo job GET tới `https://<project>.vercel.app/`, ví dụ 9:00 hằng ngày, múi giờ Asia/Ho_Chi_Minh, và thêm header:
```
Authorization: Bearer <CRON_SECRET>
```
Có thể thêm một job dự phòng sau đó 30 phút: hôm nào đã gửi rồi thì bot tự bỏ qua.

## Biến môi trường
| Biến | Bắt buộc | Ý nghĩa |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | Token từ BotFather |
| `TELEGRAM_CHAT_ID` | ✅ | Chat nhận bài học |
| `CRON_SECRET` | ✅ | Khóa cho cron-job.org |
| `WEBHOOK_SECRET` | ✅ cho nút bấm | Khóa Telegram gửi kèm webhook (chỉ gồm `A-Z a-z 0-9 _ -`) |
| `GEMINI_API_KEY` | ✅ | Key Google AI Studio |
| `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` | ✅ | Lấy ở mục REST API của database |
| `GEMINI_MODELS` | | Các model ưu tiên, cách nhau bằng dấu phẩy. Trống = tự chọn bản Flash mới nhất, rồi Flash-Lite. Model chọn bằng `/model` được ưu tiên hơn |
| `LEVEL` | | Trình độ, mặc định `TOPIK I (người mới bắt đầu)` |
| `TTS_VOICE` | | Giọng đọc, mặc định `ko-KR-SunHiNeural` |
| `FORCE_MODE` | | Chỉ để test: `learn`, `review`, `exam` hoặc `recap` |

## Phát triển
```bash
uv run python -m unittest discover -s tests                 # test, không cần secret hay mạng
uv run --env-file .env python scripts/check_models.py       # soạn thử một bài bằng MỌI model, xem model nào chạy (key đã bật thanh toán thì tốn tiền)
uv run --env-file .env python scripts/local_run.py          # chạy thật 1 lần: gửi tin thật, ghi Redis thật
```
Muốn làm tiếp dự án (người hay AI): bắt đầu từ [`AGENTS.md`](AGENTS.md), tình trạng hiện tại ở [`PROGRESS.md`](PROGRESS.md), thay đổi theo phiên bản ở [`CHANGELOG.md`](CHANGELOG.md).

## Xử lý sự cố
| Hiện tượng | Cách xử lý |
|---|---|
| Lệnh `/hoc`, `/tiendo` không phản hồi, hoặc trả lời quiz mà tiến độ không đổi | Chạy lại `set_webhook.py https://<project>.vercel.app/` để nhận đủ loại cập nhật |
| Gõ `/` không thấy lệnh mới | Gửi một lệnh bất kỳ (vd `/tiendo`) để bot tự đăng ký menu, rồi đóng và mở lại khung chat |
| Bấm nút không phản hồi | `set_webhook.py info`, xem `last_error_message` |
| Bot báo hết lượt hoặc Google quá tải | Đợi, hoặc gõ `/model` đổi sang một bản Flash-Lite |
| Bot báo model Gemini lỗi | Gõ `/model` chọn model khác, hoặc bấm "Tự động" |
| Muốn gửi lại lời mời hôm nay | Upstash CLI: `DEL sent:<yyyy-mm-dd>` |
| Muốn học thêm hoặc thi lại trong ngày | `DEL lesson:<yyyy-mm-dd>` `DEL exam:<yyyy-mm-dd>` hoặc `DEL recap:<yyyy-mm-dd>` |
| Muốn thử một chế độ cụ thể | Đặt `FORCE_MODE`, Redeploy; xong nhớ xóa |
| Muốn học lại từ đầu | `FLUSHALL` (**xóa toàn bộ** dữ liệu trong database) |

## Lưu ý
- Cụm và câu do AI sinh ra nên có thể sai. Hãy tra lại khi cần độ chính xác.
- Phần đổi âm tính theo luật chung; một số từ có cách đọc riêng mà bot chưa biết. Nghe voice là chuẩn hơn.
- `edge-tts` và Google Translate TTS (dự phòng) đều là dịch vụ không chính thức, có thể ngừng hoạt động bất cứ lúc nào.

Bảo mật: [`SECURITY.md`](SECURITY.md). Giấy phép: [MIT](LICENSE).
