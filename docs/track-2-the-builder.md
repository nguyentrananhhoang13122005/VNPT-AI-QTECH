# VNPT AI Hackathon 2026 – Sovereign Intelligence, NOW!

## Track 2 – The Builder · Nội dung và quy định

> Nguồn: https://vnptai.io/sovereign-intelligence-now (truy cập 22/12/2026)
> Portal thi: https://hackathon.vnptai.io
>
> Tài liệu này tổng hợp thể lệ, không xác nhận tình trạng của mã đang chạy. Xem [biên bản tuân thủ QTECH](kiem-tra-tuan-thu.md) và [hướng dẫn CLI của BTC](../data-and-API-instructions/vnptai-track2-kit-public-100/kit/README.md). Đối chiếu lại thông báo trên portal trước khi nộp.

---

## 1. Tổng quan

Track 2 – The Builder đánh giá năng lực xây dựng **hệ thống AI Agent có khả năng tự chủ thực hiện các nhiệm vụ thực tế trên môi trường máy tính**.

Đội thi xây dựng **Harness** — hệ thống điều phối AI Agent — sử dụng mô hình AI của VNPT AI kết hợp với các công cụ được cung cấp để:

- Phân tích yêu cầu
- Lập kế hoạch
- Thực hiện các thao tác
- Hoàn thành nhiệm vụ nhiều bước một cách tự động

### Thông tin chung

| Hạng mục | Nội dung |
| --- | --- |
| Tên cuộc thi | VNPT AI Hackathon – Sovereign Intelligence, NOW! |
| Đơn vị tổ chức | VNPT AI (Công ty Công nghệ thông tin VNPT) |
| Đối tác | VNPT Cloud, AWS, G-AsiaPacific, MoMo, DayUp |
| Tổng giải thưởng | 1.5 tỷ đồng |
| Hình thức | Thi online qua portal, chấm tự động bằng grader |

---

## 2. Mô hình nhiệm vụ (Task)

### 2.1. Mô tả nhiệm vụ

- Mỗi nhiệm vụ được mô tả **bằng tiếng Việt**.
- Mỗi nhiệm vụ được thực hiện trong một **Docker container riêng biệt**.
- Tùy đặc thù nhiệm vụ, môi trường thực thi có thể bao gồm:
  - Ứng dụng web
  - Tệp dữ liệu
  - Hình ảnh
  - Tài liệu PDF
  - Giao diện đồ họa (GUI)

### 2.2. Cơ chế thực thi

Harness tiếp nhận đề bài, điều phối mô hình AI và các công cụ để tự động thực hiện các thao tác như:

- Chạy lệnh shell
- Đọc và xử lý tệp
- Phân tích hình ảnh
- Tương tác với ứng dụng web
- Thao tác trên giao diện đồ họa

### 2.3. Kết quả thực thi

- Harness phải **tạo ra và lưu kết quả trực tiếp trong môi trường thực thi**, đáp ứng các yêu cầu cụ thể của từng nhiệm vụ.
- Ví dụ: tệp đầu ra tại thư mục `/app/output` hoặc dữ liệu đã được cập nhật trên ứng dụng web.

### 2.4. Cơ chế đánh giá

- Grader đánh giá dựa trên **kết quả thực tế được tạo ra trong môi trường thực thi**.
- Nội dung phản hồi hoặc thông báo hoàn thành nhiệm vụ do Harness tạo ra **không được sử dụng làm căn cứ chấm điểm**.

---

## 3. Quy định công nghệ & phạm vi

### 3.1. Mô hình AI

- Mọi yêu cầu gọi mô hình **phải đi qua gateway của BTC** bằng API key của đội.
- Đội được lựa chọn và kết hợp các mô hình trong danh sách **3 mô hình VNPT AI** do BTC cung cấp.
- **Không được sử dụng mô hình khác** ngoài danh sách.

### 3.2. Thời gian và kết nối

