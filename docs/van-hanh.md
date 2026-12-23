# Hướng dẫn chạy QTECH trên máy đội

## 1. Bố trí thư mục

Hướng dẫn dùng Windows với thư mục dự án trên D. Đặt môi trường Python, cache và tệp tạm bên ngoài Git. Script PowerShell đi kèm dùng thư mục runtime ở bước 2. Kiểm tra cả dung lượng ổ hệ thống và ổ chứa dữ liệu Docker.

## 2. Khởi tạo một cửa sổ PowerShell

```powershell
Set-Location -LiteralPath 'D:\VNPT-AI\VNPT-AI-QTECH'
. .\scripts\environment.ps1
Get-PSDrive -Name C,D | Select-Object Name,Free
& $py --version
```

Script đặt biến môi trường trong phiên hiện tại. `$py` là Python của đội, `$kit` là gốc kit, `$root` là gốc repo. Script không đọc khóa, thay đổi Windows hay tự khởi động Docker.

**Nếu tạo mới môi trường trên máy khác**, cài Python 3.12 trở lên và uv. Máy đội hiện dùng Python 3.13.1. Chỉ thực hiện các bước sau trong thư mục runtime mới, không ghi đè venv đang chạy.

```powershell
$run = 'D:\VNPT-AI-QTECH-runtime'
$env:UV_CACHE_DIR = Join-Path $run 'uv-cache'
$env:TMP = Join-Path $run 'tmp'
$env:TEMP = $env:TMP
New-Item -ItemType Directory -Force -Path $env:TMP | Out-Null
uv venv --python 3.13 (Join-Path $run 'venv')
. .\scripts\environment.ps1
uv pip install --python $py -r requirements-dev.txt $kit
uv pip check --python $py
```

Cài từ kit gốc bảo toàn LF. Nếu CLI cài đặt khác byte, tạo thư mục đóng gói mới ngoài repo gồm đúng `pyproject.toml` và `track2/*.py` lấy từ bản phát hành gốc, cài lại bằng `uv pip install --no-deps --reinstall --python $py <thư-mục-đóng-gói>`. Không sao chép `.env.team` vào thư mục đóng gói. Không đổi dữ liệu trong bộ đề.

Khóa riêng do đội quản lý trong `kit/.env.team`, đúng ba tên biến `VNPTAI_API_KEY`, `VNPTAI_BASE_URL`, `VNPTAI_MODELS` theo tài liệu BTC. Không dán giá trị vào lệnh, lịch sử chat, repo hoặc ảnh chụp. Giữ quyền truy cập ở tài khoản đội, SYSTEM và Administrators.

## 3. Kiểm tra theo thứ tự

### Ngoại tuyến

```powershell
& $py scripts/audit.py --team
& $py -m pytest -q
& $py -m ruff check harness scripts tests
& $py -m ruff format --check harness scripts tests
git diff --check
git status --short
```

Kiểm tra từng mã thoát. Dừng khi có lỗi. `audit.py` đối chiếu cấu hình, mã CLI, checksum, phân loại bài, phạm vi dịch vụ, cách Git và Docker loại trừ tệp, tên model và chuỗi key hiện tại trong các tệp được chọn. Nó không kiểm tra toàn bộ lịch sử Git, layer Docker, nhật ký bên thứ ba hay số lần nộp thực tế của các thành viên.

### Docker và mạng

Kit khuyến nghị từ 8 GB RAM và dung lượng trống tương ứng 30 GiB theo cách CLI tính. Đọc dung lượng trống hiện tại bằng lệnh ở mục 2. Chia cột Free cho 1.073.741.824 để đổi từ byte sang GiB. Theo dõi cả C và D trước khi cập nhật WSL, build image hay tăng số lượt đồng thời. Máy đội cần WSL 3.0.5 theo kit. Không tắt bộ lọc mạng hoặc đổi cấu hình bài để làm cho lệnh chạy qua.

Sau khi WSL phù hợp và Docker Desktop chạy ở chế độ Linux containers, kiểm tra từng bước.

