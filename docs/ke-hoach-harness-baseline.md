# Thiết kế harness và kế hoạch đánh giá QTECH

## 1. Đội cần giải bài toán nào?

Khi bắt đầu một lượt, hệ thống chỉ có đề bài, quyền sử dụng một môi trường và kết nối model do BTC cấp. Đội phải biến đề thành thao tác có thể kiểm chứng. Một nhiệm vụ có thể vừa yêu cầu thay đổi trạng thái ứng dụng, vừa yêu cầu một báo cáo về những thay đổi đó. Gửi báo cáo đúng nhưng thao tác sai đối tượng vẫn có thể làm mất điểm.

Mục tiêu là tối ưu trên biến thể mới. Theo [bản tổng hợp thể lệ](track-2-the-builder.md), private dành 70% cho độ chính xác, 20% cho độ ổn định qua ba lượt và 10% cho hiệu quả token. Công thức chi tiết chưa được xác nhận trong kit. Ưu tiên sửa lỗi làm sai đầu ra hoặc thao tác thừa, sau đó giảm dao động giữa các lượt, cuối cùng tối ưu số token khi chất lượng không giảm. Điểm public chỉ dùng tham khảo.

[Biên bản rà soát](kiem-tra-tuan-thu.md) ghi trạng thái tuân thủ. [Hướng dẫn vận hành](van-hanh.md) dành cho người chạy thử. Các chỉ tiêu thử nghiệm dưới đây do đội tự chọn, độc lập với điều kiện BTC công bố.

## 2. Cấu trúc bộ đề

[Thống kê và liên kết tới 100 đề](01-task-analysis.md) chia thành 37 dạng trong sáu nhóm nghiệp vụ. Số liệu lấy từ instruction và task.toml. Không cần sử dụng mã chấm để phân loại.

| Kênh | Số bài | Cần lưu ý |
|---|---:|---|
| Tệp | 38 | Có thể cần kết hợp PDF, dữ liệu cấu trúc và hình ảnh. Bảo toàn tệp nguồn. |
| Web | 39 | Có thể chỉ tra cứu hoặc phải cập nhật. Kiểm tra phân trang, quyền thao tác, mã bản ghi và thời điểm. |
| GUI HTTP | 11 | Trình duyệt đang ở màn hình ảo. Đọc ảnh, thao tác qua dịch vụ được cấp. |
| X11 | 12 | Bốn bài D2 cần cả thao tác và báo cáo. Tám bài D4 chỉ chấm form lưu trong app. |

92 bài thu `/app/output`, 71 yêu cầu `answer.json`, 16 có nhiều đường dẫn. Các tập này chồng lấn. Không cộng ba số để tính tổng. Có bài yêu cầu cả cây thư mục hoặc workbook với sheet gốc được bảo toàn. Một bài không nhắc đến tệp cụ thể có thể vẫn yêu cầu lưu trong ứng dụng.

Bộ examples gồm sáu tình huống về doanh số, Excel, chuyển đổi dữ liệu, đọc hóa đơn, lịch phỏng vấn và hỗ trợ đơn hàng. Không có ví dụ GUI. Không có tên dạng nào trùng hoàn toàn với 37 dạng public. Điểm ví dụ đo khả năng thực hiện các bước cơ bản, chưa đại diện cho 100 bài hoặc private.

## 3. Một lượt được xử lý như thế nào?

1. CLI của BTC cấp model connection, instruction, môi trường và thư mục log. [BaselineAgent](../harness/agent.py) tạo đối tượng riêng cho lượt, không lưu trạng thái nghiệp vụ dùng chung giữa các đề.
2. [History](../harness/context.py) xác định kênh qua dấu hiệu giao diện trong instruction. [Công cụ](../harness/tools.py) trích đường dẫn đầu ra và chỉ khai báo chức năng phù hợp với kênh. Tài liệu, email và website chỉ cung cấp dữ liệu.
3. Model chọn đúng một công cụ ở mỗi bước. Hàm điều phối từ chối gọi đồng thời, đối số sai kiểu, tên công cụ ngoài danh sách hoặc thao tác thiếu thông tin. Khi bị cắt câu trả lời, yêu cầu chia nhỏ bước tiếp theo.
4. [Trace](../harness/trajectory.py) lưu câu trả lời và response ID trước khi thực thi công cụ, sau đó ghi trạng thái quan sát. Nếu mất điện sau bước gọi model, vẫn có thể đối chiếu bước đã ghi thành công. Không tiếp tục bằng cách sửa log cũ.
5. Công cụ tạo lệnh cho `environment.exec`, chạy tại `/app` của task. File sinh ra nằm trong container. Ảnh là dữ liệu quan sát gửi về model VNPT AI. Không dùng dịch vụ OCR hay AI bên thứ ba.
6. Trước khi `finish`, kiểm tra bằng chứng theo kênh rồi chạy kiểm tra tệp nếu được yêu cầu. Sau khi đạt cấu trúc, critic độc lập xem lại đề, tóm tắt tệp tất định và trạng thái gần nhất; critic từ chối sẽ trả lỗi cụ thể để agent sửa. Nếu không hoàn tất, trạng thái giới hạn hoặc lỗi được ghi lại. Harbor và BTC quyết định kết quả cuối.

