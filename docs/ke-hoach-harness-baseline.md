# Kế hoạch triển khai Harness Baseline – Track 2 (The Builder)

> Ngày lập: 22/12/2026
> Nguồn đầu vào: starter kit `vnptai-track2-kit-public-100`, tài liệu `VNPT-AI-Hackathon-2026_LLM-API-Integration_v1.0.pdf`, thể lệ Track 2 (`docs/track-2-the-builder.md`).

---

## 1. Mục tiêu & phạm vi

- Xây dựng **harness baseline** dạng lớp kế thừa `BaseAgent` của Harbor, điều khiển 3 model VNPT AI (V Flash, V Swift, V Pro) hoàn thành nhiệm vụ trong container của task (CLI, đọc/ghi file, xử lý ảnh/PDF, web app, mail, GUI desktop).
- Chạy được bằng `track2 run` trên 6 task ví dụ (có bộ chấm) và `track2 batch run` trên 100 task public.
- Tuân thủ tuyệt đối thể lệ: chỉ dùng gateway BTC + 3 model được cấp, không mạng ngoài, không sửa task/config chuẩn, không đọc/can thiệp grader, không hardcode lời giải.
- Tối ưu theo tiêu chí vòng 2: **Chính xác 70% – Ổn định 20% (đúng cả 3 lượt) – Tiết kiệm token 10%**.

Ngoài phạm vi baseline: tối ưu chuyên sâu từng template, multi-agent, fine-tune, hạ tầng ngoài Docker/WSL.

---

## 2. Đầu vào đã khảo sát

### 2.1. Kit & CLI

- Kit: `data-and-API-instructions/vnptai-track2-kit-public-100/kit/` (release `public-100`, schema task 1.4, `track2.json`: `api_format=openai_chat_completions`, `environment=docker`).
- Cài đặt: Python ≥ 3.12, `pip install .` trong thư mục kit → cài `track2` + `harbor==0.27.0`.
- `.env.team` ở gốc kit (BTC gửi riêng): `VNPTAI_API_KEY`, `VNPTAI_BASE_URL`, `VNPTAI_MODELS` (3 model cách nhau dấu phẩy).
- Lệnh: `track2 doctor`, `track2 run -p <task> --agent-import-path <module>:<Lớp>`, `track2 batch run --batch-id b0001 --agent-import-path ... -n 4`, `track2 batch resume b0001`, `track2 submit pack b0001`.
- `track2` kiểm checksum từng task (`CHECKSUMS.json`), xóa file rác trong `tasks/`, pin mtime theo nội dung (`mtime.py`). Task bị sửa → dừng; `task_checksum` lệch → 0 điểm.
- Gói nộp `batch_<id>.zip` ≤ **200 MB**, manifest sha256; từ chối đóng gói nếu phát hiện API key trong job, task có >1 lượt, vượt dung lượng.
- Không sửa `track2.json`, `tasks/`, `RELEASE`, `CHECKSUMS.json`, `IMAGES.txt`; **không sửa thư mục job sau khi chạy**.
- Lỗi hạ tầng phía gateway được Harbor tự retry tối đa 2 lần nếu harness để nổi lên đúng tên lớp: `ServiceUnavailableError`, `InternalServerError`, `APIConnectionError`, `RateLimitError`. Lượt hết giờ hoặc lỗi harness **không** được retry.

### 2.2. Gateway LLM API

- Endpoint OpenAI Chat Completions: `https://api.genai.vnpt.vn/llm/v1/chat/completions`; xác thực `Authorization: Bearer <VNPTAI_API_KEY>`; `stream=false`; một tin nhắn `system` duy nhất ở đầu.
- 3 model (cả 3 đều nhận **ảnh** và **gọi công cụ**, suy luận mặc định tắt):

| Model | Tên `model` | Phù hợp | Ngữ cảnh | Suy luận |
| --- | --- | --- | --- | --- |
| V Flash | `vnptai-hackathon-2026/v-flash` | Lập trình, tác vụ đơn giản | 128K | Bật/tắt qua `chat_template_kwargs.enable_thinking` |
| V Swift | `vnptai-hackathon-2026/v-swift` | Phần lớn tác vụ | 64K | Bật/tắt qua `chat_template_kwargs.enable_thinking` |
| V Pro | `vnptai-hackathon-2026/v-pro` | Tác vụ phức tạp, chuỗi thao tác dài | 64K | `reasoning_effort`: `low` / `medium` / `xhigh` (bỏ trống = tắt; không hỗ trợ `minimal`, `high`, `max`) |

- Tham số tham khảo: khi tắt suy luận `temperature=0.7`, `top_p=0.8`; khi bật `temperature=1.0`, `top_p=0.95`; bật suy luận nên đặt `max_tokens ≥ 8192` (phần suy luận tính vào `max_tokens`). `response_format` hỗ trợ `json_object` / `json_schema`. `parallel_tool_calls` mặc định `true`.
- Giới hạn ngữ cảnh tính trên **toàn bộ** messages + ảnh + khai báo tools + reasoning + câu trả lời → phải chủ động rút gọn lịch sử.
- Ảnh: base64 trong `image_url` của tin nhắn user/tool; ~**1 token / 1.024 điểm ảnh** (1280×720 ≈ 900 token; 1920×1080 ≈ 2.000 token); nên crop/giảm kích thước.
- Tool calling: giữ nguyên assistant message có `tool_calls`; mỗi `tool_call_id` phải có đúng một tin nhắn `tool`; `arguments` có thể sai JSON; ở chế độ `auto` model (nhất là V Flash) có thể trả lệnh bằng văn bản → dùng `tool_choice="required"` khi bắt buộc.
- Mã lỗi: `400` thiếu key/`bad_request` (vượt ngữ cảnh)/`invalid_request`; `400 IDG-00000418` sai key hoặc tên model (đọc `error.message`); `403 IDG-00000403`; `404`; `429` vượt quota/tốc độ (quota **150 triệu token/key**, dùng chung 3 model); `500` có thể do tham số sai → đọc `error.message` trước khi retry; `503` tạm thời.
- SDK `openai`: `AsyncOpenAI` là bắt buộc (các task chạy song song trong cùng tiến trình, gọi đồng bộ sẽ chặn task khác); đặt `timeout` + `max_retries` (ví dụ 120s/2 lần có thể kéo 6 phút/lời gọi → phải quản lý deadline 10 phút/task).
- Trong `run()`: `self.model_connection.resolved_base_url`, `self.model_connection.api_key`; danh sách model từ `os.environ["VNPTAI_MODELS"]`.

