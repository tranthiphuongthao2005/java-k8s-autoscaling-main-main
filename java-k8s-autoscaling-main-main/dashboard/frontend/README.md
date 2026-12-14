# ScaleLab

Chạy [backend](../backend/README.md) và frontend trong hai terminal tại thư mục gốc.

```powershell
npm.cmd --prefix dashboard/frontend ci
npm.cmd --prefix dashboard/frontend run dev
```

- [Tổng quan](http://127.0.0.1:5173/) đọc API tại 127.0.0.1:8000. Dùng nút Làm mới để lấy số liệu mới.
- [Bản mẫu](http://127.0.0.1:5173/?demo=1) dùng số liệu minh họa và khóa các tác vụ thay đổi Kubernetes. Chuyển nguồn bằng nút trên thanh đầu trang hoặc công tắc ở thanh bên.
- [Quản lý cụm](http://127.0.0.1:5173/#cluster) kiểm tra môi trường và xác nhận trước khi chạy thao tác thật. Nhật ký tác vụ lấy từ backend qua SSE.

API GET /api/metrics/{minutes} hỗ trợ 15, 30 hoặc 60 phút. Biểu đồ gồm 61 mốc từ Prometheus local. CPU tính theo core trung bình trong một phút, RAM theo GiB, RPS trung bình 30 giây. Số Pod hiện tại lấy từ Kubernetes, đường Pod Ready lấy từ Prometheus. Dấu gạch ngang biểu thị dữ liệu thiếu.

```powershell
npm.cmd --prefix dashboard/frontend test
npm.cmd --prefix dashboard/frontend run build
```
