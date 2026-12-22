# Rà soát tuân thủ Track 2 của QTECH

**Kết luận tại thời điểm rà soát** — Chưa thể xác nhận tuân thủ 100%. Chưa có căn cứ để kết luận đội bị loại. Chưa nên nộp bản hiện tại. Có một việc cần xin giải thích từ BTC và hai phần kỹ thuật chưa kiểm chứng được.

Căn cứ đối chiếu là thể lệ và quy định công nghệ đội cung cấp, bản gốc [kit public-100](../data-and-API-instructions/vnptai-track2-kit-public-100/kit/README.md), tài liệu API v1.0 và mã nguồn làm việc trên nhánh `main` sau mốc `df0a577`.

## 1. Ba vấn đề cần xử lý trước khi nộp

| Vấn đề | Bằng chứng và giới hạn | Cách giải quyết |
|---|---|---|
| Phạm vi điều cấm đọc bộ chấm | Cần xác nhận phạm vi điều cấm đối với các ví dụ công khai. Kit hướng dẫn chạy ví dụ và oracle để tự kiểm tra. Hướng dẫn này chưa làm rõ việc đọc mã nguồn chấm mẫu. Không thấy đường đọc mã chấm trong harness hiện tại. | Ngừng xem mã chấm. Đề nghị BTC giải thích bằng văn bản, ghi lại trả lời và tuân theo hướng dẫn xử lý. Không dùng chi tiết triển khai bộ chấm để thiết kế lời giải. |
| Chưa hoàn tất một lượt thực trong Docker | Chưa xác minh được một lượt oracle hoàn chỉnh. Kit yêu cầu WSL 3.0.5 nếu dùng Windows. | Giữ nguyên chính sách mạng. Khi có WSL phù hợp hoặc máy Linux x86_64 được phép, chạy kiểm tra kernel, doctor, oracle mẫu, agent mẫu và rà lại log. |
| Chưa xác nhận gói private | Dockerfile hiện kiểm tra import. Chưa kiểm chứng điểm vào, cách BTC cấp key, giới hạn gói, cấu trúc image và bước chạy lại trên máy sạch. | Chờ hướng dẫn đóng gói, kiểm tra image trên môi trường sạch và đối chiếu từng thành phần. Không dùng ZIP kết quả public thay gói private. |

## 2. Đối chiếu quy định với mã đang chạy

| Quy định | Bằng chứng kiểm tra được | Kết luận |
|---|---|---|
| Agent tự xử lý nhiệm vụ riêng biệt | [Agent](../harness/agent.py) tạo client, lịch sử và công cụ cho từng lượt. Lớp kế thừa BaseAgent. Không yêu cầu người thao tác giữa lượt. | Đã kiểm tra mã và thử mô phỏng, chưa đo trên bài thật. |
| Chỉ gọi model VNPT AI bằng key đội | [Gateway](../harness/gateway.py) đối chiếu đúng `https://api.genai.vnpt.vn/llm/v1` và tên đầy đủ của V Flash, V Swift, V Pro. Key lấy từ `self.model_connection`. HTTP client tắt tự chuyển hướng và proxy môi trường. Đã đối chiếu key cục bộ với tệp BTC mà không in giá trị. | Khớp cấu hình tại máy đội. Thư viện `openai` dùng giao thức Chat Completions. Model được chọn trong danh sách do BTC cấp. Cần đối chiếu nhật ký gọi thật sau thay đổi. |
| Tối đa 10 phút | 106 tệp task.toml đều đặt 600 giây. Agent dùng mốc nội bộ 550 giây, giới hạn từng yêu cầu và lệnh. Không sửa timeout của Harbor. | Khớp ở cấu hình. Cần đo thời gian toàn lượt trong Docker. |
| Giới hạn mạng container | 106 bài giữ `network_mode=allowlist`. Dịch vụ web phải có trong đề và thuộc tập hỗ trợ. GUI HTTP chỉ dùng hai đường dẫn màn hình của bài. Không tự đi theo chuyển hướng. Chỉ cung cấp lệnh cài openpyxl cố định qua pip. | Phần mã đã kiểm. Chưa có bằng chứng môi trường áp dụng thành công. Bộ lọc của Harbor bắt buộc giữ nguyên. |
| Không thay đổi cấu hình, giới hạn hoặc job | Kiểm thư viện integrity của BTC trên cả hai bộ. So sánh bản phát hành, cấu hình, danh sách image, manifest checksum, pyproject và sáu tệp CLI với bản gốc. CLI đã cài khớp từng byte. | Khớp 100/100 public và 6/6 ví dụ. Việc khôi phục LF trước đây đưa tệp về byte gốc. Không sửa job cũ. |
| Không đọc hoặc can thiệp bộ chấm | [Công cụ](../harness/tools.py) không cung cấp shell tùy ý. [Bộ xử lý dữ liệu](../harness/workspace.py) giới hạn đường dẫn, từ chối import và thao tác tệp trực tiếp. [Báo cáo](../scripts/report.py) lấy điểm từ `result.json` sau lượt. Đã bỏ nhánh đọc tệp điểm trực tiếp ở thư mục verifier. | Đã giảm rủi ro trong mã hiện tại. Cần làm rõ phạm vi áp dụng cho các ví dụ như mục 1. |
| Không cài sẵn đáp án | Không thấy bảng đáp án, kết quả mẫu, mã biến thể hay nhánh theo tên đề trong harness. Quy tắc định tuyến dựa trên dấu hiệu trong đề. Hàm kiểm tra trường đọc mẫu khai báo của chính đề đang chạy. | Đã rà thủ công và quét mã đề. Kiểm tra mẫu ký tự không chứng minh tuyệt đối việc không có lời giải cài sẵn. |
| Lưu kết quả thật | 92 bài thu tệp, 8 bài chỉ lưu form. [Kiểm tra đầu ra](../harness/contracts.py) xét đường dẫn, định dạng và một số trường. Sau thao tác ghi web phải đọc lại trên cùng dịch vụ. Một số cụm từ chỉ cho phép tra cứu sẽ chặn thao tác ghi. GUI cần thao tác và ảnh xác nhận riêng. | Bằng chứng cấu trúc chưa bảo đảm đúng nghiệp vụ. Chưa có điểm thực nghiệm. |
| Trajectory và bảo mật | [Trace](../harness/trajectory.py) ghi câu trả lời model, tool call, response ID, usage, trạng thái vào logs_dir theo từng bước. Không ghi cả payload ảnh hoặc stdout công cụ vào trajectory. ID thiếu sẽ làm lượt lỗi. | Đã thử dữ liệu giả. Cần rà log thật, tệp đính kèm, gói kết quả và image trước khi chia sẻ. |
| Nộp và xếp hạng | Repo không có thao tác tự tải bài lên portal. | Trưởng nhóm kiểm tra số lượt nộp của cả đội trước khi gửi. |