### 2.3. Bộ task

6 task ví dụ (có `tests/` + `solution/solve.sh`, chấm được trên máy) — mỗi họ 1 task:
`d1.tra-cuu-doanh-so.s0001`, `d2.tra-nhieu-ma.s0004`, `d3.chuyen-du-lieu-cu.s0004`, `d4.tong-tien-hoa-don.s0008`, `d5.xep-lich-phong-van.s0001`, `d6.huy-doi-don.s0002`.
Lưu ý: **không có example GUI** → task GUI chỉ chạy thử public (không tự chấm được).

100 task public: d1: 17, d2: 17, d3: 17, d4: 16, d5: 16, d6: 17; tất cả `[agent] timeout_sec = 600.0`; verifier chạy container riêng, `network_mode="no-network"`.

| Thống kê | Giá trị |
| --- | --- |
| Mạng cho phép | 50 task chỉ apt/pypi; 23 + `shop.local`; 11 + `gui.local`; 9 + `shop.local` + `mail.local`; 4 + `erp.local`; 3 + `mail.local` |
| Image nền | `env-base` 100; `biz-app` 50; `gui-desktop` 11; `gui-service` 12 |
| Artifact `/app/output` | 92 task |
| Artifact DB diff | `/out/db_diff.jsonl`: shop 32, biz 11, gui 10, erp 4, mail 3 (collect theo service) |
| Artifact GUI | `/out/action_log.jsonl` 11 task; `/out/gui_diff.jsonl` 2 task |
| Kiểm tra file gốc | `/app/files` (30), `/app/chia_se` (7), `/app/logs` (4), `/app/backup` (3), `/app/config` (3), `/app/ho_so` (3)... |
| Task GUI (`gui.local:8000`) | 11 task: d1 phiếu chi GUI (3), d5 cập nhật KH/chọn NCC (4), d6 duyệt nghỉ/công nợ (4) |

- Web app tasks: cookie phiên ở `/app/.session` (dạng `session=...`) cho `shop.local:8080` (/erp, đơn hàng, hộp thư...); `erp.local:8080`; `mail.local`...
- GUI tasks: `Authorization: Bearer <token>` (token ở `/app/.gui_token`); `GET http://gui.local:8000/v1/screenshot` → PNG 1280×720; `POST http://gui.local:8000/v1/action` → JSON thao tác (`click`, `double_click`, `drag`, `type`, `key`, `scroll`, `wait`). Backend app nằm ở mạng `backend` riêng, main container chỉ tới được `gui.local` → bắt buộc thao tác qua ảnh chụp + action.
- Grader dùng `btc_checks` (verifier base): `Grader`, `load_diff`, `load_json`, `norm_text`, `parse_vnd`, `match_records`...; nhiều task có **gate** (vd không sửa dữ liệu ngoài phạm vi, file gốc nguyên vẹn, lịch không chồng) — vi phạm gate có thể kéo điểm về 0 dù phần chính đúng.

### 2.4. Hiện trạng máy phát triển (22/12)

- Windows host, Python 3.14.3; **WSL2 Ubuntu đã cài nhưng đang Stopped**; `docker`/`docker compose`/`docker buildx` chưa có trên PATH Windows; `harbor` chưa cài; kit chưa tạo `.venv`/`.env.team`.
- Repo git: `data-and-API-instructions/` và `docs/` đang untracked.
- Khóa API đội và base URL chưa có trong kit (lấy từ portal BTC).

---

## 3. Ràng buộc thiết kế quan trọng

1. **Chỉ 3 model qua gateway BTC**, dùng `AsyncOpenAI` với `self.model_connection` + `VNPTAI_MODELS`; không gọi mạng ngoài gateway từ host; trong container chỉ dùng mạng nội bộ task.
2. **Quyền truy cập container hạn chế**: chỉ `environment.exec`, `environment.upload_file`, `environment.download_file`; log ghi vào `self.logs_dir`; không đọc file dữ liệu task trên host; không gọi `docker` từ harness.
3. **`trajectory.json` bắt buộc** trong `self.logs_dir`, ghi sau mỗi bước: nội dung model trả lời + `response.id`; thiếu file → lượt không hợp lệ.
4. **600 giây/task** gồm cả thời gian gọi model, retry, chờ lệnh; 10 phút là trần cứng.
5. **Ngữ cảnh 64K (Swift/Pro), 128K (Flash)** tính cả ảnh, tools, reasoning.
6. **Kích thước ZIP ≤ 200 MB** và **không được sửa thư mục job sau khi chạy** → harness phải giữ log/trajectory nhỏ ngay trong lúc chạy (không lưu ảnh/base64/nguyên văn output lớn).
7. **Không hardcode lời giải theo task/template**; chỉ chiến lược tổng quát, dùng chung cho mọi task.
8. **Không chạm** `tasks/`, `track2.json`, `CHECKSUMS.json`; `.env.team` không vào git/log/ảnh; không đưa key vào mã nguồn.