```powershell
wsl.exe --version
docker version
& $py scripts/audit.py --team --kernel
```

Khi kiểm tra kernel thành công mới chuyển sang `doctor`. Lệnh BTC có thể kéo image thiếu và kiểm gateway bằng khóa đội.

```powershell
Push-Location -LiteralPath $kit
try {
    & $py -m track2 doctor
} finally {
    Pop-Location
}
```

`doctor` thành công chưa chứng minh một task mạng allowlist khởi động được. Cần chạy một ví dụ đầy đủ.

### Từ một ví dụ đến kiểm tra lặp lại

Mỗi dòng sau là một quyết định chạy riêng. Đọc kết quả của bước trước rồi mới chuyển bước. Oracle của kit chỉ dùng với examples để thử hạ tầng. Không mở mã chấm hay chép lời giải mẫu. Các dòng chạy agent tiêu thụ quota thật.

```powershell
& $py scripts/examples.py --oracle --example d2.tra-nhieu-ma.s0004
& $py scripts/examples.py --example d2.tra-nhieu-ma.s0004
& $py scripts/examples.py --attempts 1
& $py scripts/examples.py --attempts 3
```

Mục tiêu nội bộ của oracle là 1,0 theo README của kit. Nếu kết quả trống, không tính thành điểm 0 hay 1. Đọc kết quả chuẩn của Harbor. Không sửa job. Script tự tạo tên job mới. Đánh giá lại job agent đã có bằng lệnh sau, thay tên minh họa bằng tên thực.

```powershell
& $py scripts/report.py (Join-Path $kit 'jobs\example-YYYYMMDD-HHMMSS')
```

Chỉ thêm `--examples` khi job gồm đúng sáu ví dụ, ba lượt mỗi ví dụ. Mục tiêu kiểm tra này do QTECH đặt. Bài public không có điểm cục bộ. Kiểm tra GUI riêng vì bộ ví dụ không bao gồm GUI.

### Chạy bản tiếp theo sau một batch public

[after_batch.py](../scripts/after_batch.py) xếp đúng một lượt public với mã mới trên máy hiện tại. Mỗi bài dùng một lượt theo CLI, chạy tuần tự. Script chỉ đóng gói và kiểm tra ZIP tại máy. Mỗi lượt dùng quota thật của đội.

1. Nạp `scripts/environment.ps1` từ gốc dự án. Đặt `$prev` là mã batch cũ và `$next` là mã mới. Cả hai dùng [public_batch.py](../scripts/public_batch.py).
2. Chạy `& $py scripts/after_batch.py $prev $next --prepare` một lần để chốt mã nguồn đã kiểm thử. Chỉ sao chép các tệp Python của harness vào `.local/queue/<mã mới>/harness`.
3. Chạy `& $py scripts/after_batch.py $prev $next` để đợi. Khi chạy nền trên Windows, dùng `Start-Process` với `-WindowStyle Hidden`, đúng môi trường và thư mục gốc. Mở `.local/queue/<mã mới>/queue.json` để xem PID, số lượt đã xong và mốc cập nhật. Chỉ cho phép một tiến trình chờ cùng mã.
4. Trong trạng thái `waiting`, cứ 30 giây tiến trình kiểm tra trạng thái cuối của batch cũ. Sau khi wrapper cũ kết thúc các bước chạy lại và xử lý đóng gói, tiến trình đối chiếu 100 kết quả riêng biệt với danh sách của kit. Bài sai hoặc lỗi harness đã có kết quả vẫn tính là đã chạy. Nếu hết quota hoặc mã nguồn chờ bị đổi, tiến trình dừng. Khi đủ điều kiện, script dùng bản đã chốt và chuyển sang `.local/<mã mới>/tien-do.md` để theo dõi tiến độ.
5. Giữ máy thức, có mạng và Docker đang chạy. Nếu chỉ tiến trình chờ bị ngắt, chạy lại bước 3 với cùng hai mã. Nếu một batch đang chạy bị gián đoạn thì dùng `& $py scripts/public_batch.py $maBiGianDoan --resume` đúng mã đó sau khi chắc chắn tiến trình cũ đã dừng. Để hủy khi vẫn đang chờ, tạo tệp rỗng `.local/queue/<mã mới>/cancel`.

