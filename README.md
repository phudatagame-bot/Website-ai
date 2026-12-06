# ROXBOY AI VIP v2

Không gian làm việc AI đa nhà cung cấp (OpenAI · Claude · Gemini) chạy bằng **FastAPI + uvicorn**.
Chỉ cần một lệnh: `python app.py`.

## Chạy nhanh

```bash
python app.py
```

`app.py` tự động: kiểm tra & cài thư viện còn thiếu → tạo `.env` (kèm `APP_SECRET` ngẫu nhiên)
→ chọn cổng trống → khởi động server → mở trình duyệt.

| Lệnh | Tác dụng |
|---|---|
| `python app.py` | Chạy bình thường (http://localhost:8000) |
| `python app.py --port 9000` | Đổi cổng |
| `python app.py --reload` | Tự reload khi sửa code |
| `python app.py --public` | Mở cho mạng LAN/Internet (**đặt `APP_ACCESS_KEY` trước**) |
| `python app.py --no-browser --no-install` | Không mở trình duyệt / không tự cài gói |

Windows: bấm đúp `run.bat` · Linux/macOS: `./run.sh` (tự tạo `.venv`).

Sau khi chạy: Dashboard `/` · mọi file `.html` trong `static/` tại `/<tên>.html` · API docs `/docs`.
Mở `.env` và điền ít nhất một API key (OPENAI / ANTHROPIC / GEMINI).

## Cài đặt API trên giao diện
Menu **⚙ Cài đặt API**: dán key mới, đổi model, bấm **Kiểm tra** để thử key, hoặc **Xoá key**.
Lưu thẳng vào `.env`, có hiệu lực ngay. Chỉ đổi được từ chính máy chạy server (hoặc khi đã đặt `APP_ACCESS_KEY`).

## AI thông minh hơn ở đâu?

- **Chế độ 🔱 Kết hợp 3 AI** (mặc định): lập kế hoạch → OpenAI, Claude, Gemini cùng viết bản nháp song song →
  một AI hợp nhất thành 1 đáp án tốt nhất. Một AI lỗi thì các AI còn lại vẫn chạy. Câu đơn giản tự đi đường nhanh.

- **Chế độ Thông minh**: Planner lập kế hoạch → Solver trả lời → Reviewer kiểm tra & chỉnh sửa.
  Câu hỏi đơn giản tự bỏ qua pipeline (1 lượt) để nhanh và rẻ.
- **Tự chọn skill** theo nội dung câu hỏi (tiếng Việt + Anh), có thể chọn thêm thủ công.
- **Auto provider + fallback**: lỗi/timeout thì tự chuyển sang provider khác đã có key; có retry.
- **Đính kèm file/ZIP** vào chat; khoá bí mật (sk-…, AIza…, private key, password=…) tự bị che trước khi gửi AI.
- **So sánh nhiều AI** song song; lịch sử SQLite (có xoá); render Markdown + nút sao chép code.
- Bảo mật: không chạy code tải lên, chặn path traversal, giới hạn tốc độ, tuỳ chọn `APP_ACCESS_KEY`.

## Cấu hình (`.env`)
Xem `.env.example`. Các biến mới: `APP_ACCESS_KEY`, `MAX_HISTORY_MESSAGES`, `REQUEST_TIMEOUT`,
`RATE_LIMIT_PER_MIN`, `ALLOW_FALLBACK`. Tên model có thể đổi bất cứ lúc nào qua `*_MODEL`.

## API
`GET /api/health` · `GET /api/providers` · `GET /api/skills` · `POST /api/chat`
(`mode`: `smart|fast|compare`, `provider`: `auto|openai|claude|gemini`, `attachments`) ·
`POST /api/analyze` · `GET/DELETE /api/conversations[/{id}]`

## Test
```bash
pip install -r requirements-dev.txt
pytest
```

## Cấu trúc
```text
app.py            launcher (python app.py)
app/              FastAPI: main, models, config
  agents/         planner → solver → reviewer, compare
  providers/      OpenAI / Claude / Gemini + fallback
  services/       skills (auto-route), file analyzer, memory, prompting, rate limit
static/            dashboard (index.html, app.js, style.css)
skills/            skill packs   prompts/   system prompt   tests/
```

Lưu ý: AI có thể sai — hãy kiểm tra kết quả quan trọng. Không tải lên khoá/mật khẩu thật.