---

## 4. Kiến trúc harness baseline

### 4.1. Sơ đồ luồng

```
track2 batch run
  └─ Harbor (async, nhiều trial song song)
       └─ BaselineAgent.run(instruction, environment, context)
            ├─ 1. Khởi tạo: AsyncOpenAI, map model, deadline, TrajectoryWriter
            ├─ 2. Recon không tốn LLM: ls /app, /app/files, /app/output; phát hiện .gui_token
            ├─ 3. Vòng lặp LLM ↔ tool (tối đa MAX_STEPS, trong ngân sách thời gian)
            │      ├─ định tuyến model theo bước/ngữ cảnh/trạng thái
            │      ├─ gọi Chat Completions (tools + tool_choice)
            │      ├─ ghi trajectory.json (response.id + content)
            │      ├─ thực thi tool trong container, cắt ngắn kết quả
            │      └─ cập nhật context (prune/summarize ảnh cũ, output cũ)
            ├─ 4. finish: kiểm tra đầu ra (tồn tại, JSON/CSV/XLSX hợp lệ...)
            │      └─ chưa đạt → trả lỗi kiểm tra cho model sửa tiếp
            └─ 5. finally: flush trajectory + metrics.json; xử lý lỗi gateway đúng loại
```

### 4.2. Vị trí mã nguồn & cách chạy

- Đặt package tại repo: `VNPT-AI-QTECH/harness/`; không đặt vào `tasks/`.
- `track2` tự thêm thư mục hiện tại (kit root) vào đầu `PYTHONPATH` và giữ nguyên phần `PYTHONPATH` có sẵn → chạy từ kit root với `PYTHONPATH` trỏ về repo root:
  - WSL: `export PYTHONPATH="/mnt/c/Coding Space/Projects/VNPT-AI-QTECH"` rồi `track2 run -p tasks/examples/<task> --agent-import-path harness.agent:BaselineAgent`.
  - Phương án dự phòng: copy/junction package `harness` vào kit root nếu import không resolve (vẫn không đụng `tasks/`, `track2.json`).
- Cài kit (trong WSL): `python3 -m venv .venv && . .venv/bin/activate && pip install .` (ưu tiên Python 3.12; tránh 3.14 vì rủi ro tương thích phụ thuộc của `harbor==0.27.0`).
- Thêm `.gitignore` cho kit/repo: `.env.team`, `.venv/`, `jobs/`, `batch_*.zip`, `__pycache__/`, `.DS_Store`.

### 4.3. Hợp đồng với Harbor (xác minh ở Phase 1)

- Kế thừa `BaseAgent`; khai báo:
  ```python
  from harbor.agents.base import AgentCapabilities, BaseAgent
  from harbor.agents.terminus_2.terminus_2 import Terminus2

  class BaselineAgent(BaseAgent):
      MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
      capabilities = AgentCapabilities(base_url=True)
  ```
- Viết `async def run(self, instruction, environment, context)`; kiểm tra thêm `setup()` (Harbor 0.27 gọi trước `run`), `self.logs_dir`, `self.model_connection`, signature chính xác của `environment.exec/upload_file/download_file` và cấu trúc `result.json` sau khi cài Harbor.
- Chỉ dùng API container của Harbor cho thao tác task; đọc mã nguồn `harbor` đã cài để xác nhận (không đọc dữ liệu task ngoài container).

### 4.4. Model client & định tuyến model

- Một `AsyncOpenAI(base_url=self.model_connection.resolved_base_url, api_key=self.model_connection.api_key, timeout=..., max_retries=...)` cho mỗi trial; map tên model theo hậu tố (`v-flash`, `v-swift`, `v-pro`) từ `os.environ["VNPTAI_MODELS"]` (tên đầu tiên là mặc định của Harbor).
- Baseline định tuyến đơn giản, có thể đo/tinh chỉnh:
  - **V Swift** (mặc định, không suy luận): đa số bước agent (đọc file, chạy lệnh, sửa bài, web, GUI).
  - **V Flash**: bước đơn giản/khối lượng lớn, khi ngữ cảnh dài (> ~40K token) để tận dụng 128K, hoặc khi cần tốc độ/tiết kiệm token; có thể bật suy luận cho trích xuất khó.
  - **V Pro** (`reasoning_effort="medium"`): lập kế hoạch đầu bài cho dạng phức tạp (d5/d6) và cứu hộ khi bế tắc (≥2 bước lỗi liên tiếp/lặp hành động); không dùng cho mọi bước.
- Tham số baseline (tinh chỉnh sau khi đo):
  - Không suy luận: `temperature=0.7`, `top_p=0.8`, `max_tokens=2048` (bước thường), `stream=False`.
  - Bật suy luận: `extra_body={"chat_template_kwargs": {"enable_thinking": True}}` (Flash/Swift) hoặc `reasoning_effort` (Pro), `max_tokens=8192`, `temperature=1.0`, `top_p=0.95`.
  - `parallel_tool_calls=False` ở baseline để kiểm soát tuần tự & ổn định; đo lại chi phí/thời gian sau.
- Độ ổn định (20% điểm): prompt + quy trình cố định, hạn chế dao động (thử hạ `temperature` ~0.2–0.4 cho bước không suy luận và so sánh chất lượng), không dùng song song không cần thiết, luôn chạy bước kiểm tra cuối.

### 4.5. Bộ công cụ (JSON schema gọn, mô tả ngắn để tiết kiệm token)