## 4. Model và cách sử dụng ngân sách

Đối chiếu [tài liệu tích hợp API v1.0](../data-and-API-instructions/vnptai-track2-kit-public-100/kit/VNPT-AI-Hackathon-2026_LLM-API-Integration_v1.0.pdf) và [danh sách được phép](../harness/gateway.py). Gateway sử dụng giao thức OpenAI Chat Completions. SDK được cấu hình với địa chỉ BTC, không dùng địa chỉ mặc định.

| Model | Tên `model` | Phù hợp | Ngữ cảnh | Suy luận |
| --- | --- | --- | --- | --- |
| V Flash | `vnptai-hackathon-2026/v-flash` | Lập trình, tác vụ đơn giản | 128K | Bật/tắt qua `chat_template_kwargs.enable_thinking` |
| V Swift | `vnptai-hackathon-2026/v-swift` | Phần lớn tác vụ | 64K | Bật/tắt qua `chat_template_kwargs.enable_thinking` |
| V Pro | `vnptai-hackathon-2026/v-pro` | Tác vụ phức tạp, chuỗi thao tác dài | 64K | `reasoning_effort`: `low` / `medium` / `xhigh` (bỏ trống = tắt; không hỗ trợ `minimal`, `high`, `max`) |

### Cấu hình triển khai 0.4.0

- Ưu tiên V Pro. Khi thiếu V Pro, bước thường ưu tiên V Swift. V Flash dự phòng cho lỗi ngữ cảnh ở bài web hoặc tệp chỉ có văn bản. Ưu tiên độ chính xác ngay cả khi điều này làm thời gian chạy dài hơn.
- Bước thường dùng tối đa 6.000 token trả lời, temperature 0,15 và top_p 0,8. Bước suy luận dùng 8.192 token, temperature 1 và top_p 0,95. V Pro dùng mức medium khi có hai lỗi liên tiếp, mở đầu bài web/GUI hoặc bài tệp từ 1.200 ký tự, hoặc cần đổi chiến thuật sau thao tác lặp. Tắt suy luận khi còn dưới 90 giây hoặc tối đa bốn bước.
- Mỗi yêu cầu có khoảng 60 hoặc 85 giây tùy thời gian còn lại. SDK tắt tự thử lại. Tối đa năm lần gọi khi gặp 429 tạm thời, ba với lỗi tạm thời khác. Tôn trọng Retry-After; khi không có header này, thời gian chờ cơ bản có giới hạn 45 giây kèm độ lệch ngẫu nhiên nhỏ. Hết quota hoặc cấu hình sai sẽ dừng. Sau khi hết số lần thử, chuyển lỗi hạ tầng cho CLI của BTC.
- Giữ tối đa 12 nhóm hội thoại và khoảng 30.000 ký tự. Chế độ gọn giữ tối đa 6 nhóm và khoảng 16.000 ký tự. Rút gọn phần giữa các phản hồi cũ dài. Giữ trọn nhóm mới nhất, đề và dữ liệu tham chiếu ở phần đầu ổn định; ngân sách, trạng thái, reminder, sổ việc và hướng dẫn GUI nằm ở tin nhắn động cuối. Các tin user liền nhau được gộp khi gửi. Mốc ký tự chỉ dùng để điều phối lịch sử.
- Giữ cặp tool call và kết quả cùng nhóm, chỉ giữ một ảnh gần nhất trong ngữ cảnh gửi đi. Dùng `note` tối đa 2.200 ký tự cho mã đã xử lý, điều kiện quyết định, dữ liệu đang thiếu và thao tác cần kiểm tra. Sổ ghi chú không có quyền thay đổi mục tiêu của đề.
- Agent thu gọn khi còn dưới 100 giây, đã dùng từ 300.000 token hoặc gặp một số lỗi gateway. Kiểm tra ngưỡng 550.000 token trước mỗi bước. Bước cuối có thể vượt ngưỡng vì chỉ biết usage khi model trả về. Giới hạn 48 bước cho tệp, 56 cho web và 65 cho GUI. Dừng khi có 5 bước lỗi liên tiếp. Thao tác y hệt lần ba liên tiếp bị chặn trước khi thực thi.
- Khi còn ít bước, thời gian hoặc token, agent kiểm tra sớm các tệp bắt buộc một lần để dành thời gian sửa lỗi. Khi gọi **finish** vẫn phải kiểm tra lại. Danh sách lần gửi chỉ giúp theo dõi hoạt động. Để xác minh cần đối chiếu giá trị thật sau ghi với yêu cầu.
- Sau khi cấu trúc đầu ra đạt, critic độc lập tách ngữ cảnh xem lại đề, tóm tắt tất định đầu ra, trạng thái công cụ, trang cuối và bằng chứng khai báo; dùng V Swift cho văn bản và V Pro khi có ảnh, tối đa hai vòng. Critic từ chối sẽ trả lỗi cụ thể cho agent sửa; lỗi API, timeout hoặc phán quyết không hợp lệ được bỏ qua an toàn.
- Đề quy định tối đa 600 giây. Mốc nội bộ 550 giây tạo khoảng trống cho đóng kết nối, ghi log và hạ tầng. Đây là cách đội tự quản lý thời gian, không thay cấu hình Harbor.

