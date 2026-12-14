# API quản lý Autoscaling Lab

Chạy từ thư mục gốc project trong PowerShell. Môi trường hiện tại đã có `.venv`. Để cài lại trên máy khác, dùng Python 3.12 có pip và venv.

```powershell
python -m venv dashboard/backend/.venv
.\dashboard\backend\.venv\Scripts\python.exe -m pip install -r dashboard/backend/requirements.txt
```

Khởi động API bằng lệnh sau. Dùng Ctrl+C để dừng.

```powershell
.\dashboard\backend\.venv\Scripts\python.exe -m dashboard.backend.main
```

| GET trên http://127.0.0.1:8000 | Nội dung |
| --- | --- |
| /api/health | Trạng thái API và SQLite |
| /api/environment | Kiểm tra công cụ trên PATH, Docker Engine, Spring Boot 8080, Grafana 3000, Prometheus 9090 và cluster |
| /api/environment/last | Kết quả gần nhất trong `data/lab.sqlite3`, trả về null khi chưa kiểm tra |
| /api/cluster | Số replica, Pod, trạng thái chính sách, Metrics Server và Prometheus Adapter |

HTTP 200 cho biết API đã trả báo cáo. Đọc `status` và `reason` của từng thành phần để xác định tính sẵn sàng. Khi thiếu context, các kiểm tra cần Kubernetes được bỏ qua. Khi Prometheus phản hồi nhưng thiếu chuỗi replica, trạng thái là `missing_data`.

API chỉ truy cập cluster `kind-autoscale-demo` qua HTTPS loopback, namespace `default`. Dùng kubeconfig local đáng tin cậy. Không nhận context, lệnh hoặc URL từ trình duyệt. Giao diện được phép dùng localhost hoặc 127.0.0.1 trên cổng 5173. Chưa có API ghi vào cluster.

Kiểm thử bằng máy chủ Kubernetes mô phỏng trên loopback và SQLite tạm.

```powershell
.\dashboard\backend\.venv\Scripts\python.exe -m unittest dashboard.backend.test_api -v
```