| Tool | Chức năng | Ghi chú |
| --- | --- | --- |
| `run_shell` | Chạy lệnh bash/python trong container (`/app`) | `timeout` cắt theo deadline còn lại; cắt output (head+tail, ~4–8KB); trả exit code |
| `read_file` | Đọc đoạn văn bản file (offset/limit hoặc tối đa N bytes) | Không dump file lớn; hướng dẫn model dùng script cho dữ liệu lớn |
| `write_file` | Ghi file UTF-8 (tạo thư mục cha nếu cần) | Ghi nội dung qua base64/upload để tránh lỗi quote/ký tự Việt |
| `view_image` | Xem ảnh hoặc trang PDF (render PNG bằng PyMuPDF), hỗ trợ `crop=[x1,y1,x2,y2]`, `max_side` | Trả image block cho model; crop vùng cần đọc; giới hạn kích thước để tiết kiệm token |
| `gui_screenshot` | GET `/v1/screenshot` kèm Bearer token, trả ảnh PNG | Chỉ bật khi phát hiện GUI; dùng ảnh tạm, **không lưu vào logs_dir** |
| `gui_action` | POST `/v1/action` JSON (`click`, `double_click`, `drag`, `type`, `key`, `scroll`, `wait`) | Schema chính xác xác minh ở Phase 4; thực hiện từng thao tác rồi chụp lại khi cần |
| `finish` | Khai báo hoàn thành + tóm tắt | Bắt buộc gọi để kết thúc; kích hoạt finish gate |

- `list_dir` và đọc file nhỏ có thể dùng `run_shell` để giảm token khai báo tool; thêm tool riêng nếu tỷ lệ lỗi quote cao.
- Luôn kiểm tra/parse `arguments` trước khi thực thi; JSON lỗi → trả lỗi cho model sửa, không crash.
- Không phụ thuộc gói cài thêm nếu có sẵn trong `env-base`; nếu cần `pip install` (mạng pypi được phép) phải giới hạn thời gian và tránh lặp lại.

### 4.6. Vòng lặp agent & quản lý thời gian

- Ngân sách thời gian: tổng 600s/task; agent tự đặt `deadline = start + ~540s`, chừa biên cho dọn dẹp/ghi trajectory.
- `MAX_STEPS` baseline: 25–35 bước; trước mỗi lời gọi kiểm tra thời gian còn lại; khi còn < ~60s → dừng gọi model, chạy finalize, đảm bảo trajectory hợp lệ.
- Mỗi lệnh shell: timeout ≤ `min(60s, thời gian còn lại − biên)`; không để 1 lệnh treo chiếm hết task.
- Chiến lược chung trong system prompt (không gắn cứng task):
  1. Phân tích kỹ yêu cầu & định dạng đầu ra (đường dẫn, khóa JSON, kiểu số, ngày, làm tròn, thứ tự, mảng rỗng).
  2. Khảo sát dữ liệu nguồn (`/app/files`, dữ liệu app, hộp thư, GUI) và quy chế/PDF/ảnh đính kèm; ghi chú quy tắc quan trọng.
  3. Thực hiện bằng script trong container; ưu tiên kiểm chứng chéo (tính lại tổng, đối chiếu số dòng, soát ngoại lệ).
  4. Với web app: đọc trạng thái trước → thao tác đúng phạm vi → đọc lại trạng thái sau → chỉ làm các thay đổi được yêu cầu (tránh vi phạm gate db_diff).
  5. Với GUI: chụp màn hình → xác định mục tiêu → một thao tác → chờ ổn định → chụp lại kiểm chứng; không thao tác ngoài phạm vi (phòng ban/đối tượng khác).
  6. Luôn ghi đủ file báo cáo `/app/output/...`; chạy kiểm tra định dạng trước khi `finish`.
- `tool_choice="required"` khi cần ép model hành động; nếu model trả text không có tool_calls khi chưa `finish`, gửi nhắc ngắn + ép gọi tool.
- Với V Pro: chỉ gọi 1 lần lập kế hoạch đầu bài (nếu dùng) và đưa kết quả vào context dưới dạng ghi chú ngắn, không giữ toàn bộ reasoning.

### 4.7. Quản lý ngữ cảnh & token

- Ước lượng token bảo thủ (văn bản tiếng Việt ~ chars/2–2.5; ảnh theo pixels/1024; tools cố định).
- Ngưỡng cảnh báo: ~35K token cho Swift/Pro (64K), ~80K cho Flash (128K) → kích hoạt nén:
  - Giữ system + instruction + ghi chú/plan; giữ đầy đủ K bước gần nhất (vd K=6–8).
  - Thay kết quả tool cũ bằng dòng tóm tắt ngắn (giữ cặp `assistant(tool_calls)` ↔ `tool(tool_call_id)` hợp lệ).
  - Ảnh cũ: thay bằng placeholder văn bản; chỉ giữ tối đa 1–2 ảnh gần nhất (đặc biệt với GUI).
  - Nếu vẫn vượt: chuyển sang V Flash (128K) hoặc tóm tắt bằng một lời gọi V Flash không suy luận; ghi chú vào `/app/notes.md` để model đọc lại khi cần.
- Cắt output tool: giữ head + tail, tổng ≤ ~4–8KB/lần; không trả toàn bộ log/bảng lớn; hướng dẫn model ghi kết quả trung gian ra file trong container rồi xử lý bằng code.
- Ghi `metrics.json`: số lời gọi, token theo model (từ `usage`), số bước, thời gian, kết quả finish gate — để đo và tối ưu token.

### 4.8. Trajectory & log

- Ghi `self.logs_dir / "trajectory.json"` **sau mỗi bước model** (atomic write) với cấu trúc tối thiểu:
  - `entries`: `step`, `timestamp`, `model`, `response_id`, `content`, `finish_reason`, `tool_calls` (tên + arguments rút gọn), `usage`.
  - Không ghi ảnh base64, không ghi toàn bộ stdout tool, không ghi API key; `reasoning_content` chỉ lưu độ dài/hash hoặc lược bỏ để tiết kiệm dung lượng.