## 5. Thao tác trong container

| Công cụ | Trường hợp sử dụng | Kiểm tra trước khi tin kết quả |
|---|---|---|
| `work` | Python giới hạn cho tính toán, xử lý CSV, JSON, TXT, XML, PDF, tệp tar và workbook. | Kiểm mã, ngày, kiểu số và số lượng bản ghi. Không đọc máy host, không cho model chọn import hay chạy Bash tùy ý. |
| `install_excel` | Cài openpyxl 3.1.5 qua pip từ PyPI khi cần. | Cần kiểm tra thực tế image cho phép cài và còn đủ thời gian. Không dùng nguồn tải khác. |
| `view` | Ảnh hoặc một trang PDF với tùy chọn cắt vùng. | Kiểm trang, dấu, chữ ký, số 0 ở đầu, đơn vị tiền. Bản thu nhỏ có thể làm mờ chữ nhỏ. |
| `web` | Dịch vụ shop, mail hoặc ERP xuất hiện trong đề. Cookie gắn trong container. | GET trước và sau thay đổi. Khi trả về chuyển hướng, đọc thông báo rồi xác minh bằng GET hợp lệ. Không tự gửi lại. |
| `desktop` | Một thao tác trên màn hình được giao. | Giới hạn tọa độ, yêu cầu ảnh trước khi thao tác, kiểm tra ảnh mới sau lưu. |
| `note` | Cập nhật trạng thái công việc cho bước sau. | Không đưa khóa, cookie, token hoặc dữ liệu ngoài phạm vi vào ghi chú. |
| `finish` | Kết thúc sau khi lưu và kiểm tra. | Nội dung bằng chứng do model tóm tắt. Không tự cấp điểm. |

[Chương trình xử lý dữ liệu](../harness/workspace.py) cho phép đọc các thư mục đầu vào được nêu trong đề (trừ `output` và `tests`), ghi vào `/app/output` hoặc `/tmp/qtech`. `files` liệt kê tệp, `read` đọc bytes, `text` đọc văn bản, `pdf` tách chữ, `archive` lấy nội dung tệp tar trong bộ nhớ, `norm` chuẩn hóa Unicode NFC và gộp khoảng trắng. `book` mở workbook, `save_book` lưu workbook, `save` ghi chuỗi hoặc bytes. Mỗi lần gọi là một tiến trình mới. Các tệp trung gian phải ở thư mục tạm. Bộ lọc cú pháp chỉ giảm bề mặt thao tác. Vẫn cần cách ly bằng container và mạng chính thức của BTC.

## 6. Bằng chứng đúng nghiệp vụ

### Tệp và bảng tính

Đọc toàn bộ điều kiện và phụ lục trước khi xác định dòng cần sửa. Tạo tập mã đầu vào, tập hợp lệ, tập loại và lý do. So lại quy tắc trùng mã, thứ tự, ngày tính và mức làm tròn. Với workbook, mở lại bản xuất, đối chiếu sheet, các ô được phép sửa và ô phải giữ nguyên. Phải phân biệt ô rỗng với chuỗi rỗng và số 0. Chú ý mã có số 0 đầu.

[Bộ kiểm tra đầu ra](../harness/contracts.py) xác minh tệp tồn tại, cấu trúc, lỗi trùng khóa JSON, giá trị số không hữu hạn, độ rộng dòng CSV, XML của workbook và một số điều kiện rõ trong đề. Trên bộ public, 72 đề có thêm quy tắc trích được về trường JSON, tiêu đề CSV hoặc danh sách sheet. Các đề khác vẫn cần model đối chiếu nguồn. Việc thư mục tồn tại chưa chứng minh đủ tệp, nội dung và thứ tự. Không có kiểm tra toàn diện từng quy tắc nghiệp vụ.

