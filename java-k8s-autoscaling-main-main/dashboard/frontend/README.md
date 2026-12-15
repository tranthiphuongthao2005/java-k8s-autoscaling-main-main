# ScaleLab

Xem [hướng dẫn demo, chạy CLI và xử lý sự cố](../README.md). Giao diện hỗ trợ bàn phím, giảm chuyển động theo cài đặt hệ thống và tải các trang cấu hình, benchmark, kết quả khi mở.

Chạy [backend](../backend/README.md) và frontend trong hai terminal tại thư mục gốc.

```powershell
npm.cmd --prefix dashboard/frontend ci
npm.cmd --prefix dashboard/frontend run dev
```

- [Tổng quan](http://127.0.0.1:5173/) tự cập nhật từ API tại 127.0.0.1:8000. Nút Làm mới mở lại luồng SSE.
- [Bản mẫu](http://127.0.0.1:5173/?demo=1) dùng số liệu minh họa và khóa các tác vụ thay đổi Kubernetes. Chuyển nguồn bằng nút trên thanh đầu trang hoặc công tắc ở thanh bên.
- [Quản lý cụm](http://127.0.0.1:5173/#cluster) kiểm tra môi trường và xác nhận trước khi chạy thao tác thật. Nhật ký tác vụ lấy từ backend qua SSE.

## Chuẩn bị một lượt thực nghiệm

1. Mở [Chính sách](http://127.0.0.1:5173/#policies). Dấu chọn là chính sách cho bản nháp. Nhãn “Đang chạy” lấy từ API của cluster hoặc dữ liệu minh họa khi bật chế độ mẫu. Mỗi chính sách giữ bộ thông số riêng.
2. Mở [Thiết kế tải](http://127.0.0.1:5173/#experiment). Burst, Periodic và Ramp mặc định theo `load-tests/test.js`. Khi đổi tổng thời lượng, các mốc được làm tròn đến giây và giữ nguyên tổng thời gian. Custom cho phép thêm hoặc xóa giai đoạn, đặt thời gian và RPS cuối mỗi đoạn. Đặt RPS cuối bằng RPS đầu đoạn để giữ tải ổn định.
3. Đọc biểu đồ tuyến tính theo giây. Số request dự kiến là diện tích dưới đường RPS làm tròn, có thể khác số request k6 hoàn thành. Chỉnh CPU work và ba ngưỡng SLO rồi tải JSON để xem cấu hình. Tỷ lệ phần trăm được đổi thành tỷ lệ thập phân khi xuất.

Thông số hợp lệ tự lưu trong localStorage theo từng chế độ thật và mẫu của cùng trình duyệt, cùng origin. Chuyển trang khi nhập sai sẽ bỏ các sửa đổi chưa hợp lệ. Đặt lại trên trang Chính sách chỉ khôi phục phương án đã chọn. Đặt lại trên trang Thiết kế tải khôi phục mẫu đã chọn, CPU work và SLO.

Các giới hạn của trình soạn thảo là lựa chọn cho cụm lab. Pod từ 1–10, CPU mục tiêu 1–100%, mục tiêu RPS/Pod từ 0,1–100, ổn định 0–3600 giây. Forecast có 2–13 mẫu cách nhau 10 giây trong cửa sổ 120 giây và dự báo trước 1–120 giây. Tải ban đầu 1–100 RPS, đỉnh cao hơn tải nền và tối đa 100 RPS. Custom có 1–12 đoạn với tải cuối 0–100 RPS. Tổng thời lượng 20–180 giây, CPU work 1–2000 ms, P95 1–60000 ms, hai tỷ lệ 0,01–100%.

## Chạy và dừng

Chọn dữ liệu thật và kiểm tra cụm đã kết nối. Trong **Thiết kế tải**, nhấn **Bắt đầu thực nghiệm** rồi kiểm tra chính sách, thời lượng, đỉnh tải và xác nhận. Bản nháp chỉ được áp dụng lên cụm khi xác nhận. Các nút chạy bị khóa trong chế độ mẫu.

Backend đưa dịch vụ về 1 Pod, chờ tải ổn định, kích hoạt chính sách đã chọn và kiểm tra chỉ có một bộ điều khiển trước khi gọi k6. Tổng thời lượng tải không bao gồm thời gian chuẩn bị và tổng hợp. Có thể mở nhật ký, theo dõi giai đoạn tải và xem biểu đồ 15 phút. Tải lại trang hoặc mở lại Thiết kế tải để kết nối với lượt đang chạy trong cùng phiên backend.

**Dừng thực nghiệm** cần xác nhận. Backend ngừng tiến trình k6 của lượt đó, khôi phục chính sách và số replica trước lượt, rồi mới mở khóa. Trong lúc tổng hợp kết quả không thể yêu cầu dừng nữa. Khi kết thúc bình thường, kể cả trượt SLO, chính sách thử nghiệm vẫn hoạt động. Hãy đợi thông báo cuối trước khi chuyển sang lượt khác.

Chọn **Về cấu hình** để chuẩn bị lượt tiếp. Xem cấu hình thực tế và tệp kết quả trong `results/dashboard/` theo ID lượt. Xem [biên bản kiểm thử Phase 4](../docs/phase4-verification.md).

API GET /api/metrics/{minutes} hỗ trợ 15, 30 hoặc 60 phút. Biểu đồ gồm 61 mốc từ Prometheus local. CPU tính theo core trung bình trong một phút, RAM theo GiB, RPS trung bình 30 giây. Số Pod hiện tại lấy từ Kubernetes, đường Pod Ready lấy từ Prometheus. Dấu gạch ngang biểu thị dữ liệu thiếu.

## Đọc chỉ số theo lượt

Thẻ chất lượng dịch vụ dùng lượt k6 local gần nhất đã bắt đầu tạo tải. Chọn 15, 30 hay 60 phút chỉ đổi biểu đồ. Khi chạy, P95 và tỷ lệ vi phạm được tính tạm từ các mẫu k6 đã ghi ra đĩa. Chi phí tạm tính dựa trên số replica mong muốn tại đầu mỗi khoảng 10 giây trọn vẹn, đơn giá 0,009 USD/replica-giờ. Nếu thiếu mốc hoặc dùng cổng Prometheus khác 9090, thẻ chi phí chờ kết quả cuối. Sau lượt chạy, cả ba chỉ số lấy từ báo cáo của đúng lượt đó.

Trạng thái trực tuyến thể hiện kết nối SSE với backend. Trạng thái cluster hiển thị riêng. Sau 25 giây không nhận được bản cập nhật, màn hình đánh dấu dữ liệu cũ và tự thử lại. Kết quả đã hoàn tất có ghi ngày và khung giờ để phân biệt với số liệu đang đo.

```powershell
npm.cmd --prefix dashboard/frontend test
npm.cmd --prefix dashboard/frontend run build
```

### Kết quả và lịch sử

Trong chế độ dữ liệu thật, mở [Kết quả](http://127.0.0.1:5173/#results) để lọc bảng trung vị và chọn nhóm. Mở [Lịch sử](http://127.0.0.1:5173/#history) để xem cả lượt lỗi hoặc hủy. Chọn mã lượt để tải file gốc và đọc nhật ký. Với benchmark, nhật ký thuộc cả đợt. Mỗi lượt có plan đầy đủ có thể chạy lại thành một lượt đơn mới sau khi xác nhận.

**Nhập JSON** nhận từng file `*-results.json` của runner có run_id, trạng thái, số đo, cờ SLO và giả định chi phí. Không dùng file summary của k6 hoặc comparison.json đã tổng hợp. Nguồn JSON nhập hiển thị thời điểm nhập. Mã lượt trùng bị từ chối.

Tại **So sánh và xếp hạng**, chọn mẫu tải và đợt từ danh sách. Bộ lọc chính sách giới hạn các đợt có thể chọn, biểu đồ vẫn hiển thị mọi chính sách tương thích trong đợt. Chọn tên chính sách ở phần xếp hạng để kiểm tra các lượt. Dấu gạch ngang chỉ dữ liệu thiếu. Mức tiết kiệm âm cho biết chi phí cao hơn HPA CPU.

Trong [Kết quả](http://127.0.0.1:5173/#results), chọn CSV, JSON hoặc PDF ở đầu trang để lấy toàn bộ nhóm hợp lệ, kể cả ngoài bộ lọc. Để xuất riêng bộ đang chọn, dùng ba nút trong phần **So sánh và xếp hạng**. JSON tổng hợp chứa nhiều lượt và không dùng trực tiếp với chức năng nhập một file kết quả. Có thể tải từng file gốc ở Lịch sử.

### Quan sát hồi phục

Ở [Thiết kế tải](http://127.0.0.1:5173/#experiment), mở **Đo hồi phục sau tải**, chọn 60, 120 hoặc 180 giây. Mặc định tắt để giữ nguyên thời lượng chạy cũ. Với benchmark, bật **Dùng cấu hình đã lưu**. Mỗi lượt sẽ chờ hết cửa sổ quan sát trước khi nghỉ giữa lượt.

Mở mã lượt trong [Lịch sử](http://127.0.0.1:5173/#history) để xem biểu đồ, bảng mẫu và tải **Hồi phục JSON**. Mốc tô màu bắt đầu khi k6 dừng. Độ trễ thu hồi tính từ khi tải bắt đầu giảm nên có thể dài hơn phần thời gian sau k6. Dấu gạch ngang biểu thị chưa đo được. CSV, JSON và PDF tách chi phí sau tải khỏi chi phí dùng để so sánh. Có thể bỏ qua phần quan sát của lượt đơn đang hồi phục mà vẫn giữ kết quả k6.

### Fixed Replicas và Stress

- Vào **Chính sách → Fixed Replicas** để chọn 1–5 Pod, mặc định 2. Dashboard tạm tắt các bộ co giãn trong lượt này và khôi phục chính sách trước đó sau khi thu số liệu.
- Vào **Thiết kế tải → Stress** để đặt RPS nền và đỉnh. Năm giai đoạn giữ nền, tăng đến mức giữa, tăng đến đỉnh, giữ đỉnh và giảm về nền. Mặc định 2–12 RPS trong 100 giây. Giới hạn 20 RPS, 20–120 giây, CPU work 1–200 ms/yêu cầu.
- Trong **Benchmark**, bật **Thực nghiệm mở rộng** để chọn riêng các chính sách và mẫu tải cần so sánh. Mặc định 4 chính sách × Stress × 3 lần. Muốn đo Fixed cùng các chính sách trên Burst, bỏ Stress và chọn Burst trong chính đợt mở rộng đó. Bật **Dùng cấu hình đã lưu** nếu đã chỉnh thông số. Tắt mở rộng để trở về bộ chính sách và mẫu tải gốc.
- Trong **Kết quả** hoặc **Lịch sử**, chọn **Chỉ mở rộng** để xem cả các chính sách đối chứng của đợt mở rộng. Dùng nút xuất của bộ so sánh để tải riêng báo cáo đó. Xuất toàn bộ vẫn bao gồm mọi nhóm.

### Kiểm tra dự báo RPS

Mở [Lịch sử](http://127.0.0.1:5173/#history), lọc **Forecast**, chọn mã lượt và xem **Độ chính xác dự báo**. Đường liền biểu diễn RPS đo bằng Prometheus. Đường đứt biểu diễn dự báo đã dịch đến thời điểm đích. Mở bảng đối chiếu hoặc tải **Dự báo JSON** để kiểm tra từng mẫu. Hai chỉ số sai số có đơn vị RPS, càng nhỏ càng tốt.

Chọn thời lượng tải dài hơn khoảng dự báo, chừa thêm vài chu kỳ lấy mẫu 10 giây. Các lượt cũ và báo cáo JSON nhập riêng có thể thiếu chuỗi dự báo. Không thể suy ra MAE hay RMSE chỉ từ báo cáo tổng hợp của k6.

### Benchmark

Mở [Benchmark](http://127.0.0.1:5173/#benchmark). Mặc định chạy 3 chính sách × 3 mẫu × 3 lần, mỗi lượt 140 giây, nghỉ 60 giây giữa lượt. Tổng cộng 89 phút cộng thời gian chuẩn bị, ổn định và thu thập. Chọn **Dùng cấu hình đã lưu** để lấy thông số từ Chính sách và Thiết kế tải khi mở trang. Có thể chọn thêm Custom, lặp 1–10 lần và nghỉ 0–600 giây.

Sau xác nhận, backend giữ khóa khi chạy và trong thời gian nghỉ. Đóng trang vẫn chạy tiếp. Xem **Nhật ký** để tra mã lượt trong `results/dashboard/`. Dùng danh sách đợt để xem lại benchmark gần đây.

- **Tạm dừng sau lượt** cho phép lượt hiện tại hoàn tất. Trong thời gian nghỉ, thao tác có hiệu lực ngay. **Tiếp tục** chạy các lượt còn chờ, tính lại khoảng nghỉ trước lượt kế tiếp.
- **Dừng đợt** yêu cầu hủy tải và dọn dẹp. Kết quả đã thu vẫn được giữ. Khi đã thu thập kết quả, lượt hiện tại có thể hoàn tất trước khi dừng.
- **Chạy lại lượt** chỉ chạy ô lỗi, bị hủy hoặc gián đoạn với cấu hình gốc. Sau khi thành công, nhấn **Tiếp tục** nếu còn lượt chờ. Trượt SLO vẫn là kết quả hợp lệ.
- SQLite lưu hàng đợi. Sau sự cố backend, kiểm tra cụm và đảm bảo tiến trình k6 cũ đã kết thúc trước khi chạy lại. Backend không tự phát tải khi khởi động.