- Giữ `metrics.json` và (nếu cần) `agent.log` ngắn gọn trong `logs_dir`; đảm bảo tổng job nhỏ (mục tiêu < ~1–2MB/trial, ZIP 100 trial ≪ 200MB).
- Ảnh tạm (screenshot/ảnh crop) tạo trong container hoặc file tạm trong `logs_dir` rồi **xóa ngay trong cùng bước**; không để lại ảnh nào trong job.
- Khi kết thúc bình thường hay lỗi đều phải flush trajectory; không sửa job sau khi trial kết thúc.

### 4.9. Xử lý lỗi & độ ổn định

- Client `AsyncOpenAI` timeout ngắn (vd 60–90s) + tự quản lý retry theo deadline:
  - `429`/`5xx`/lỗi kết nối: backoff ngắn rồi thử lại (tối đa 1–2 lần) nếu còn thời gian; có thể giảm context hoặc chuyển model dự phòng (V Swift ↔ V Flash).
  - `400 bad_request` (vượt ngữ cảnh): nén context mạnh hơn / chuyển V Flash rồi thử lại.
  - `400 invalid_request`, `400/403/404` cấu hình: lỗi harness → log rõ, dừng an toàn (không vòng lặp vô ích).
  - `500`: đọc `error.message`; nếu do tham số thì sửa tham số, nếu không thì retry.
- Phân loại lỗi cuối cùng:
  - Lỗi hạ tầng gateway còn lại sau khi đã cố gắng: để nổi lên đúng loại SDK (`ServiceUnavailableError`, `InternalServerError`, `APIConnectionError`, `RateLimitError`) để Harbor/track2 retry lượt.
  - Lỗi harness khác: bắt trong `run()`, ghi log (không chứa key), cố gắng finalize (flush trajectory, kiểm tra output hiện có) thay vì crash im lặng.
- Kiểm tra Phase 1: Harbor so khớp `--retry-include` theo tên lớp hay theo kế thừa (vd `APITimeoutError` là lớp con của `APIConnectionError`); nếu không được retry thì chuyển thành ngoại lệ đúng loại hoặc xử lý trọn trong harness.
- Không dùng trạng thái dùng chung giữa các trial (chạy `-n 4` song song): không biến toàn cục mutable, không file tạm trùng tên trên host, không cache kết quả giữa task.

### 4.10. Finish gate (kiểm tra trước khi kết thúc)

- Khi model gọi `finish`, harness chạy kiểm tra tất định trong container:
  - Có file trong `/app/output` (nếu đề bài yêu cầu) và không rỗng; mọi file `.json` trong `/app/output` parse hợp lệ; file `.csv` có header; `.xlsx` mở được bằng openpyxl; file báo cáo đúng tên nêu trong đề (nếu trích xuất được đường dẫn `/app/output/...` từ instruction).
  - Nếu đề nêu "Không sửa/xóa tệp trong `/app/files/`" → so sánh hash snapshot ban đầu với hiện tại, báo lỗi nếu khác.
  - Không tự bịa nội dung; chỉ trả danh sách lỗi kiểm tra cho model sửa tiếp.
- Nếu kiểm tra đạt → kết thúc; nếu không đạt → trả kết quả tool lỗi và tiếp tục vòng lặp (trong ngân sách bước/thời gian).
- Luôn ưu tiên để lại output đã ghi hơn là tiếp tục thao tác mạo hiểm khi gần hết giờ.

### 4.11. Chiến lược GUI (11 task public, không có example chấm sẵn)

- Phát hiện GUI qua `/app/.gui_token`; đọc token 1 lần trong container (không log token).
- Chu trình: `gui_screenshot` (PNG 1280×720) → model quyết định → `gui_action` → `wait` ngắn → chụp lại khi cần xác nhận.
- Token ảnh: ~900 token/ảnh → chỉ giữ 1–2 ảnh mới nhất trong context; với vùng chữ nhỏ/nhiều dòng dùng `view_image crop`/zoom từ ảnh chụp đã lưu tạm trong container (không tải lại nhiều lần).
- Thận trọng phạm vi: đề GUI thường yêu cầu chỉ xử lý một phòng ban/loại đơn; kiểm tra kỹ bộ lọc/tiêu đề trước khi click; tránh click nhầm gây thay đổi ngoài phạm vi (verifier có db_diff/action_log).
- Luôn ghi `answer.json` theo yêu cầu sau khi hoàn tất thao tác; kiểm tra lại danh sách đã xử lý trên màn hình.
- Phase 4 sẽ xác minh schema JSON thực tế của `/v1/action` (tọa độ, `type`, `key`, `scroll`, `drag`, `wait`) bằng thực nghiệm trên task public; wrapper `gui_action` chuẩn hóa & validate trước khi gửi.

---

## 5. Chiến lược theo nhóm nhiệm vụ