- Mỗi lượt chạy một nhiệm vụ có **tối đa 10 phút**.
- Hết thời gian, grader đánh giá kết quả tại thời điểm dừng. Với bài chỉ chấm form, lưu ngay trong ứng dụng theo đề.
- Container nhiệm vụ **chỉ được kết nối** đến:
  - Các dịch vụ phục vụ nhiệm vụ
  - Kho gói phần mềm được cho phép (pip, apt)

### 3.3. Nộp bài

- **Vòng 1:** nộp kết quả tối đa **5 lần/ngày** theo giờ Việt Nam.
- **Vòng 2:** nộp gói harness dạng **ZIP** tối đa **3 lần** trước thời hạn chốt bài (đóng băng phiên bản), với đầy đủ:
  - Docker image
  - Mã nguồn
  - Tài liệu theo hướng dẫn
- BTC sử dụng **bài nộp cuối cùng**.

### 3.4. Xếp hạng và xét giải

- Thứ hạng chung cuộc và kết quả xét giải được chốt theo **tổng điểm vòng 2**.
- Nếu bằng điểm: đội nộp phiên bản cuối cùng **sớm hơn** được xếp trên.
- Phần thuyết trình và trình diễn tại chung kết **không tính điểm**, không làm thay đổi thứ hạng.

### 3.5. Hành vi dẫn đến bị loại

- Sử dụng mô hình ngoài danh sách
- Truy cập mạng ngoài phạm vi cho phép
- Thay đổi giới hạn hoặc cấu hình chuẩn
- Đọc hay can thiệp bộ chấm (grader)
- Cài sẵn lời giải cho từng nhiệm vụ

---

## 4. Lộ trình cuộc thi (Track 2)

| Ngày | Sự kiện |
| --- | --- |
| 22/12/2026 | Khai mạc / Mở cổng nộp bài |
| 30/12/2026 | Đóng cổng đăng ký / nộp bài |
| 31/12/2026 | BTC nhận Docker (00:00 – 23:59) |
| 01/01/2027 | Chạy Private Test |
| 04/01/2027 | Công bố kết quả |
| 07/01/2027 | Đêm chung kết |

> Lưu ý: trang chính thức có một mục ghi "Đêm Chung Kết (30/12/2026)", không khớp với lịch tổng thể. Lịch tổng thể và mốc công bố 04/01/2027 cho thấy chung kết diễn ra ngày 07/01/2027.

---

## 5. Vòng 1 – Test the limit

### 5.1. Nhiệm vụ

Trong giai đoạn **Public Test**, các đội phát triển, kiểm thử và tối ưu giải pháp trên bộ nhiệm vụ công khai do BTC cung cấp:

- **Tiếp nhận tài nguyên:** BTC cung cấp bộ công cụ dòng lệnh (`track2`), bộ **100 nhiệm vụ công khai** (Public Test Set) và các nhiệm vụ mẫu đi kèm bộ chấm điểm.
- **Phát triển và kiểm thử:** đội xây dựng, hoàn thiện và tối ưu Harness trên môi trường của đội, **không giới hạn số lần chạy thử**.
- **Nộp bài đánh giá:** tối đa **5 lần/ngày**. Mỗi bài nộp phải là kết quả của một đợt thực thi đầy đủ 100 nhiệm vụ thuộc Public Test Set, trong đó mỗi nhiệm vụ chỉ được thực thi **01 lượt** trong cùng đợt chạy.

### 5.2. Yêu cầu đầu ra

1. **Thực thi nhiệm vụ:** dùng công cụ dòng lệnh `track2` để chạy Harness trên toàn bộ 100 nhiệm vụ công khai, mỗi nhiệm vụ 01 lượt trong cùng một đợt chạy.
2. **Đóng gói kết quả:** dùng `track2 submit pack` để đóng gói kết quả thành một tệp ZIP theo cấu trúc và định dạng của BTC.
3. **Nộp bài** qua portal. ZIP public do CLI tạo từ đúng một job, tối đa 200 MB. Khi có gián đoạn, dùng `track2 batch resume` cho cùng mã. Không ghép hoặc chỉnh sửa kết quả.
4. **Báo cáo kỹ thuật** được nhắc đến trong thông tin vòng thi với giới hạn 5 trang. Cần đối chiếu Instruction trên portal về kênh và hạn gửi riêng. Không tự chèn báo cáo vào gói ZIP kết quả của CLI.

