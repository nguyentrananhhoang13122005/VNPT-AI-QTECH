# Đề xuất cải thiện Harness QTECH (Track 2 · VNPT AI Hackathon 2026)

> **Mục tiêu tài liệu:** Tổng hợp các hạng mục cải thiện cho hệ thống Harness trong `harness/`, sắp xếp theo đúng thứ tự thi đấu thực tế: **ưu tiên làm xong và đạt điểm cao ở Vòng 1 trước**, sau đó mới tối ưu các tiêu chí riêng của **Vòng 2**.
>
> **Làm rõ phạm vi áp dụng:** Phần lớn các kỹ thuật rút ra từ 10 tài liệu học tập và các công trình hội thảo uy tín (NeurIPS 2024, ICLR 2025, Stanford Terminal-Bench, Anthropic, LangChain) đều **áp dụng trực tiếp ngay cho Vòng 1** vì chúng đánh thẳng vào **Độ chính xác (100% điểm Vòng 1)** và chống rớt lượt khi chạy batch 100 bài. Các kỹ thuật tối ưu chuyên sâu cho **Hiệu quả token (10%)**, **Độ ổn định $\text{pass}^3$ (20%)** và **mở rộng/đóng gói Docker đề Private** được tách riêng ở Phần II (Vòng 2).

---

## 1. Bối cảnh & hiện trạng mã nguồn

Đối chiếu mã nguồn hiện tại trên nhánh `main` (commit `f1d454e`):
- [harness/agent.py](../harness/agent.py): Kế thừa `BaseAgent` của Harbor, khai báo đúng `MODEL_CONNECTION` và `AgentCapabilities(base_url=True)`, tắt stream, giới hạn deadline nội bộ 550s/600s, nổi lỗi hạ tầng để CLI tự retry.
- [harness/gateway.py](../harness/gateway.py): Khóa chặt 3 model VNPT AI, tắt redirect/proxy, có hàm `redact()` ẩn API key.
- [harness/context.py](../harness/context.py): Có sliding window theo nhóm hội thoại (14 nhóm / 41.000 ký tự thường; 6 nhóm / 19.000 ký tự gọn), tự động chỉ giữ 1 ảnh gần nhất.
- [harness/tools.py](../harness/tools.py) & [harness/workspace.py](../harness/workspace.py): Cô lập thao tác trong container, không mở Bash tự do, kiểm tra cấu trúc đầu ra qua [harness/contracts.py](../harness/contracts.py).
- [harness/trajectory.py](../harness/trajectory.py): Ghi `trajectory.json` (ATIF-v1.8) theo từng bước kèm `response_id`, thống kê token, và che bí mật/ảnh base64.

---

## 2. PHẦN I — Ưu tiên cho VÒNG 1 (Test the limit)

> **Luật chơi Vòng 1:**
> - **Tiêu chí duy nhất:** **100% Độ chính xác** trên 100 bài Public (mỗi bài 1 lượt trong cùng 1 batch). Chưa chấm độ ổn định 3/3 và chưa chấm hiệu quả token (nhưng vẫn phải giữ trong hạn mức **150 triệu token** chung của đội, ≤ 10 phút/bài, ZIP ≤ 200 MB).
> - **Điều kiện bắt buộc để không bị loại:** Nộp kết quả chạy đủ 100 bài bằng `track2 batch run` → `track2 submit pack` (tối đa 5 lần/ngày), và trong vòng **24 giờ sau khi kết thúc Vòng 1** phải nộp đầy đủ tài liệu gồm **Báo cáo kỹ thuật tối đa 5 trang**.

### 2.1. Điều kiện sống còn để chạy & qua cửa Vòng 1

#### A. Thông chốt hạ tầng Docker + kiểm chứng thực tế kênh GUI
- **Hiện trạng:** Máy đội chưa hoàn tất được 1 lượt chạy thật trong Docker (cần Linux x86_64 hoặc Windows với **WSL 3.0.5** theo [README kit](../data-and-API-instructions/vnptai-track2-kit-public-100/kit/README.md)). Đặc biệt, bộ 6 bài `examples` **không có bài GUI nào**, trong khi Vòng 1 có tới **23/100 bài GUI** (11 `http_gui` + 12 `x11`).
- **Việc cần làm ngay:**
  1. Thiết lập `.env.team`, chạy `track2 doctor` → 1 bài `oracle` (`d2.tra-nhieu-ma.s0004`) → 6 bài `examples` bằng `BaselineAgent`.
  2. Chạy thử đơn lẻ ít nhất **1 bài `http_gui` và 1 bài `x11`** từ bộ public (không nộp lẻ) để kiểm chứng thực tế: schema `/v1/action`, **khả năng gõ tiếng Việt có dấu** trên cả 2 giao diện (nếu lỗi dấu sẽ hỏng 8 bài D4 chỉ chấm form!), và kiểm chứng `install_excel` chạy thông trong container `allowlist`.
- **Nguồn đối chiếu:** [Rà soát tuân thủ QTECH](kiem-tra-tuan-thu.md); [Bản đồ 100 bài public](01-task-analysis.md); [Hướng dẫn vận hành](van-hanh.md).