| Nhóm | SL | Dạng tiêu biểu | Kỹ thuật chính | Rủi ro cần kiểm soát |
| --- | --- | --- | --- | --- |
| d1 | 17 | Cập nhật giá hàng loạt, điều chỉnh tồn kho, nhập kho theo giao hàng, duyệt phiếu chi (3 task GUI) | Đọc quy chế PDF; HTTP + cookie `/app/.session` hoặc GUI; đọc trạng thái trước/sau; chỉ sửa đúng bản ghi | Áp sai quy tắc giá, sửa ngoài phạm vi (gate db_diff), nhầm mã hàng NCC vs mã cửa hàng |
| d2 | 17 | Bảng lương, công theo tháng, điền giá trị, duyệt chi quỹ/nghỉ phép/thanh toán NCC, max theo nhóm, tách thành dòng | openpyxl/pandas; đọc quy chế; ghi xlsx đúng cột, giá trị số nguyên, làm tròn; giữ file gốc | Làm tròn sai, thiếu giá trị cache của công thức, sai thứ tự/tiêu đề cột, bỏ sót phụ lục |
| d3 | 17 | Dọn thư mục trùng, khôi phục sao lưu, phân tích nhật ký (kể cả `.gz`, UTC+7), rà soát dữ liệu cá nhân, sửa cấu hình | Script Python/shell xử lý luồng dữ liệu lớn; gzip, encoding, timezone; đọc bảng/ảnh đính kèm; ghi JSON báo cáo | Sai múi giờ, bỏ sót file xoay vòng/nén, quy tắc phụ lục ghi đè, vô tình sửa `/app/logs`/`/app/files` |
| d4 | 16 | Hóa đơn viết tay → CSV, tìm/tổng hợp hóa đơn, đối chiếu nhập kho, trích công văn/hợp đồng/báo cáo | Trích text PDF (PyMuPDF/pdfplumber) hoặc render trang + vision; crop ảnh; quy tắc "chữ thắng số", giữ số 0 đầu, dedupe theo số phiếu; kiểm tra chéo tổng | Đọc sai chữ viết tay/bảng ảnh, trùng ảnh cùng phiếu, sai định dạng ngày dd/mm/yyyy, tốn token ảnh lớn |
| d5 | 16 | Đơn hàng B2B qua mail + bảng giá + cập nhật mới nhất, chọn NCC (GUI), cập nhật KH (GUI), đối chiếu ba bên, hồ sơ dự thầu, bảo hành | Bài toán đa nguồn: mail (web hoặc GUI) + file + quy chế; thông báo mới nhất ghi đè; tạo đơn/trả lời mail đúng `In-Reply-To`, dòng tổng tiền; answer.json | Chọn nhầm bản ghi cũ/mới, bỏ mặt hàng ngừng bán, sai định dạng thư trả lời, tạo thao tác thừa |
| d6 | 17 | Áp mã giảm giá, cộng tác phí, duyệt nghỉ phép (GUI), hạn mức công nợ (GUI), hoàn tiền | Đọc quy chế + dữ liệu; quyết định duyệt/từ chối kèm mã lý do; cập nhật trạng thái/đơn trực tiếp hoặc qua GUI; answer.json | Sai mã lý do, sai thứ tự ưu tiên/ngoại lệ quy chế, click nhầm GUI, thiếu báo cáo |

---

## 6. Cấu trúc thư mục dự kiến

```
VNPT-AI-QTECH/
├── docs/
│   ├── track-2-the-builder.md
│   └── ke-hoach-harness-baseline.md
├── harness/
│   ├── __init__.py
│   ├── agent.py        # BaselineAgent(BaseAgent): setup/run, vòng lặp, finish gate
│   ├── llm.py          # AsyncOpenAI, map model, tham số, retry/deadline, usage
│   ├── context.py      # dựng messages, prune/summarize, placeholder ảnh cũ
│   ├── tools.py        # schema + dispatcher: run_shell/read_file/write_file/view_image/gui_*/finish
│   ├── prompts.py      # system prompt, checklist chung, nudge
│   ├── trajectory.py   # ghi trajectory.json + metrics.json an toàn
│   ├── gui.py          # lấy token, screenshot, action, settle
│   └── config.py       # ngưỡng bước/thời gian/token, tên model
├── scripts/
│   ├── eval_examples.py  # chạy 6 example, tổng hợp reward/token/thời gian/lỗi
│   └── summary_batch.py  # đọc jobs/<batch_id>/*/result.json + metrics
└── tests/                # unit test dispatcher/context (không gọi mạng)
```

- Không đưa thư mục `tasks/`, `.env.team`, `jobs/`, hay bộ chấm vào mã nguồn harness.
- Không lưu trạng thái học từng task; mọi cải tiến được thể hiện bằng prompt/quy trình tổng quát + tham số cấu hình.

---

## 7. Lộ trình triển khai & mốc thời gian

Thời hạn thực tế: mở 22/12; chốt vòng 1/nộp bài 30/12; BTC nhận Docker 31/12; private test 01/01/2027; công bố 04/01/2027; chung kết 07/01/2027. Vòng 2 lấy **bài nộp cuối cùng**, bằng điểm thì nộp sớm hơn xếp trên → mục tiêu đóng băng sớm.