### 5.3. Kết quả

- Các đội xem trực tiếp kết quả trên leaderboard.
- Trong vòng **24 giờ** kể từ khi kết thúc vòng 1, đội phải gửi đầy đủ tài liệu theo mục "Yêu cầu đầu ra". Không gửi đúng hạn sẽ **tự động bị loại**.

### 5.4. Tiêu chí đánh giá

- Thang điểm: **100 điểm**
- **Độ chính xác (100%):** mức độ hoàn thành đúng yêu cầu trên 100 nhiệm vụ công khai.
- Điểm vòng 1 **chỉ dùng để tham khảo**, không tính vào kết quả xét giải.

---

## 6. Vòng 2 – Beyond the limit

### 6.1. Nhiệm vụ

- **Thời gian nhận Docker:** từ 00:00 tới hết 23:59 ngày 31/12/2026.
- **Mục đích:** đánh giá chính thức và xếp hạng chung cuộc trên bộ nhiệm vụ Private, gồm:
  - Biến thể mới của các dạng nhiệm vụ public
  - Các dạng nhiệm vụ hoàn toàn mới

### 6.2. Tiêu chí đánh giá (100 điểm)

| Tiêu chí | Trọng số | Mô tả |
| --- | --- | --- |
| Độ chính xác | 70% | Mức độ hoàn thành đúng yêu cầu trên bộ đề ẩn |
| Độ ổn định | 20% | Khả năng hoàn thành đúng cùng một nhiệm vụ qua cả 3 lượt chạy |
| Hiệu quả sử dụng token | 10% | Mức tiết kiệm token cho mỗi nhiệm vụ hoàn thành (token là đơn vị đo độ dài nội dung đầu vào và đầu ra của mô hình) |

### 6.3. Kết quả

- Ngày **04/01/2027**, BTC công bố kết quả đánh giá Private Test và chọn **Top 03** đội xuất sắc nhất vào Đêm chung kết.

### 6.4. Lưu ý về bài nộp vòng 2

- Gói harness dạng ZIP, tối đa 3 lần nộp trước hạn chót.
- Bao gồm Docker image, mã nguồn, tài liệu theo hướng dẫn.
- BTC dùng bài nộp cuối cùng; bằng điểm thì ưu tiên đội nộp bản cuối sớm hơn.

---

## 7. Đêm chung kết

### 7.1. Hình thức & nội dung

- Công bố leaderboard final.
- Top 03 pitching:
  - Tổng quan giải pháp (logic xử lý)
  - Showcase phương pháp dưới dạng tác vụ Computer Use
  - Hướng phát triển trong tương lai
- Các đội trình bày kiến trúc harness, khả năng áp dụng cho nhiều nhiệm vụ và bài học kinh nghiệm.

### 7.2. Cơ hội & đặc quyền

- **03 suất thực tập tại VNPT** cùng cơ hội trở thành nhân sự chính thức.

---

## 8. Đối tượng dự thi

- Các cá nhân hoặc tổ chức đều có thể đăng ký tham gia.
- Đội thi có ít nhất **một thành viên đang sinh sống, học tập hoặc làm việc tại Việt Nam**.
- Tất cả thành viên đều **từ đủ 18 tuổi trở lên**, không phân biệt quốc tịch.
- Người tham gia có thể thi **theo cá nhân** hoặc **theo nhóm tối đa 5 thành viên**, trong đó có một trưởng nhóm đại diện liên hệ chính thức.
- Đội thi **không được thay đổi thành viên** sau khi BTC xác nhận đăng ký.

---

## 9. Giải thưởng Track 2

