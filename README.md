# QTECH · VNPT AI Hackathon 2026 · Track 2

Đội xây dựng chương trình điều phối các model VNPT AI làm việc trong môi trường Docker do BTC cấp. Kết quả cần được lưu vào tệp hoặc vào ứng dụng của bài. Chữ `finished` chỉ là trạng thái nội bộ.

**Trạng thái hiện tại** — Bản phát triển, chưa đủ bằng chứng để nộp. Đã đối chiếu kit `public-100` và chạy kiểm thử ngoại tuyến. Chưa có điểm thực nghiệm của agent. Chưa xác nhận cách đóng gói vòng 2. Đọc [biên bản rà soát](docs/kiem-tra-tuan-thu.md) trước khi chạy.

| Nhu cầu | Tài liệu |
|---|---|
| Kiểm tra điều cấm, phạm vi và điểm cần hỏi BTC | [Rà soát tuân thủ](docs/kiem-tra-tuan-thu.md) |
| Phân biệt vòng public và private | [Quy định Track 2](docs/track-2-the-builder.md) |
| Xem từng dạng và biến thể | [37 dạng, 100 bài public](docs/01-task-analysis.md) |
| Hiểu cách agent làm việc và tiêu chí đánh giá | [Thiết kế và kế hoạch kiểm thử](docs/ke-hoach-harness-baseline.md) |
| Chạy thử, khắc phục lỗi, chuẩn bị đóng gói | [Hướng dẫn vận hành](docs/van-hanh.md) |
| Kiểm tra đúng lệnh BTC | [README của kit](data-and-API-instructions/vnptai-track2-kit-public-100/kit/README.md) |

## Kiểm tra nhanh trên máy đội

Từ PowerShell, chạy trong thư mục dự án trên ổ D. Đoạn này chỉ kiểm tra tại chỗ. Không gọi model, tạo job hay nộp bài.

```powershell
Set-Location -LiteralPath 'D:\VNPT-AI\VNPT-AI-QTECH'
. .\scripts\environment.ps1
& $py scripts/audit.py --team
& $py -m pytest -q
& $py -m ruff check harness scripts tests
```

Cài mới hoặc chưa có cấu hình đội thì xem [hướng dẫn vận hành](docs/van-hanh.md). Có thể bỏ `--team` để kiểm tra kit và mã nguồn khi chưa có key.

## Ranh giới mã nguồn

- [BaselineAgent](harness/agent.py) được nạp bằng `harness.agent:BaselineAgent`. Mỗi lượt có lịch sử, bộ công cụ và log riêng.
- [Cổng model](harness/gateway.py) giới hạn gateway và danh sách model. [Công cụ](harness/tools.py) chỉ tương tác với container qua `environment.exec`.
- [Thao tác dữ liệu](harness/workspace.py) và [kiểm tra đầu ra](harness/contracts.py) chạy trong bài. [Trajectory](harness/trajectory.py) ghi vào thư mục log Harbor cấp.
- `scripts/` và `tests/` của QTECH phục vụ phát triển. Không đưa kit, job, khóa, kết quả mẫu hoặc tài liệu phân tích đề vào Docker image của harness.
- [Dockerfile](Dockerfile) hiện chỉ kiểm tra khả năng import. Chưa có xác nhận rằng đây là entrypoint BTC dùng ở vòng 2.

Không sửa tệp phát hành của BTC hoặc job đã chạy. Không ghép trial, chỉnh điểm hay điền response ID bằng tay. Tất cả lệnh nộp bài do đội quyết định sau khi kiểm tra điều kiện của từng vòng.