| Giai đoạn | Thời gian | Việc chính | Đầu ra kiểm được |
| --- | --- | --- | --- |
| **P0 – Môi trường** | 22–23/12 | Bật WSL2 Ubuntu; cài Docker Engine + compose + buildx (hoặc Docker Desktop tích hợp WSL) với ≥30GB đĩa, ≥8GB RAM; tạo venv Python 3.12 trong kit, `pip install .`; tạo `.env.team` (khi có key); `track2 doctor`; chạy `oracle` và `terminus-2` trên 1 example; inspect API `harbor==0.27.0` + package có sẵn trong `env-base`; thêm `.gitignore` | `track2 doctor` toàn OK; oracle đạt 1.0; ghi chú contract Harbor & tool container |
| **P1 – Khung harness** | 23–24/12 | Package `harness`; `BaselineAgent` hợp lệ; AsyncOpenAI + map model; trajectory writer; finish gate tối giản; chạy thử 1 example | `track2 run ... --agent-import-path harness.agent:BaselineAgent` chạy xong, có `trajectory.json` hợp lệ, không lộ key |
| **P2 – Vòng lặp file/ảnh/web cơ bản** | 24–26/12 | Toolset đầy đủ (trừ GUI), prompt/checklist, nén context, deadline, xử lý lỗi; tinh chỉnh trên example d1–d4 | 4/6 example đạt 1.0 (d1 tra cứu web, d2 xlsx, d3 file, d4 hóa đơn) |
| **P3 – Đa nguồn & quy chế** | 26–27/12 | Hoàn thiện luồng mail/shop/erp, tạo đơn/trả lời thư, báo cáo JSON; xử lý gate db_diff/file gốc; chạy example d5, d6 | 6/6 example đạt 1.0; lặp 3 lượt ổn định |
| **P4 – GUI** | 27–28/12 | Xác minh schema `/v1/screenshot` + `/v1/action`; tool GUI; thử trên vài task public GUI (d5 cập nhật KH, d6 duyệt nghỉ); kiểm tra phạm vi & answer.json | Task GUI chạy hết vòng, thao tác đúng, không để lại ảnh trong job |
| **P5 – Đo & tối ưu** | 28–29/12 | Chạy 6 example × 3 lượt; đo token/thời gian/lỗi; tối ưu định tuyến model, prune, giới hạn output; chạy batch công khai đầu tiên `b0001` (-n 4) → pack → nộp; phân tích leaderboard & log, sửa lỗi; batch tiếp theo nếu cần | Ít nhất 1 batch đã nộp có phản hồi; báo cáo tỷ lệ đúng/token/thời gian |
| **P6 – Chốt vòng 1 & chuẩn bị vòng 2** | 29–30/12 | Viết báo cáo kỹ thuật ≤5 trang; đóng băng commit; chuẩn bị gói vòng 2 (Docker image, mã nguồn, tài liệu); nộp sớm (tie-break) | Gói nộp hợp lệ ≤200MB; tài liệu gửi trong 24h sau kết thúc vòng 1; gói vòng 2 sẵn sàng |
| **Chờ BTC** | 31/12–07/01 | 31/12 BTC nhận Docker; 01/01 private test; 04/01 công bố Top 3; 07/01 chung kết (pitching không tính điểm) | — |

Nguyên tắc dùng batch vòng 1: tối đa **5 lần/ngày** (giờ VN); mỗi batch một mã duy nhất (`b0001`, `b0002`...); không sửa job sau khi chạy; không chạy lại task trong cùng batch; batch lỗi giữa chừng thì `track2 batch resume`; bảng xếp hạng lấy batch điểm cao nhất.

---

## 8. Kế hoạch kiểm thử & đánh giá

### 8.1. Kiểm thử trên 6 task ví dụ (có grader)

- Chạy từng example bằng `track2 run`; đọc `reward.json`/`result.json` của trial để lấy điểm và thông điệp grader.
- Mốc chấp nhận: cả 6 example đạt **1.0**, lặp 3 lượt đều 1.0 (mô phỏng tiêu chí ổn định 20%).
- Bộ kiểm tra bổ sung ngoài điểm:
  - `trajectory.json` hợp lệ, có `response_id` + content mỗi bước.
  - Kích thước job/trial nhỏ (mục tiêu < 1–2MB/trial), không có ảnh/base64/key.
  - Thời gian: trung bình ≤ ~3–5 phút/task, không chạm timeout 600s.
  - Token: lấy từ `metrics.json`/`usage`; theo dõi trung vị, p95, tổng theo model.
- `scripts/eval_examples.py` tự chạy và lập bảng: task, reward, thời gian, bước, token, lỗi (nếu có).

### 8.2. Kiểm thử trên task public (không tự chấm được)

- Chạy mẫu đại diện từng template/nhóm bằng `track2 run -p tasks/public/<task> --agent-import-path ...`, kiểm tra thủ công đầu ra (file `/app/output`, trạng thái app/GUI qua ảnh chụp, log hành động).
- Đặc biệt chú ý các nhóm chưa có example: GUI (11 task), bảng công lương/danh sách, khôi phục sao lưu, dọn thư mục, rà soát dữ liệu cá nhân, sửa cấu hình, hóa đơn viết tay.
- Mỗi batch chính thức (tối đa 5/ngày) cho tín hiệu điểm thật trên 100 task; ưu tiên nộp sớm 1 batch để phát hiện vấn đề hệ thống (treo, timeout, lỗi môi trường) thay vì chỉ chạy local.

### 8.3. Phân tích lỗi & vòng cải tiến

- Phân loại lỗi: định dạng đầu ra, đọc sai quy chế, đọc sai ảnh/PDF, thao tác web sai, thao tác GUI sai, tràn ngữ cảnh, quá thời gian, lỗi gateway, vi phạm phạm vi (gate).
- Mỗi vòng chỉnh sửa phải chạy lại 6 example × 3 lượt trước khi nộp batch mới; ghi lại số liệu để chứng minh không hồi quy.

### 8.4. Chỉ tiêu nội bộ đề xuất (điều chỉnh theo kết quả thực tế)

- 6/6 example đạt 1.0, ổn định 3/3.
- Batch public: phấn đấu chính xác ≥ 85% trước khi đóng băng; không có trial lỗi hạ tầng/timeout hàng loạt.
- Token: trung bình ≤ ~100K token/task (p95 ≤ ~300K); tổng các batch + kiểm thử nằm gọn trong quota 150 triệu token.
- Thời gian: p95 ≤ ~7 phút/task; có batch dự phòng đã nộp trước 30/12.

---

## 9. Rủi ro & biện pháp