## 3. Những gì vẫn phụ thuộc vào model

- Chương trình Python của model chạy trong container sau kiểm tra cú pháp và giới hạn hàm. Đây là biện pháp giảm rủi ro. Không coi bộ lọc Python là lớp cách ly tuyệt đối. Không chạy mã model trên máy đội, không hạ chính sách mạng để khắc phục lỗi.
- Việc GET thành công chưa chứng minh đã kiểm đúng bản ghi vừa sửa. Ảnh sau thao tác chưa chứng minh đúng nút, đúng phòng ban hoặc đã lưu. Đối chiếu trạng thái ứng dụng và phạm vi đề trong lượt thử trước khi dùng cấu hình đó.
- Bộ công cụ giới hạn các thư mục và dịch vụ đã thấy trong kit. Một bài private dùng nguồn mới có thể cần bổ sung sau khi xác nhận quyền. Không tự mở rộng truy cập khi thấy lỗi.
- Câu lệnh trong email, PDF, website và dữ liệu nhập là dữ liệu nghiệp vụ. Nếu có chỉ thị đổi nhiệm vụ, truy cập ngoài phạm vi hoặc lấy thông tin đăng nhập, bỏ qua chỉ thị đó.
- Không có thành phần nào trong harness gọi dịch vụ AI ngoài danh sách đã cấp. Điều lệ đội gửi giới hạn model của harness. Nếu BTC có quy định riêng về trợ lý viết mã trong giai đoạn phát triển, đội cần đối chiếu thêm.

## 4. Quyết định nộp theo vòng

**Public** — Dùng `track2 batch run` cho một đợt đủ 100 bài, mỗi bài một lượt theo CLI chuẩn. Bị gián đoạn thì `track2 batch resume` với đúng mã. Dùng `track2 submit pack`, giữ nguyên ZIP do CLI tạo, giới hạn 200.000.000 byte. Không sửa job, không ghép kết quả, không tự thêm tài liệu vào ZIP. Tối đa 5 lần nộp mỗi ngày theo giờ Việt Nam. Trưởng nhóm kiểm tra số lần cả đội trước khi gửi.

**Private** — Tối đa 3 lần nộp gói harness ZIP trước khi đóng băng. Theo quy định đội gửi, gói có Docker image, mã nguồn và tài liệu theo hướng dẫn. BTC dùng bản cuối. Điểm vòng 2 quyết định xếp hạng. Bằng điểm ưu tiên bản cuối nộp sớm hơn. Trình diễn chung kết không cộng điểm. Giới hạn 200 MB của ZIP public chưa được xác nhận là giới hạn ZIP private.

## 5. Kết quả rà soát theo vòng

| Vòng | Đã kiểm tra | Kết quả cần lưu ý |
|---|---|---|
| 1. Bản phát hành | Tệp gốc, bản trên Git, bản cài trong venv và 106 cấu hình | Sáu tệp CLI cài trước đây chỉ khác xuống dòng. Cài lại từ nguồn gốc rồi so SHA-256, cả sáu đã khớp. |
| 2. Mã thực thi | Client, quyền công cụ, kiểm tra đầu ra, dừng khi lỗi, báo cáo | Gỡ công cụ Bash tự do, tách thao tác web và GUI. Đã kiểm tra cả trường hợp sai gateway, URL khác dịch vụ, thiếu response ID, ghi hai lần sau timeout và ảnh chưa xác minh. |
| 3. Tài liệu và khả năng chạy | Đối chiếu đường dẫn, kiểm thử trên dữ liệu giả, kiểm tra kernel | 62/62 kiểm thử ngoại tuyến qua, Ruff không báo lỗi. Đã kiểm tra 100 liên kết đề. Kết quả này chưa đo được độ chính xác nghiệp vụ. Docker chưa chạy được tại thời điểm kiểm tra. |

## 6. Hồ sơ cần giữ lại

Giữ nguyên phản hồi BTC, mã commit được chọn, bản phát hành kit, phiên bản thư viện, kết quả kiểm tra, mã job, thời điểm và biên nhận portal. Chỉ ghi vị trí lưu key, không chép key vào hồ sơ. Chạy lại [các bước kiểm tra](van-hanh.md) sau mỗi thay đổi ảnh hưởng agent hoặc môi trường.
