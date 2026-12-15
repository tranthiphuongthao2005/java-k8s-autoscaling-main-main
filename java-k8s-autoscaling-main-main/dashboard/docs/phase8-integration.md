# 8.2 — Kiểm thử tích hợp dashboard ngày 15/12/2026

## Chạy lại từ thư mục gốc

Cần Node.js hỗ trợ `--experimental-eventsource` (đã thử với v24.23.0), môi trường Python và các gói frontend đã cài. Khởi động backend theo [kế hoạch](../../DASHBOARD_PLAN.md). Kiểm tra ứng dụng trên 8080, Prometheus trên 9090, k6 và cụm kind-autoscale-demo trong namespace default. Dùng chính sách HPA CPU mặc định, 1 Pod Ready và cụm rảnh. Lượt hoàn tất giữ chính sách CPU mặc định.

```powershell
.\dashboard\backend\.venv\Scripts\python.exe -m unittest dashboard.backend.test_integration
npm.cmd --prefix dashboard/frontend test
$env:SCALELAB_CLUSTER_TEST='1'
npm.cmd --prefix dashboard/frontend run test:cluster
Remove-Item Env:SCALELAB_CLUSTER_TEST
```

Hai lệnh đầu chạy cách ly. Bài test cluster cần bật biến môi trường và sẽ tạo tải thật. React chạy trong jsdom với kho bản nháp riêng, gọi HTTP và SSE tới backend tại 127.0.0.1:8000. Node gửi Origin của frontend. Bài test không kiểm tra bố cục, thao tác trình duyệt thật hay cơ chế CORS của trình duyệt.

## Các lỗi được tạo trong môi trường cách ly

`dashboard/backend/test_integration.py` gửi yêu cầu qua FastAPI, dùng SQLite và thư mục kết quả tạm. `dashboard/frontend/trial.test.mjs` kiểm tra riêng cách RunPanel trình bày các trạng thái tương ứng, ẩn nút dừng và cho quay về cấu hình.

| Tình huống | Kết quả |
| --- | --- |
| Context đúng tên trỏ sang kind-other trong kubeconfig tạm | Bộ đọc cấu hình từ chối với wrong_cluster trước khi gọi kubectl hoặc k6. Tác vụ trả infrastructure_error, thông báo hiện còn chung chung là ConfigException. |
| Prometheus không có số replica mong muốn | missing_data trước khi thay đổi chính sách, không gọi k6. |
| Giả lập k6 thoát mã 7 | infrastructure_error, gửi lệnh khôi phục số replica và manifest RPS cũ tới kubectl giả lập. API nhận lượt kế tiếp. |

## Kiểm tra trên cụm thật

`dashboard/frontend/integration.test.mjs` dùng HPA CPU, tải Custom 2 RPS trong 30 giây, 30 ms CPU mỗi yêu cầu. Các lượt đơn lưu dưới `results/dashboard/`, tách khỏi benchmark 27 lượt.

- Lần đầu, lượt `cf3d38c0` đã hủy nhưng kiểm tra ngay sau đó thấy HPA inactive. Bài test đã được sửa để chờ tối đa 90 giây cho HPA đồng bộ lại.
- Lần chạy lại, giao diện nhận dữ liệu trực tuyến, khóa chính sách khi chuyển màn hình, mở lại thực nghiệm và xác nhận dừng lượt `c903d130` sau khoảng 5 giây tải. Tác vụ chuyển sang cancelled, HPA CPU active, 1 Pod Ready và không còn tác vụ đang chạy.
- Lượt tiếp theo `19601ce7` đạt SLO với 59 yêu cầu, P95 42,57 ms, 0% vi phạm và chi phí quy đổi 0,000075 USD. Kiểm thử ban đầu mở bảng trung vị nên không tìm thấy mã lượt. Đã sửa để mở Lịch sử và kiểm tra đúng run_id trong phần Số đo và đơn giá.
- Lần cuối, dừng `1112cbca`, xác nhận HPA CPU active và chạy lại `69dffaf1e3da405b89d00f15ad92beed`. Kiểm thử toàn luồng đạt. Số liệu trên Lịch sử khớp với `results/dashboard/cpu-custom-69dffaf1e3da405b89d00f15ad92beed-results.json` gồm 59 yêu cầu, P95 38,29556 ms, 0% vi phạm và chi phí quy đổi 0,000075 USD. File gốc ghi 0% lỗi HTTP. Đây là kiểm thử chức năng với tải thấp, chưa đủ để xếp hạng chính sách.

Khi chạy đồng thời hai bộ test frontend, Vite báo cổng WebSocket 24678 đang bận. Các kiểm thử vẫn đạt. Nên chạy tuần tự theo các lệnh trên.