#### B. Thêm Jitter cho cơ chế Retry lỗi 429 khi chạy batch 100 bài
- **Hiện trạng:** Hàm `rate_limit_delay()` trong [harness/agent.py](../harness/agent.py#L22-L33) đã đọc `Retry-After` và tính backoff `15 * 3**attempt`, nhưng **chưa có jitter**.
- **Tại sao cần ngay cho Vòng 1:** Khi chạy `track2 batch run -n 2` hoặc `-n 4` qua 100 bài liên tiếp, các worker gặp 429 cùng lúc sẽ ngủ đúng cùng số giây rồi gửi lại cùng một khoảnh khắc, gây 429 dây chuyền và làm rớt lượt trong batch.
- **Cải thiện:** Cộng thêm jitter ngẫu nhiên (ví dụ `random.uniform(0.5, 3.5)` giây) vào `rate_limit_delay()`, vẫn tôn trọng `deadline`.
- **Nguồn đối chiếu:** [Day 10 — §02 Ingestion: 429 Exponential Backoff + Jitter](https://vuongducthoai.github.io/AI-TEST/study/day10-data-pipeline-observability.html).

#### C. Chuẩn bị sẵn Báo cáo kỹ thuật (tối đa 5 trang)
- **Yêu cầu BTC:** Nộp đầy đủ tài liệu (gồm Báo cáo kỹ thuật ≤ 5 trang phục vụ kiểm tra khả năng tái lập từ Docker image và mã nguồn) trong vòng **24 giờ sau khi kết thúc Vòng 1**. Không nộp đúng hạn sẽ **tự động bị loại**.
- **Lưu ý:** Không tự nhét file báo cáo vào file ZIP do `track2 submit pack` tạo ra; kiểm tra kênh nộp báo cáo theo Instruction trên portal.

---

### 2.2. Các cải thiện trực tiếp đẩy **100% Độ chính xác** cho Vòng 1 *(từ bộ 10 tài liệu research)*

#### 1. Làm sạch HTML → Markdown/Text gọn trong công cụ `web` *(ăn thẳng 39/100 bài Web)*
- **Hiện trạng:** Trong [harness/workspace.py](../harness/workspace.py#L117), script `WEB` cắt cứng và in trực tiếp **20.000 byte HTML thô** (`data[:20000]`).
- **Tại sao làm giảm độ chính xác ở Vòng 1:** Trang web chứa nhiều `<script>`, `<style>`, CSS class, menu lặp lại nên rất dễ bị cắt cụt ở mốc 20.000 byte ngay trước phần bảng dữ liệu, tổng tiền hoặc nút phân trang — khiến agent **nhìn thiếu dữ liệu và tính sai**.
- **Cải thiện:** Khi phản hồi HTTP là `text/html` (không dùng `save`), dùng `html.parser` chuẩn của Python ngay trong container để bỏ `<script>`, `<style>`, `<svg>`, `<head>`, nén khoảng trắng thừa, chuyển về text/Markdown gọn nhưng **giữ nguyên cấu trúc bảng, liên kết (`href`) và thẻ `<form>`/`<input>`/`<select>`**. Vừa giúp agent đọc trọn trang, vừa giảm 30–50% token. Nếu cần HTML gốc, model vẫn dùng `save="/tmp/qtech/page.html"` rồi đọc bằng `work`.
- **Nguồn đối chiếu:** [Day 07 — §6 Format tối ưu cho LLM (Markdown vs HTML)](https://vuongducthoai.github.io/AI-TEST/study/day07-embedding-vector-store.html); [Day 09 — §2 Mẹo chuyền tin qua đường dẫn file](https://vuongducthoai.github.io/AI-TEST/study/day09-multi-agent-mcp-a2a.html).

#### 2. Bộ phát hiện & phá Doom Loop (Vòng lặp vô hạn) *(cứu 23 bài GUI & 39 bài Web)*
- **Hiện trạng:** Vòng `solve()` trong [harness/agent.py](../harness/agent.py#L106-L185) chỉ tăng `failures` khi tool trả `ok == False` (dừng khi `failures >= 5`). Nếu tool chạy thành công (`ok == True`) nhưng không tạo tiến triển — ví dụ click trượt tọa độ GUI làm màn hình đứng yên, hoặc GET lặp lại cùng 1 URL — `failures` bị reset về `0` và agent lặp tới hết giờ/hết bước.
- **Giải thích kỹ thuật:** Day 16 (§1 & §7) chỉ ra đây là lỗi cố hữu của ReAct: từ bên trong context (đặc biệt sau khi bị cắt bớt lịch sử cũ), bước lặp thứ N trông giống hệt bước thứ 1 nên model không tự biết mình đang kẹt. Chỉ lớp Middleware giữ trạng thái ngoài mới thấy được.
- **Cải thiện (leo thang 3 mức):**
  1. Lưu chữ ký `(tool_name, normalized_args)` và hash kết quả / hash ảnh chụp màn hình gần nhất.
  2. **Lặp lần 2** (hoặc 2 ảnh GUI liên tiếp giống hệt nhau sau click/type): chèn cảnh báo trực tiếp vào phản hồi tool yêu cầu đổi tọa độ, kiểm tra tiêu điểm/cuộn trang hoặc đổi chiến lược.
  3. **Lặp lần 3:** Chặn thực thi ở tầng tool (`ok=False`) để ép model chọn hành động khác; nếu vẫn kẹt thì nâng lên `v-pro` (thinking) ở lượt kế tiếp.
- **Nguồn đối chiếu:** [Day 16 — §1 Ba failure modes của ReAct & §7 Doom Loop](https://vuongducthoai.github.io/AI-TEST/study/day16-advanced-agent-architectures.html).

#### 3. Thêm 1 bước Critic / Verifier độc lập (tách context) trước khi `finish` *(tăng độ chính xác toàn bộ 100 bài)*
- **Hiện trạng:** Khi model gọi `finish(evidence=...)`, [harness/tools.py](../harness/tools.py) mới chỉ kiểm tra cấu trúc file ([harness/contracts.py](../harness/contracts.py)) và các điều kiện kỹ thuật cơ bản, còn tính đúng sai nghiệp vụ thì tin vào lời tự thuật của chính Actor.
- **Giải thích kỹ thuật:** Day 05 (§3) gọi đây là **Reasoning-level failure** (cấu trúc JSON/CSV đúng, tool chạy xanh, nhưng tính sai công thức, quên lọc ngoại lệ hoặc nhầm ngày chốt). Day 16 (§2 — Reflexion) và Day 09 (§3 — Self-Correction) chứng minh agent đơn lẻ rất khó tự bắt lỗi vì bị thuyết phục bởi lập luận trước đó (*correlated failure*).
- **Cải thiện:**
  - Sau khi `contracts.py` pass ở bước `finish`, gọi **1 lượt Verifier độc lập** (dùng `v-swift` hoặc `v-flash`, `temperature=0`, **tách hoàn toàn khỏi lịch sử chat của Actor**).
  - Đầu vào Verifier chỉ gồm: `instruction` gốc + tóm tắt đầu ra thực tế từ `/app/output` (hoặc trạng thái GET/ảnh cuối cùng).
  - Bắt buộc trả về JSON máy đọc được: `{"pass": bool, "missing_or_wrong": [...], "evidence": "..."}`. Nếu `pass == false`, từ chối `finish` để Actor sửa lại. **Chặn cứng tối đa 1–2 lần verify** để không lặp vô hạn và giữ quota.
- **Nguồn đối chiếu:** [Day 16 — §2 Reflexion & 4 nguyên tắc Evaluator prompt](https://vuongducthoai.github.io/AI-TEST/study/day16-advanced-agent-architectures.html) (Shinn et al., 2023); [Day 09 — §3 Worker kiểm chứng & §5 Self-Correction](https://vuongducthoai.github.io/AI-TEST/study/day09-multi-agent-mcp-a2a.html); [Day 05 — §3 Reasoning-level failure](https://vuongducthoai.github.io/AI-TEST/study/day05-thiet-ke-san-pham-ai.html).

#### 4. Chuẩn hóa tiếng Việt (Unicode NFC) & xử lý dữ liệu bẩn trong `work` *(ăn thẳng 38 bài File/Excel/PDF)*
- **Hiện trạng:** [harness/workspace.py](../harness/workspace.py) có sẵn `unicodedata` nhưng không có hàm tiện ích chuẩn hóa mặc định và prompt chưa nhắc chuẩn hóa NFC.
- **Tại sao quan trọng ở Vòng 1:** Nhiều bài D2, D3, D4, D5 phải nối mã/tên nhân viên, tên phòng ban, tên cửa hàng giữa các file Excel, CSV, PDF và Web. Nếu một nguồn dùng Unicode dựng sẵn (NFC) và nguồn kia dùng tổ hợp (NFD), so sánh `==` trong Python sẽ ra `False` dù nhìn trên màn hình giống hệt nhau.
- **Cải thiện:** Thêm helper nhỏ gọn trong `work` (ví dụ `norm(s)` chuẩn hóa `NFC` + `strip` + gộp khoảng trắng) và nhắc rõ 5 lỗi dữ liệu bẩn phổ biến (NULL/`N/A`/ô trống vs số `0`, lệch định dạng ngày `DD/MM/YYYY` vs `YYYY-MM-DD`, trùng khóa, encoding `utf-8-sig`).
- **Nguồn đối chiếu:** [Day 10 — §03 Transform: Năm kiểu data bẩn & Unicode NFC cho tiếng Việt](https://vuongducthoai.github.io/AI-TEST/study/day10-data-pipeline-observability.html).

#### 5. Tách `SYSTEM` theo `mode` + chống "Lost in the Middle" + phòng vệ Indirect Prompt Injection
- **Hiện trạng:** `SYSTEM` trong [harness/context.py](../harness/context.py#L5-L31) là một khối văn bản dài 25 dòng gom chung hướng dẫn của cả File, Excel, Web, GUI. Toàn bộ `instruction` + `notes` nằm ở đầu, sau đó là tới 14 nhóm lịch sử tool dài.
- **Cải thiện:**
  - Tách `SYSTEM` thành phần lõi + phần chuyên biệt theo `mode` (`files`, `web`, `http_gui`, `x11`) — giúp giảm nhiễu cho model và bớt token thừa ở mỗi bước.
  - Chống *Lost in the Middle* (Liu et al., TACL 2024): đặt quy tắc cốt lõi ở **đầu** và nhắc lại 2–3 ràng buộc quan trọng ở **cuối** ngữ cảnh (ưu tiên tài liệu/email có **ngày hiệu lực mới nhất** khi mâu thuẫn; không tự suy diễn điều kiện ngoài đề; kiểm tra đủ đầu ra trước khi `finish`).
  - Bọc dữ liệu đọc từ email/PDF/web bằng thẻ phân tách rõ ràng (dữ liệu nghiệp vụ, không phải chỉ thị) và thêm test case red-team (indirect injection, rò rỉ key/cookie) vào [tests/test_compliance.py](../tests/test_compliance.py).
- **Nguồn đối chiếu:** [Day 08 — §4 Lost in the Middle & Conflict Resolution](https://vuongducthoai.github.io/AI-TEST/study/day08-rag-pipeline.html); [Day 09 — §1 Context Bottleneck](https://vuongducthoai.github.io/AI-TEST/study/day09-multi-agent-mcp-a2a.html); [Day 11 — §04 Indirect Injection, §07 Defense in Depth & §09 Red Teaming](https://vuongducthoai.github.io/AI-TEST/study/day11-guardrails-ai-safety.html).

#### 6. Nâng cấp `note` thành Checklist có cấu trúc (Plan/State bền vững)
- **Hiện trạng:** Tool `note` trong [harness/tools.py](../harness/tools.py#L77-L80) nhận văn bản tự do ≤ 2.200 ký tự, dễ bị viết lan man hoặc ghi đè mất chi tiết ở các bài nhiều bước.
- **Cải thiện:** Định hướng khuôn mẫu ngắn 4 mục (`QUY_TAC`, `DA_LAM`, `CON_LAI`, `CAN_KIEM_TRA`) và nhắc model lưu bảng/dữ liệu trung gian ra `/tmp/qtech/` thay vì nhét vào `note`. Giữ nguyên nguyên tắc ưu tiên trim: không bao giờ cắt `SYSTEM`, `instruction`, `notes`.
- **Nguồn đối chiếu:** [Day 16 — §6 Deep Agents Plan File](https://vuongducthoai.github.io/AI-TEST/study/day16-advanced-agent-architectures.html); [Day 17 — §2 Thứ tự Trim & §6 Compaction + Notes](https://vuongducthoai.github.io/AI-TEST/study/day17-memory-systems.html).

#### 7. Lớp phủ lưới tọa độ (Coordinate Grid) & đánh dấu điểm click cho 23 bài GUI *(Nghiên cứu OSWorld · NeurIPS 2024)*
- **Hiện trạng:** [harness/tools.py](../harness/tools.py) gửi ảnh màn hình 1280×720 (`http_gui`) hoặc 1280×800 (`x11`) thô về cho VLM. Model phải tự ước lượng tọa độ pixel `(x, y)` bằng mắt nên rất dễ click trượt nút nhỏ hoặc ô nhập liệu.
- **Căn cứ học thuật:** Bài báo **OSWorld** (Xie et al., **NeurIPS 2024**) và **OSWorld-G / Jedi** (2025) chứng minh **GUI Grounding** (định vị phần tử màn hình từ pixel thô) là điểm yếu lớn nhất của mọi VLM (tỷ lệ thành công chỉ 12–23% so với 72% ở người). Bổ sung lớp đánh dấu trực quan (Set-of-Mark / lưới tọa độ) giúp cải thiện rõ rệt độ chính xác click.
- **Cải thiện (100% tuân thủ, không đụng vào container):**
  - Trước khi mã hóa base64 gửi cho model, vẽ thêm **lưới tọa độ mờ có đánh số pixel ở viền ảnh** (mỗi 100px hoặc 160px) lên bản sao ảnh trong harness.
  - Sau mỗi lệnh `click` / `double_click`, vẽ thêm **1 dấu chấm đỏ nhỏ tại đúng tọa độ `(x, y)` vừa bấm** trên ảnh chụp tiếp theo để model thấy ngay mình bấm trúng hay lệch bao nhiêu pixel và sửa chính xác trong 1 lượt.
- **Tác động:** Đánh thẳng vào **23/100 bài GUI (23% điểm Vòng 1)** — nhóm bài có rủi ro mất điểm cao nhất.

#### 8. Khảo sát ngữ cảnh tự động ở Bước 0 (`LocalContextMiddleware`) *(Terminal-Bench 2.0 · Stanford/LangChain)*
- **Hiện trạng:** Ở bước đầu tiên (`step == 0`), agent luôn mất 1–2 lượt gọi LLM chỉ để chạy `work(print(files()))` kiểm kê danh sách file trong `/app/files` hoặc chụp screenshot đầu tiên.
- **Căn cứ học thuật:** Trong báo cáo **Harness Engineering trên Terminal-Bench 2.0** (chạy trên chính framework **Harbor** của Track 2), LangChain sử dụng `LocalContextMiddleware` tự động quét cấu trúc thư mục làm việc ngay lúc khởi tạo để bơm vào context trước lượt gọi model đầu tiên — góp phần đưa điểm từ **52.8% → 66.5%**.
- **Cải thiện:** Trong `solve()` trước vòng lặp `step = 0`, tự động chạy 1 lệnh chỉ đọc nhẹ trong container (liệt kê tên + kích thước file trong các thư mục đầu vào hợp lệ từ `roots_for(instruction)`, hoặc chụp ảnh màn hình đầu tiên với bài GUI) rồi gắn gọn vào ngữ cảnh khởi đầu.
- **Tác động:** Giảm sót file phụ lục nằm sâu trong thư mục con (tăng **Độ chính xác Vòng 1**) và cắt bỏ luôn 1–2 lượt gọi LLM thừa (tiết kiệm token cho **Vòng 2**).

#### 9. Thiết kế giao diện công cụ chuẩn ACI — Báo lỗi có định hướng *(SWE-agent · NeurIPS 2024 & Anthropic)*
- **Hiện trạng:** Khi model vi phạm ràng buộc trong `work` (ví dụ lỡ viết `import`, `open()`, `wb.save()`) hoặc `contracts.py` từ chối `finish`, thông báo lỗi ngắn gọn đôi khi khiến model đoán mò và lặp lại lỗi tương tự ở lượt sau.
- **Căn cứ học thuật:** Bài báo **SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering** (Yang et al., Princeton & Stanford, **NeurIPS 2024**) và hướng dẫn **Writing Effective Tools for AI Agents** (Anthropic) chứng minh: giao diện công cụ (ACI) có **thông báo lỗi giàu ngữ cảnh kèm gợi ý sửa cụ thể** và **kết quả trả về gọn, có cấu trúc** giúp tăng vọt tỷ lệ giải đúng mà không cần đổi model.
- **Cải thiện:**
  - Chuẩn hóa mọi lỗi bị chặn bởi `work` thành thông báo chỉ rõ **hàm thay thế hợp lệ ngay lập tức** (ví dụ: `"Cấm open(); hãy dùng text(path) để đọc hoặc save(path, content) để ghi vào /app/output"`).
  - Khi `contracts.py` từ chối `finish`, trả về danh sách chi tiết đúng khóa JSON bị thiếu, dòng CSV lệch cột hoặc tên sheet Excel chưa khớp để model sửa trúng đích chỉ trong 1 lượt.

---

## 3. PHẦN II — Tối ưu chuyên biệt cho VÒNG 2 (Beyond the limit)

> **Luật chơi Vòng 2:**
> - **Thời gian nhận Docker:** 00:00 – 23:59 ngày `31/12/2026` (gói ZIP gồm Docker image + mã nguồn + tài liệu, tối đa 3 lần nộp, lấy bản cuối cùng).
> - **Tiêu chí chấm điểm chung cuộc:** **70% Độ chính xác** (bộ đề ẩn gồm biến thể mới + dạng nhiệm vụ hoàn toàn mới) · **20% Độ ổn định** (đúng cùng 1 nhiệm vụ qua cả 3 lượt chạy) · **10% Hiệu quả sử dụng token**.

Các hạng mục dưới đây **không nên làm vội ở lượt nộp Vòng 1 đầu tiên** (đặc biệt là ép hạ model gây giảm độ chính xác), mà thực hiện sau khi đã có điểm Vòng 1 tốt và số liệu đo thực tế từ `scripts/report.py`:

### 3.1. Áp dụng "Reasoning Sandwich" cho `pick()`, nén Context sớm & bật tối đa Prompt Caching *(ăn 10% Hiệu quả token)*
- **Hiện trạng:**
  - Trong [harness/agent.py](../harness/agent.py#L36-L42), `pick()` đẩy hầu hết các bước (`files`, `x11`, `http_gui`, hoặc `step > 1`) sang `v-pro`; `v-flash` gần như chỉ dùng khi gặp lỗi 400 tràn ngữ cảnh. Ngưỡng bật `history.compact` đang đặt rất cao ở `350,000` token (trần dừng `550,000`) so với cửa sổ 64K của `v-swift`/`v-pro`.
  - **Phát hiện quan trọng về Prompt Caching:** Trong [harness/context.py](../harness/context.py#L64-L74), thông tin động `Còn {int(remaining)} giây, đã dùng {used} token` và `self.notes` đang được gắn thẳng vào tin nhắn `user` đầu tiên (`head[1]`). Vì chuỗi này **thay đổi ở mọi bước**, tiền tố (prefix) của hội thoại bị phá vỡ liên tục, làm **vô hiệu hóa hoàn toàn Prompt Caching** (dù [harness/trajectory.py](../harness/trajectory.py#L72) đã theo dõi `cached_tokens` từ gateway).
- **Cải thiện cho Vòng 2:**
  - **Áp dụng mô hình "Reasoning Sandwich"** (LangChain Terminal-Bench 2.0): dùng ngân sách suy luận **CAO** (`v-pro` + `reasoning_effort="medium"`) cho **pha Lập kế hoạch đầu (step 0)** và **pha Kiểm chứng cuối / khi gặp lỗi**; còn **pha Thực thi giữa** (đọc file, chạy script đơn giản, điều hướng) dùng `v-swift` / `v-flash` (nhanh, rẻ token).
  - **Cố định tiền tố cho Prompt Caching** (Anthropic Context Engineering): giữ `SYSTEM` (`head[0]`) và `instruction` (`head[1]`) **bất biến 100%** suốt lượt chạy; dời phần trạng thái động (`Còn X giây`, `đã dùng Y token`, `notes`, `urgent warning`) sang tin nhắn cuối cùng trước khi gọi model.
  - Hạ ngưỡng bật `history.compact` sớm hơn (khoảng 120K–180K token hoặc sau bước 12–15) kết hợp cắt gọn output tool cũ (*structured pruning* chống *Context Rot*).
  - Đo A/B bằng [scripts/report.py](../scripts/report.py) qua 3 chỉ số: `full_reward`, `passed_3_of_3`, và `tokens_per_full_reward`.
- **Nguồn đối chiếu:** LangChain *Terminal-Bench 2.0 Harness Engineering* (2026); Anthropic *Effective Context Engineering for AI Agents* (2025–2026); [Day 16 — §8 Context Engineering (giảm tới 84% token)](https://vuongducthoai.github.io/AI-TEST/study/day16-advanced-agent-architectures.html).

### 3.2. Tối ưu Độ ổn định $\text{pass}^3$ *(ăn 20% Độ ổn định — nghiên cứu $\tau$-bench · ICLR 2025)*
- **Căn cứ học thuật:** Bài báo **$\tau$-bench** (Yao, Shinn, Razavi, Narasimhan — Princeton & Sierra, **ICLR 2025**) đề xuất thước đo **$\text{pass}^k$** — chính là bản chất của tiêu chí **Độ ổn định 20% (đúng qua cả 3 lượt chạy = $\text{pass}^3$)** ở Vòng 2 Track 2. Kết quả nghiên cứu cho thấy ngay cả model mạnh đạt $\text{pass}^1$ tốt nhưng $\text{pass}^k$ vẫn sụt giảm mạnh do: (1) bỏ sót điều kiện nghiệp vụ ở chuỗi dài và (2) phương sai ngẫu nhiên khi LLM tự tính toán/suy diễn.
- **Cải thiện cho Vòng 2:**
  - **Chuyển tối đa logic sang Python tất định (deterministic):** Yêu cầu mọi phép tính, lọc ngày biên, nối bảng, sắp xếp, đếm tổng đều thực hiện bằng code Python trong `work` thay vì để LLM tự nhẩm bằng văn bản — đảm bảo cả 3/3 lượt cho ra cùng một con số chính xác.
  - **Hạ `temperature` xuống `0.0`–`0.1`** cho các bước thực thi thường (hiện đang là `0.25` trong [agent.py](../harness/agent.py#L61)) để giảm dao động giữa 3 lượt.
  - **Bắt buộc trích xuất quy tắc (Rule Extraction) ở bước đầu:** Ghi đủ các điều kiện biên/ngoại lệ của đề vào `note` trước khi thực thi để tránh 1 trong 3 lượt vô tình bỏ quên điều kiện phụ.
  - Chạy `scripts/examples.py --attempts 3` (18 lượt) + tập mẫu đại diện 37 dạng (3 lượt/bài) để lọc và sửa dứt điểm các bài "lúc đúng lúc sai".
- **Nguồn đối chiếu:** Yao et al., *$\tau$-bench* (**ICLR 2025**); [Day 05 — §3 Output variance & §4 Offline Eval / Regression](https://vuongducthoai.github.io/AI-TEST/study/day05-thiet-ke-san-pham-ai.html).

### 3.3. Mở rộng linh hoạt `BASE_URL`, dịch vụ `.local` và thư mục `/app/*` cho đề Private mới
- **Hiện trạng & rủi ro Vòng 2:**
  - [harness/gateway.py](../harness/gateway.py#L8-L15) khóa cứng `BASE_URL = "https://api.genai.vnpt.vn/llm/v1"`. Nếu hệ thống chấm Private của BTC cấp gateway nội bộ khác qua `VNPTAI_BASE_URL`, agent sẽ tự báo lỗi và hỏng toàn bộ bài thi.
  - [harness/workspace.py](../harness/workspace.py#L33-L39) chỉ cho phép `http://(?:mail|shop|erp)\.local:8080`, và [harness/workspace.py](../harness/workspace.py#L10) chỉ liệt kê 7 thư mục cố định. Đề Private có *"các dạng nhiệm vụ hoàn toàn mới"* nên có thể dùng tên dịch vụ `.local` hoặc thư mục con `/app/...` khác.
- **Cải thiện cho Vòng 2:**
  - Kiểm tra `resolved_base_url` khớp với `os.environ.get("VNPTAI_BASE_URL")` do hệ thống chấm truyền vào (vẫn giữ khóa chặt 3 model VNPT AI).
  - Trích xuất động mọi origin dạng `http://[a-z0-9-]+\.local(?::\d+)?` và thư mục con hợp lệ `/app/<tên>/` xuất hiện trực tiếp trong `instruction`, vẫn chặn tuyệt đối mạng ngoài `.local`, đường dẫn `..` và tệp ẩn (`.session`, `.gui_token`).
- **Nguồn đối chiếu:** [Quy định Track 2](track-2-the-builder.md) (mục 6.1); [Day 16 — §10 Capability Control](https://vuongducthoai.github.io/AI-TEST/study/day16-advanced-agent-architectures.html).

### 3.4. Hoàn thiện đóng gói Docker & gói ZIP Vòng 2
- **Hiện trạng:** [Dockerfile](../Dockerfile) hiện chỉ là bản dev kiểm tra `BaselineAgent.import_path()`.
- **Việc cần làm trước `31/12/2026`:**
  - Cập nhật đúng entrypoint theo hướng dẫn đóng gói Vòng 2 của BTC.
  - Kiểm tra image build sạch trên môi trường sạch: tuyệt đối không chứa `.env.team`, kit, `jobs/`, kết quả mẫu hay tài liệu phân tích đề.
  - Đính kèm đầy đủ mã nguồn, tài liệu hướng dẫn và giấy phép (license) các thư viện mã nguồn mở trong `requirements.txt` theo mục 10.2 của thể lệ.

---

## 4. Kinh nghiệm thực chiến từ các buổi Talk, Livestream & Podcast chuyên gia

Ngoài các bài báo học thuật, các buổi chia sẻ thực chiến từ những kỹ sư trực tiếp xây dựng hệ thống agent quy mô lớn (Grok Bot, Claude Code, Devin, HumanLayer, AI Evals) đem lại **5 nguyên tắc vàng áp dụng thẳng cho cả Vòng 1 và Vòng 2**:

### 4.1. Lauren Tan (`@poteto`) — *"Poteto Trust Pyramid" & Deterministic Verification*
- **Bối cảnh chia sẻ:** Principal Engineer tại SpaceX Super Intelligence (nhóm Grok Bot, cựu kỹ sư Meta React Compiler) — bài keynote *"All Code Is Slop (Except Mine)"* tại **AI Engineer CODE Summit**, **Latent Space Podcast** (*"Why AI Agents Are Turning Into Bots"*), **X Livestream** (*"Software factories & poteto pyramid v2"*), và **Syntax Podcast #1064**.
- **Bài học cốt lõi:** Đừng coi việc nhồi thêm văn xuôi cảnh báo vào prompt (`SYSTEM` / `AGENTS.md`) là giải pháp chính khi agent làm sai. Thay vào đó, hãy đẩy các quy tắc xuống **tầng kiểm tra tất định (deterministic checks / static checks / verifier scripts)** và buộc agent phải *"chứng minh bài làm đúng"* trước khi kết thúc (như cơ chế `pstack` / *Poteto Mode*).
- **Áp dụng cho QTECH (Vòng 1 + Vòng 2):** Mỗi khi chạy thử phát hiện 1 kiểu lỗi lặp lại (ví dụ: file `.xlsx` ghi công thức mà chưa lưu giá trị, mã bị mất số `0` đầu, JSON chứa `NaN`/trùng khóa, CSV lệch số cột), **đừng chỉ thêm 1 câu dặn vào `SYSTEM`** — hãy viết thành **hàm kiểm tra tất định trong [harness/contracts.py](../harness/contracts.py)** để chặn cứng 100% ở mọi lượt.

### 4.2. Dex Horthy (HumanLayer) — *"12-Factor Agents" & Tránh "Dumb Zone"*
- **Bối cảnh chia sẻ:** Talk *"12-Factor Agents: Patterns of Reliable LLM Applications"* tại **AI Engineer World's Fair**.
- **Bài học cốt lõi:**
  - **The "Dumb Zone":** Khi context window bị lấp đầy quá **~40%** bởi log rác, HTML thô hoặc stack trace dài, độ tập trung và độ chính xác của model tụt dốc mạnh.
  - **Factor 8 (Own Your Control Flow) & Factor 9 (Compact Errors into Context Window):** Luồng điều khiển phải nằm ở code Python rõ ràng (`state -> step -> new_state`), và khi tool gặp lỗi phải **nén gọn stack trace/lỗi** trước khi trả lại cho model tự sửa.
- **Áp dụng cho QTECH (Vòng 1 + Vòng 2):** Nén `stderr`/traceback của công cụ `work` (chỉ giữ dòng lỗi cuối + dòng code gây lỗi thay vì đổ nguyên stack trace dài) và chủ động dọn bớt output cũ trước khi ngữ cảnh chạm vùng *"Dumb Zone"* (~25K–30K token trên cửa sổ 64K của `v-swift`/`v-pro`).

### 4.3. Boris Cherny (Claude Code) & Walden Yan (Cognition / Devin) — *"Less Prompt, More Harness" & Đơn luồng*
- **Bối cảnh chia sẻ:** Talk của **Boris Cherny** (tác giả Claude Code, Anthropic) tại **Y Combinator** (*"Building Claude Code"*) và bài viết/talk nổi tiếng của **Walden Yan** (Co-founder Cognition/Devin) *"Don't Build Multi-Agents"*.
- **Bài học cốt lõi:**
  - **Unhobbling (Cắt 80% System Prompt):** Đội Claude Code cắt bỏ tới **80% system prompt** mà điểm eval không giảm — nhồi quá nhiều luật vi mô tự "trói tay" model và tốn token ở mọi lượt.
  - **Đơn luồng + tìm kiếm thuần thắng RAG & Multi-Agent Swarm:** Chia nhiều agent cùng ghi gây phân mảnh ngữ cảnh và mâu thuẫn ngầm (Walden Yan); tìm kiếm trực tiếp bằng công cụ thuần (`files`, `grep`, đọc file) vượt trội hơn dựng Vector DB/RAG (Boris Cherny).
- **Áp dụng cho QTECH (Vòng 1 + Vòng 2):** Tinh gọn [harness/context.py](../harness/context.py#L5-L31) (bỏ các câu dặn trùng lặp trong `SYSTEM`, chỉ giữ phần cốt lõi theo `mode`), giữ vững kiến trúc **đơn luồng gọn nhẹ** và tập trung công sức vào chất lượng công cụ + bộ kiểm chứng.

### 4.4. Barry Zhang (Anthropic Applied AI) — *"Don't Build Agents, Build Skills Instead"*
- **Bối cảnh chia sẻ:** Các bài talk *"How We Build Effective Agents"* và *"Don't Build Agents, Build Skills Instead"* (cùng Mahesh Murag) tại **AI Engineer**.
- **Bài học cốt lõi:** Model thông minh giống *"nhà toán học IQ 300 nhưng chưa từng thấy tờ khai thuế"* — thiếu **quy trình nghiệp vụ theo kỹ năng (Skills)** chứ không thiếu IQ. Thay vì xây nhiều agent phức tạp hay nhồi hết vào 1 prompt, hãy đóng gói quy trình thành các **gói kỹ năng gọn nhẹ** và nạp động đúng lúc cần.
- **Áp dụng cho QTECH (Vòng 1 + Vòng 2):** Tách các đoạn hướng dẫn thao tác thành **4 gói kỹ năng tổng quát theo kênh** (`files/excel`, `pdf/vision`, `web`, `gui`) và chỉ nạp đúng gói kỹ năng ứng với `mode` (hoặc khi phát hiện file `.xlsx`/`.pdf` trong Bước 0) — không hardcode theo mã đề nhưng giúp model làm đúng quy trình ngay từ lượt đầu.

### 4.5. Hamel Husain & Shreya Shankar — *Error Analysis trên Trace thật trước khi sửa Harness*
- **Bối cảnh chia sẻ:** Chuỗi livestream, **Lenny's Podcast** và khóa học *AI Evals for Engineers & PMs* (cùng công cụ phân tích trace *Error Discovery / Autopsy*).
- **Bài học cốt lõi:**
  - **Đọc trace thật trước khi viết rule (Open & Axial Coding):** Đừng ngồi đoán lỗi rồi sửa prompt theo cảm tính. Hãy đọc trực tiếp các `trajectory.json` bị sai, gom thành **bảng phân loại lỗi (Failure-Mode Taxonomy)** để biết chính xác % lỗi đến từ đâu (click trượt GUI, cắt cụt HTML, đọc thiếu phụ lục, hay sai công thức), rồi đánh đúng top 2–3 nguyên nhân lớn nhất.
  - **One Failure per Judge:** Khi thiết kế Verifier độc lập (mục 2.2.3), chấm nhị phân (Pass/Fail) theo từng tiêu chí rõ ràng thay vì hỏi cảm tính *"bài làm này tốt chưa?"*.
- **Áp dụng cho QTECH (Vòng 1 + Vòng 2):** Sau lượt chạy thử đầu tiên trên 6 bài `examples` + vài bài đại diện GUI/Web, dùng [scripts/report.py](../scripts/report.py) và đọc trực tiếp `trajectory.json` để lập bảng thống kê nguyên nhân lỗi trước khi quyết định thứ tự code các cải thiện.

---

## 5. Những kỹ thuật KHÔNG nên áp dụng (tránh Over-engineering)

Qua đối chiếu toàn bộ 10 tài liệu, các kiến trúc dưới đây tốt cho sản phẩm doanh nghiệp nhưng **không phù hợp hoặc gây hại** cho cả Vòng 1 lẫn Vòng 2 của Track 2:

| Kỹ thuật / Tài liệu | Lý do KHÔNG áp dụng cho Harness Track 2 |
|---|---|
| **Embedding, Vector Store, RAG Pipeline, Production RAG** (Day 07, 08, 18) | BTC chỉ cấp 3 model Chat Completions, không có Embedding API và cấm gọi dịch vụ ngoài. Dữ liệu mỗi task nằm cục bộ trong container — dùng Python (`work`) lọc/tính trực tiếp chính xác 100%, tránh 4 điểm mù của embedding (phủ định, thời gian, thực thể, con số). |
| **GraphRAG & Knowledge Graph / Neo4j** (Day 19) | Chính Day 19 chỉ ra GraphRAG tốn chi phí xây dựng rất lớn, chỉ có ROI cho kho tri thức dùng lại nhiều lần — không dùng cho dữ liệu một lần trong container 10 phút. |
| **Multi-Agent Swarm / LangGraph phức tạp / MCP / A2A** (Day 09) | Multi-agent tốn khoảng ~15× token (Anthropic, trích ở Day 09), đốt sạch hạn mức 150M token và mất điểm token Vòng 2. Chỉ cần 1 vòng lặp gọn + tối đa 1 bước Verifier độc lập. |
| **Long-term Memory (Redis/Chroma/Mem0/Zep), Cross-session, Heartbeat** (Day 17) | Mỗi task chạy trong 1 Docker container độc lập, cấm chia sẻ trạng thái giữa các task hoặc cài sẵn lời giải. |
| **HITL (Human-in-the-loop), NeMo Guardrails, Trust UX, MVP/PRD** (Day 05, 11) | Track 2 là agent tự chủ hoàn toàn (headless) trong Docker, không có người tương tác hay bấm duyệt giữa lượt. |
| **Data Pipeline doanh nghiệp (Kafka, DLQ, Airflow/Prefect, GX, Evidently)** (Day 10) | Hạ tầng vận hành dữ liệu dài hạn, không thuộc phạm vi một lượt giải bài 10 phút. |

---

## 6. Bảng tổng hợp lộ trình theo từng Vòng

| Giai đoạn | Hạng mục | File chính ảnh hưởng | Mục tiêu trực tiếp |
|---|---|---|---|
| **Vòng 1 · Sống còn** | Thông chốt Docker/WSL, `doctor`, `oracle`, test thực tế `http_gui` & `x11` | Môi trường + `scripts/examples.py` | Chạy được thật, xóa vùng mù 23 bài GUI |
| **Vòng 1 · Sống còn** | Thêm Jitter vào `rate_limit_delay()` | `harness/agent.py` | Chạy `track2 batch run` 100 bài không rớt 429 |
| **Vòng 1 · Sống còn** | Soạn Báo cáo kỹ thuật ≤ 5 trang | Tài liệu nộp portal | Không bị loại sau 24h kết thúc Vòng 1 |
| **Vòng 1 · Chính xác** | Làm sạch HTML → Markdown/text gọn trong `WEB` | `harness/workspace.py` | Tránh cắt cụt bảng/nút ở 39 bài Web |
| **Vòng 1 · Chính xác** | Bộ phát hiện & phá Doom Loop (lặp tool / ảnh GUI đứng yên) | `harness/agent.py`, `harness/tools.py` | Cứu 23 bài GUI & 39 bài Web khỏi hết giờ |
| **Vòng 1 · Chính xác** | Verifier độc lập (tách context, tối đa 1–2 vòng) trước `finish` | `harness/agent.py`, `harness/tools.py` | Bắt lỗi nghiệp vụ toàn bộ 100 bài |
| **Vòng 1 · Chính xác** | Chuẩn hóa Unicode NFC tiếng Việt trong `work` | `harness/workspace.py`, `harness/context.py` | Tránh lệch chuỗi tiếng Việt ở 38 bài File |
| **Vòng 1 · Chính xác** | Tách `SYSTEM` theo `mode` + chống Lost in the Middle + test Red-team | `harness/context.py`, `tests/test_compliance.py` | Giảm quên điều kiện & chống Indirect Injection |
| **Vòng 1 · Chính xác** | Nâng cấp `note` dạng checklist 4 mục có cấu trúc | `harness/tools.py`, `harness/context.py` | Giữ trạng thái chính xác ở bài dài bước |
| **Vòng 1 · Chính xác** | Lớp phủ lưới tọa độ + chấm đỏ vị trí click cho ảnh GUI *(OSWorld)* | `harness/tools.py` | Tăng độ chính xác click trên 23 bài GUI |
| **Vòng 1 · Chính xác** | Khảo sát file/screenshot tự động ở Bước 0 *(Terminal-Bench)* | `harness/agent.py`, `harness/tools.py` | Giảm sót file, tiết kiệm 1–2 lượt gọi đầu |
| **Vòng 1 · Chính xác** | Báo lỗi công cụ có định hướng sửa tức thì *(SWE-agent ACI)* | `harness/workspace.py`, `harness/contracts.py` | Giảm vòng lặp thử-sai khi `work`/`finish` lỗi |
| **Vòng 1 · Chính xác** | Chuyển lỗi lặp lại thành check tất định + nén traceback lỗi *(Lauren Tan, Dex Horthy)* | `harness/contracts.py`, `harness/tools.py` | Chặn cứng lỗi định dạng & tránh "Dumb Zone" |
| **Vòng 1 · Quy trình** | Đọc `trajectory.json` thật lập Failure-Mode Taxonomy trước khi sửa *(Hamel & Shreya)* | `scripts/report.py`, `jobs/*/trajectory.json` | Sửa đúng nút thắt lớn nhất, không đoán mò |
| **Vòng 2 · Token (10%)** | Reasoning Sandwich cho `pick()` + cố định prefix bật Prompt Caching | `harness/agent.py`, `harness/context.py` | Tối ưu `tokens_per_full_reward` & `cached_tokens` |
| **Vòng 2 · Ổn định (20%)** | Tối ưu $\text{pass}^3$ ($\tau$-bench): tính bằng Python + `temp=0` + `attempts=3` | `harness/agent.py`, `scripts/report.py` | Tối đa hóa `passed_3_of_3` |
| **Vòng 2 · Tổng quát** | Linh hoạt `BASE_URL`, trích động `.local` origins & `/app/*` hợp lệ | `harness/gateway.py`, `harness/workspace.py` | Không gãy trên đề Private hoàn toàn mới |
| **Vòng 2 · Đóng gói** | Cập nhật `Dockerfile` entrypoint chính thức + kiểm tra ZIP sạch | `Dockerfile`, gói nộp Vòng 2 | Nộp hợp lệ trước 23:59 ngày 31/12/2026 |

---

## 7. Nguồn tham khảo

### 7.1. Tài liệu cuộc thi & nội bộ QTECH
1. Trang chính thức cuộc thi VNPT AI Hackathon 2026 (Track 2 — The Builder): https://vnptai.io/sovereign-intelligence-now
2. Tổng hợp quy định Track 2: [docs/track-2-the-builder.md](track-2-the-builder.md)
3. Biên bản rà soát tuân thủ: [docs/kiem-tra-tuan-thu.md](kiem-tra-tuan-thu.md)
4. Thiết kế baseline & kế hoạch đánh giá: [docs/ke-hoach-harness-baseline.md](ke-hoach-harness-baseline.md)
5. Bản đồ 37 dạng / 100 bài public: [docs/01-task-analysis.md](01-task-analysis.md)
6. Hướng dẫn vận hành: [docs/van-hanh.md](van-hanh.md)
7. Hướng dẫn starter kit chính thức của BTC: [kit/README.md](../data-and-API-instructions/vnptai-track2-kit-public-100/kit/README.md)

### 7.2. Bộ 10 tài liệu nghiên cứu đã đối chiếu (`AI-TEST/study`)
1. **Day 05 — Thiết kế sản phẩm AI cho sự không chắc chắn** *(Reasoning-level failure, Nondeterminism, Offline Eval & Regression)*: https://vuongducthoai.github.io/AI-TEST/study/day05-thiet-ke-san-pham-ai.html
2. **Day 07 — Embedding & Vector Store** *(Markdown vs HTML tiết kiệm 30–50% token; căn cứ loại bỏ Vector DB)*: https://vuongducthoai.github.io/AI-TEST/study/day07-embedding-vector-store.html
3. **Day 08 — RAG Pipeline** *(Lost in the Middle, Grounding, Conflict Resolution, Adaptive Routing)*: https://vuongducthoai.github.io/AI-TEST/study/day08-rag-pipeline.html
4. **Day 09 — Multi-Agent, MCP & A2A** *(Self-Correction 2–3 vòng, mẹo chuyền tin qua file, cảnh báo chi phí ~15× token của multi-agent)*: https://vuongducthoai.github.io/AI-TEST/study/day09-multi-agent-mcp-a2a.html
5. **Day 10 — Data Pipeline & Data Observability** *(429 Exponential Backoff + Jitter, Unicode NFC tiếng Việt, 5 kiểu dữ liệu bẩn)*: https://vuongducthoai.github.io/AI-TEST/study/day10-data-pipeline-observability.html
6. **Day 11 — Guardrails & AI Safety** *(Indirect Prompt Injection, Defense in Depth, Red Teaming & Automated Safety Suite)*: https://vuongducthoai.github.io/AI-TEST/study/day11-guardrails-ai-safety.html
7. **Day 16 — Advanced Agent Architectures** *(Harness Engineering & 6 Middleware Hooks, Reflexion & Independent Evaluator, Doom Loop Detection, Deep Agents Plan File, Context Engineering sớm, Capability Control)*: https://vuongducthoai.github.io/AI-TEST/study/day16-advanced-agent-architectures.html
8. **Day 17 — Memory Systems for Agents** *(7 lớp Context & thứ tự Trim, Working Memory Sliding Window + Durable Notes)*: https://vuongducthoai.github.io/AI-TEST/study/day17-memory-systems.html
9. **Day 18 — Production RAG** *(4 điểm mù của Embedding: phủ định, thời gian, thực thể, con số — căn cứ ưu tiên xử lý Python deterministic)*: https://vuongducthoai.github.io/AI-TEST/study/day18-production-rag.html
10. **Day 19 — GraphRAG & Knowledge Graphs** *(Phân tích ROI loại trừ GraphRAG cho dữ liệu dùng một lần)*: https://vuongducthoai.github.io/AI-TEST/study/day19-graphrag-knowledge-graphs.html

### 7.3. Các công trình hội thảo uy tín & tài liệu kỹ thuật gốc
- **Yang et al. (NeurIPS 2024)** — *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering* (Princeton University & Stanford University). Thiết kế ACI, cửa sổ xem gọn và phản hồi lỗi có định hướng giúp tăng mạnh hiệu suất mà không đổi model.
- **Xie et al. (NeurIPS 2024) & OSWorld-G / Jedi (2025)** — *OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments*. Xác định GUI Grounding là nút thắt lớn nhất của VLM và hiệu quả của lớp phủ trực quan (Set-of-Mark / lưới tọa độ).
- **Yao, Shinn, Razavi & Narasimhan (ICLR 2025)** — *$\tau$-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains* (Princeton & Sierra). Định nghĩa thước đo $\text{pass}^k$ đánh giá độ ổn định lặp lại và tuân thủ quy tắc nghiệp vụ.
- **Shinn et al. (NeurIPS 2023)** — *Reflexion: Language Agents with Verbal Reinforcement Learning*. Tách Critic/Evaluator độc lập khỏi Actor để tự sửa lỗi qua phản hồi ngôn ngữ.
- **Liu et al. (TACL 2024)** — *Lost in the Middle: How Language Models Use Long Contexts* (Stanford, arXiv:2307.03172). Cơ sở để đặt ràng buộc cốt lõi ở đầu và cuối ngữ cảnh.
- **Stanford / Laude Institute & LangChain (2025–2026)** — *Terminal-Bench 2.0* (chạy trên **Harbor**) & *Harness Engineering* (`LocalContextMiddleware`, *Reasoning Sandwich*, chống *Doom Loop* giúp nâng điểm từ 52.8% lên 66.5% trên cùng một model).
- **Anthropic (2024–2026)** — *Building Effective Agents*, *Effective Context Engineering for AI Agents*, *Writing Effective Tools for AI Agents*, *Effective Harnesses for Long-Running Agents* (chống *Context Rot*, tách Session log khỏi Working Context, giữ prefix bất biến cho Prompt Caching).
- **OWASP** — *OWASP Top 10 for LLM Applications (2023 & 2025)* — LLM01 Prompt Injection.

### 7.4. Buổi Talk, Livestream & Podcast chuyên gia thực chiến
- **Lauren Tan (`@poteto`, SpaceX Super Intelligence / Grok Bot)** — Keynote *"All Code Is Slop (Except Mine)"* (AI Engineer CODE Summit), **Latent Space Podcast** (*"Why AI Agents Are Turning Into Bots"*), **X Livestream** (*"Software factories & poteto pyramid v2"*), **Syntax Podcast #1064**, và playbook `pstack` / *Poteto Mode*.
- **Dex Horthy (HumanLayer)** — Talk *"12-Factor Agents: Patterns of Reliable LLM Applications"* (AI Engineer World's Fair) — khái niệm *Context Engineering*, *"Dumb Zone"*, *Factor 8 (Own Your Control Flow)* & *Factor 9 (Compact Errors)*.
- **Boris Cherny (Anthropic / Claude Code)** — Talk tại **Y Combinator** (*"Building Claude Code"*) — bài học *Unhobbling* (cắt 80% system prompt), tìm kiếm thuần thắng RAG phức tạp, ưu tiên harness + verification.
- **Walden Yan (Cognition / Devin)** — Bài viết & talk *"Don't Build Multi-Agents"* — cảnh báo phân mảnh ngữ cảnh ở multi-agent ghi song song, ưu tiên đơn luồng.
- **Barry Zhang & Mahesh Murag (Anthropic Applied AI)** — Talks *"How We Build Effective Agents"* & *"Don't Build Agents, Build Skills Instead"* (AI Engineer) — đóng gói quy trình theo Skills nạp động.
- **Hamel Husain & Shreya Shankar** — *AI Evals for Engineers & PMs*, **Lenny's Podcast** & chuỗi livestream phân tích trace (*Error Analysis / Open & Axial Coding*, *One Failure per Judge*).