### Đọc kết quả theo tiêu chí hai vòng

- Vòng 1 chấm độ chính xác trên 100 bài public. Điểm để tham khảo. Trạng thái `finished`, số tệp và số lượt không có ngoại lệ chỉ phản ánh việc thực thi.
- Vòng 2 chấm độ chính xác 70 điểm, làm đúng cả ba lượt 20 điểm và hiệu quả token 10 điểm. Dùng các ví dụ có điểm để đo thử. Không chạy ba lượt trong một batch public.
- [report.py](../scripts/report.py) chỉ tính trung bình điểm khi mọi lượt có điểm. Tỷ lệ đúng 3/3 cần đủ ba lượt có điểm cho từng bài cùng phiên bản. Báo cáo tách token trung bình trên lượt đúng hoàn toàn và tổng chi phí mọi lượt chia cho số lượt đúng. BTC quyết định cách quy đổi thành điểm.

## 4. Khi gặp sự cố

| Dấu hiệu | Cách xử lý |
|---|---|
| Checksum hoặc dấu vân tay cấu hình sai | So lại với bộ phát hành gốc đúng release. Kiểm tra LF, tệp rác, package đã cài. Không cập nhật checksum để hợp thức hóa sai khác. |
| Unsupported allowlist hoặc không có Docker daemon | Kiểm tra WSL và Docker Desktop, chạy lại kiểm tra kernel. Không thay network_mode hoặc sửa Harbor. |
| HTTP 400, 403 | Kiểm tra tên model, địa chỉ, quyền và giới hạn ngữ cảnh. Không ghi key vào màn hình chụp lỗi. |
| 429 | Phân biệt giới hạn tốc độ với hết quota. Dừng chạy thêm khi hết quota. Không chuyển sang nhà cung cấp khác. |
| Web mất phản hồi sau khi ghi | Đọc lại đúng đối tượng trước khi quyết định thao tác tiếp. Nếu không có bằng chứng, ghi nhận chưa hoàn tất. |
| GUI thiếu ảnh hoặc không thấy trạng thái đã lưu | Chụp lại qua kênh được giao. Không mở cơ sở dữ liệu, dịch vụ nền hoặc tệp nội bộ của ứng dụng. |
| Trial thiếu response ID hoặc lỗi log | Giữ nguyên trial, xác định nguyên nhân ở code cho lần sau. Không tự tạo ID hay sửa trajectory. |

## 5. Quy trình chính thức để trưởng nhóm duyệt

Đây là mô tả thao tác, không có lệnh nào tự chạy. Chỉ dùng khi đội quyết định chạy chính thức. Từ gốc kit, giữ `PYTHONPATH` trỏ về gốc repo.

1. Chọn mã mới chưa từng chạy. Dùng `track2 batch run --batch-id <mã> --agent-import-path harness.agent:BaselineAgent -n 1`. Không thêm `-k 3`. Ghi lại commit, thời gian, số token còn lại và mã batch.
2. Nếu bị gián đoạn, dùng `track2 batch resume <mã>` của đúng batch. Giữ nguyên các lượt mà CLI giữ lại. Không thay trial bằng kết quả tốt hơn từ job khác.
3. Rà kết quả chuẩn và trajectory, rồi dùng `track2 submit pack <mã>`. Lệnh này đóng gói tại máy. Không giải nén rồi chỉnh nội dung. Không gửi nếu phát hiện key hoặc thiếu thông tin.
4. Đối chiếu giới hạn số lần nộp trên portal của cả đội. Giữ biên nhận. Private dùng quy trình riêng theo hướng dẫn BTC, xem [rà soát tuân thủ](kiem-tra-tuan-thu.md).
