# ScaleLab

Chạy [backend](../backend/README.md) và frontend trong hai terminal tại thư mục gốc.

```powershell
npm.cmd --prefix dashboard/frontend ci
npm.cmd --prefix dashboard/frontend run dev
```

- [Tổng quan](http://127.0.0.1:5173/) tự cập nhật từ API tại 127.0.0.1:8000. Nút Làm mới mở lại luồng SSE.
- [Bản mẫu](http://127.0.0.1:5173/?demo=1) dùng số liệu minh họa và khóa các tác vụ thay đổi Kubernetes. Chuyển nguồn bằng nút trên thanh đầu trang hoặc công tắc ở thanh bên.
- [Quản lý cụm](http://127.0.0.1:5173/#cluster) kiểm tra môi trường và xác nhận trước khi chạy thao tác thật. Nhật ký tác vụ lấy từ backend qua SSE.

API GET /api/metrics/{minutes} hỗ trợ 15, 30 hoặc 60 phút. Biểu đồ gồm 61 mốc từ Prometheus local. CPU tính theo core trung bình trong một phút, RAM theo GiB, RPS trung bình 30 giây. Số Pod hiện tại lấy từ Kubernetes, đường Pod Ready lấy từ Prometheus. Dấu gạch ngang biểu thị dữ liệu thiếu.

## Đọc chỉ số theo lượt

Thẻ chất lượng dịch vụ dùng lượt k6 local gần nhất đã bắt đầu tạo tải. Chọn 15, 30 hay 60 phút chỉ đổi biểu đồ. Khi chạy, P95 và tỷ lệ vi phạm được tính tạm từ các mẫu k6 đã ghi ra đĩa. Chi phí tạm tính dựa trên số replica mong muốn tại đầu mỗi khoảng 10 giây trọn vẹn, đơn giá 0,009 USD/replica-giờ. Nếu thiếu mốc hoặc dùng cổng Prometheus khác 9090, thẻ chi phí chờ kết quả cuối. Sau lượt chạy, cả ba chỉ số lấy từ báo cáo của đúng lượt đó.

Trạng thái trực tuyến thể hiện kết nối SSE với backend. Trạng thái cluster hiển thị riêng. Sau 25 giây không nhận được bản cập nhật, màn hình đánh dấu dữ liệu cũ và tự thử lại. Kết quả đã hoàn tất có ghi ngày và khung giờ để phân biệt với số liệu đang đo.

```powershell
npm.cmd --prefix dashboard/frontend test
npm.cmd --prefix dashboard/frontend run build
```