| Giải | Tiền mặt | Voucher VNPT AI | Voucher VNPT Cloud |
| --- | --- | --- | --- |
| Giải Nhất | 150.000.000 VNĐ | 150.000.000 VNĐ | 60.000.000 VNĐ |
| Giải Nhì | 100.000.000 VNĐ | 100.000.000 VNĐ | 40.000.000 VNĐ |
| Giải Ba | 50.000.000 VNĐ | 50.000.000 VNĐ | 30.000.000 VNĐ |

- Ngoài ra: **03 suất thực tập tại VNPT** (cơ hội trở thành nhân sự chính thức).
- Tổng giá trị giải thưởng toàn cuộc thi: **1.5 tỷ đồng** (gồm tiền mặt, hiện vật và đặc quyền công nghệ).

---

## 10. Quy tắc ứng xử & sở hữu trí tuệ

### 10.1. Tuân thủ pháp luật và quy chuẩn văn hóa

- Mọi nội dung, sản phẩm và phát biểu trong khuôn khổ cuộc thi phải tuân thủ quy định pháp luật Việt Nam và không vi phạm thuần phong mỹ tục.
- Nghiêm cấm sử dụng dữ liệu vi phạm quyền riêng tư, dữ liệu cá nhân chưa được phép, hoặc chứa nội dung liên quan đến chính trị, tôn giáo, phân biệt giới tính, chủng tộc.
- Trường hợp sử dụng dữ liệu người dùng thực tế phải có biện pháp ẩn danh, bảo mật thông tin đầy đủ theo **Nghị định 13/2023/NĐ-CP** về bảo vệ dữ liệu cá nhân và các quy định liên quan.

### 10.2. Sở hữu trí tuệ

- Không được sao chép, sử dụng trái phép mã nguồn, tài nguyên, thư viện, mô hình hoặc ý tưởng từ bên thứ ba mà chưa có sự cho phép bằng văn bản.
- Nếu sử dụng phần mềm mã nguồn mở, thí sinh phải ghi rõ giấy phép sử dụng (license) và tuân thủ đúng điều khoản đi kèm.

### 10.3. Quyền sở hữu và khai thác

- Đội thi giữ toàn quyền sở hữu trí tuệ đối với sản phẩm, mã nguồn và ý tưởng do chính mình phát triển trong cuộc thi.
- BTC và VNPT AI (Công ty Công nghệ thông tin VNPT) **không sở hữu mã nguồn**, tuy nhiên có quyền:
  - Giới thiệu, trưng bày, truyền thông về sản phẩm/dự án của đội trong khuôn khổ cuộc thi và hoạt động truyền thông kèm theo.
  - Ưu tiên ký kết hợp đồng hợp tác/triển khai với các đội có sản phẩm, mô hình hoặc giải pháp nổi bật, có tiềm năng ứng dụng thực tế. Trong trường hợp hợp tác triển khai sau cuộc thi, hai bên sẽ ký thỏa thuận riêng về bản quyền, quyền sử dụng và quyền thương mại (nếu có).

### 10.4. Ứng xử và đạo đức thi đấu

- Tôn trọng BTC, Ban giám khảo, đội thi khác và môi trường chung.
- Không sử dụng công cụ gian lận (gian lận kết quả test, gian lận mô hình, can thiệp hệ thống chấm điểm...). Nếu vi phạm, đội thi sẽ bị hủy tư cách tham gia và thu hồi giải thưởng (nếu có).
- Mọi tranh chấp, khiếu nại do BTC xem xét và quyết định cuối cùng.

---

## 11. Thông tin liên hệ

- **Địa chỉ:** Tòa nhà VNPT, 57A Huỳnh Thúc Kháng, phường Láng, TP. Hà Nội
- **Điện thoại:** 088 956 1166
- **Email:** vnptai@vnpt.vn
- **Website:** https://vnptai.io
- **Trang cuộc thi:** https://vnptai.io/sovereign-intelligence-now
- **Portal đăng ký/thi:** https://hackathon.vnptai.io