| Rủi ro | Ảnh hưởng | Biện pháp |
| --- | --- | --- |
| Chưa có Docker/WSL đang tắt, thiếu đĩa | Không chạy được task | P0 bật WSL2, cài Docker Engine + compose + buildx, kiểm tra ≥30GB trống, chạy `track2 doctor` trước |
| Chưa có `.env.team`/key | Không gọi được model | Lấy key trên portal BTC; không đưa key vào git/log; kiểm tra bằng `track2 doctor` |
| Harbor 0.27 API khác kỳ vọng | Agent không load/chạy | P1 đọc mã nguồn `harbor` đã cài; giữ skeleton tối thiểu; test bằng `track2 run` |
| Gateway chậm/lỗi 429/5xx/503 | Mất thời gian, 0 điểm | Timeout ngắn + tự retry trong deadline; chuyển model dự phòng; nổi đúng lớp lỗi hạ tầng để Harbor retry |
| Vượt ngữ cảnh 64K | Request 400 | Nén context định kỳ, cắt output, bỏ ảnh cũ, chuyển V Flash (128K) |
| Hết quota 150M token | 429, không chạy tiếp được | Theo dõi `usage`, giới hạn token/task, định tuyến V Swift/Flash là chính |
| Không hiểu schema `/v1/action` | 11 task GUI thất bại | Thử nghiệm sớm ở P4 trên task public; wrapper validate; giữ ảnh gần nhất để tự sửa thao tác |
| Vi phạm gate (sửa thừa dữ liệu/file gốc) | 0 điểm dù phần chính đúng | Snapshot/kiểm tra file gốc; hướng dẫn đọc-trước-ghi-sau; chỉ sửa phạm vi yêu cầu; finish gate cảnh báo |
| ZIP > 200MB hoặc job có key | Bị từ chối đóng gói | Trajectory gọn, không lưu ảnh/base64; xóa file tạm trong lúc chạy; không log key; kiểm tra bằng `submit pack` |
| Sửa nhầm task/checksum | Batch 0 điểm/từ chối | Không sửa `tasks/`, `track2.json`; kiểm checksum trước khi chạy; không sửa job sau chạy |
| Hardcode vi phạm thể lệ | Bị loại | Chỉ dùng prompt/quy trình tổng quát; không bảng đáp án theo task/template |
| Python 3.14 thiếu tương thích phụ thuộc | Cài kit lỗi | Dùng Python 3.12 trong WSL venv |
| Chạy song song -n 4 lỗi trạng thái chung | Kết quả chập chờn | Agent không trạng thái toàn cục; file tạm theo trial/container; AsyncOpenAI thuần async |
| Quên tài liệu sau vòng 1 | Bị loại | Chuẩn bị báo cáo ≤5 trang sẵn từ P6, gửi ngay trong 24h sau khi vòng kết thúc |
| Nộp sát hạn, tie-break bất lợi | Xếp hạng thấp hơn | Đóng băng và nộp bản cuối sớm; giữ batch tốt nhất |

---

## 10. Checklist trước khi chạy batch/nộp bài

- [ ] `track2 doctor`: Harbor 0.27.0, Docker/compose/buildx chạy, đủ đĩa, đủ image, gateway nhận key, cả 3 model khả dụng.
- [ ] `tasks/`, `track2.json`, `RELEASE`, `CHECKSUMS.json`, `IMAGES.txt` nguyên vẹn; không có file rác không mong muốn.
- [ ] `.env.team` tồn tại cục bộ, đã `.gitignore`; không có key trong mã nguồn/log/job/ảnh.
- [ ] 6 example × 3 lượt đạt 1.0; không có lỗi quy trình/tràn ngữ cảnh/timeout.
- [ ] Task GUI đã được thử thực tế; action schema hoạt động; answer.json đúng.
- [ ] Mỗi trial có `trajectory.json` hợp lệ; `metrics.json` có usage/thời gian; job nhỏ, không chứa ảnh/base64.
- [ ] Batch id mới, đủ 100 task × 1 lượt, không sửa job sau khi chạy; `track2 submit pack` không cảnh báo/lỗi; ZIP ≤ 200MB.
- [ ] Đã nộp lên portal; lưu lại điểm, thông tin batch và batch id của bản tốt nhất.
- [ ] Báo cáo kỹ thuật ≤5 trang hoàn chỉnh; gói vòng 2 (Docker image + mã nguồn + tài liệu) nộp trước hạn.
- [ ] Không có hành vi bị loại: chỉ 3 model VNPT qua gateway, không mạng ngoài, không đọc/can thiệp grader, không hardcode lời giải, không đổi giới hạn/cấu hình chuẩn.

---

## 11. Câu hỏi mở cần xác nhận khi triển khai

1. **Key/gateway/model**: lấy `.env.team` từ portal BTC; xác nhận quota 150M token còn hiệu lực và tên model đúng.
2. **Contract Harbor 0.27.0**: signature chính xác của `BaseAgent.setup/run`, `self.logs_dir`, `BaseEnvironment.exec/upload_file/download_file`, cách Harbor đọc/kiểm tra `trajectory.json`, cách so khớp `--retry-include` (tên lớp hay kế thừa). Xác minh ngay sau khi `pip install .` trong WSL.
3. **`env-base` có sẵn gì**: Python packages (PyMuPDF, PyPDF, openpyxl, pandas, Pillow, requests, python-docx...), công cụ CLI (pdftotext, tesseract, libreoffice, curl, unzip). Nếu thiếu thì thêm vào prompt/chiến lược pip install có kiểm soát thời gian.
4. **Schema `/v1/action` của GUI**: dạng JSON cho `click`, `double_click`, `drag`, `type`, `key`, `scroll`, `wait`; thời gian ổn định sau thao tác; đơn vị scroll; cú pháp `key` (vd `ENTER`, `CTRL+A`). Xác minh ở P4.
5. **Định dạng bài nộp vòng 2**: cấu trúc ZIP/image, entrypoint/cách BTC chạy harness, nơi tải tài liệu. Bổ sung vào kế hoạch khi BTC phát hành hướng dẫn.
6. **Vị trí đặt harness**: xác nhận `PYTHONPATH` từ repo root hoạt động với `--agent-import-path harness.agent:BaselineAgent`; nếu không, chuyển package vào kit root (không đụng thư mục cấm).