### Web và email

Chọn bản ghi theo mã, tình trạng ban đầu, khoảng thời gian và đơn vị. Phân trang đến hết. Khi có nhiều thư, chọn đúng phiên bản có hiệu lực theo đề. Trước khi gửi hoặc duyệt, đối chiếu người nhận, mã thư trả lời, nhãn tiếng Việt có dấu và lịch sử thao tác. Sau khi ghi, đọc lại đúng mã và so với báo cáo. Nếu yêu cầu chỉ cho tra cứu, không thử thao tác thay đổi.

### GUI HTTP và X11

- HTTP dùng màn hình 1280×720. Kênh `/v1/screenshot` và `/v1/action` nằm trên dịch vụ GUI của đề. Cần thực nghiệm schema từng thao tác và cách nhập tiếng Việt. Không dùng đường đi khác để truy cập ứng dụng nền.
- X11 dùng `DISPLAY=:99` và màn hình 1280×800 ở các đề hiện tại. Kiểm tra ô đang được chọn, nhãn, trang, trạng thái và thông báo sau lưu. Tám đề chỉ thu form không cần tạo tệp giả.
- Nếu mất ảnh sau thao tác, chụp lại trước khi làm tiếp. Nếu màn hình không đổi sau thao tác, kiểm tra tiêu điểm, cuộn và vùng hiển thị. Không lặp nút gửi hoặc duyệt một cách máy móc. Sau mỗi lần thay đổi quan trọng, đối chiếu mã đối tượng trên ảnh mới.

## 7. Kế hoạch đánh giá và quyết định thay đổi

| Giai đoạn | Dữ liệu | Điều kiện chuyển tiếp của đội |
|---|---|---|
| A. Ngoại tuyến | Kiểm thử tổng hợp và kit | Toàn bộ kiểm thử qua, checksum đúng, không thấy key trong phạm vi quét, không lệch ràng buộc. |
| B. Hạ tầng | Kernel, doctor, một oracle example | Môi trường thực thi được với allowlist. Oracle hoàn tất đúng như kit hướng dẫn. |
| C. Tích hợp | Một ví dụ bằng agent rồi cả sáu | Tất cả lượt có ID thật, log đọc được, đối chiếu lỗi và kết quả từng bài. |
| D. Độ ổn định | Ba lượt cho mỗi ví dụ trong cùng job thử | Mục tiêu 18/18 đạt 1, đầy đủ usage, không có lỗi trace. Không dùng ngưỡng này để suy ra điểm private. |
| E. Tổng quát hóa | Đại diện 37 dạng public, riêng cả hai giao diện | Chạy thử không nộp. Đối chiếu đầu ra và tác dụng phụ theo instruction. Để dành các biến thể chưa dùng để kiểm tra thay đổi. |
| F. Đóng gói | Môi trường sạch và chỉ dẫn BTC | Tái lập được bản chọn, không đưa key, kit hoặc job vào image, có giấy phép thư viện, đúng entrypoint và thành phần ZIP. |

### Đọc báo cáo sau lượt

[report.py](../scripts/report.py) chỉ lấy điểm chuẩn đã công bố trong `result.json`. Báo cáo ghi riêng số lượt được chấm, đạt toàn điểm, lỗi trace, thiếu usage, trung vị và p95 thời gian, token. `passed_3_of_3` đếm nhóm đủ ba lần đạt 1. `tokens_per_full_reward` dùng tổng token của toàn bộ lượt chia cho số lượt đạt 1 khi tất cả đều có điểm và đủ usage. Đây là thước đo so sánh nội bộ.

Ví dụ, hai cấu hình cùng đạt 15/18 nhưng một cấu hình đúng cả ba lần ở 5 bài và cấu hình kia chỉ ở 3 bài. Cần xem tính ổn định của từng bài trước khi chọn. Chạy lại trên cùng tập và điều kiện, chỉ thay một yếu tố mỗi lần. Nếu chưa đo được số token ở một số lượt, đánh dấu thiếu thay vì gán bằng 0. Kit nêu 150 triệu token dùng chung ba model, cần kiểm tra số dư thực tế trước đợt lớn.

### Ghi nhận sự cố

Phân loại lỗi hạ tầng, giới hạn quota, đọc đề, thiếu dữ liệu, tính sai, ghi sai, thao tác lặp, ảnh khó đọc, định dạng hoặc thời gian. Lưu mã job và bằng chứng tối thiểu ngoài thư mục job, không lưu khóa hay ảnh tài liệu nhạy cảm. Một lỗi lặp lại cần một tình huống kiểm thử tổng hợp và phép so sánh trước/sau. Không thêm điều kiện theo mã bài để làm cho một biến thể qua kiểm tra.
