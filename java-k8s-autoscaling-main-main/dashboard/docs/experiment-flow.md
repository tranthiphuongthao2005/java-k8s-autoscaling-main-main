# Luồng thực nghiệm sau Phase 1

PowerShell gọi `tools/experiment.py`. Backend có thể nhập `Config` và `run` từ `tools.experiment` rồi gọi `run(Config("cpu", "burst", local=True))` trong tác vụ nền. Hàm này chạy đồng bộ và điều khiển cluster thật.

1. Khóa file trong `results/` dùng chung giữa các campaign của cùng bản checkout. Mọi lệnh kubectl chỉ định context `kind-autoscale-demo`, namespace `default`. Kiểm tra công cụ, Deployment, TestRun đang chạy, nguồn Prometheus và điều kiện chính sách trước khi ghi vào cluster.
2. Gỡ hai HPA và controller dự báo, chờ đúng một Pod Ready. Gọi một request khởi động 1 ms để tạo chuỗi đo, chờ ba lần đo cách nhau 5 giây với tải ≤ 0,1 RPS. Kích hoạt chính sách và chờ HPA có metric hoặc controller dự báo khả dụng và có RPS.
3. Mỗi lượt có UUID, file `*-run.json` lưu cấu hình, mốc UTC, trạng thái, lỗi và tên file hiện có trong cùng thư mục. Thời gian tải được ghi riêng cho k6 local. Cờ `-UseLocalK6` sử dụng Prometheus trên loopback. Operator dùng service proxy của Kubernetes và trả về `submitted` sau khi gửi TestRun.
4. Local trả về `passed`, `slo_failed`, `missing_data`, `cancelled` hoặc `infrastructure_error`. Hai trạng thái đầu có kết quả để so sánh. Mã k6 99 vẫn giữ báo cáo khi đủ dữ liệu. Lỗi tổng hợp campaign được ghi riêng trong `comparison_warning`.

Chạy `python -B -m unittest discover -s tools -v` để thử ngoại tuyến. Test giả lập kubectl, k6 và phản hồi HTTP, thực thi logic tạo CSV, tính chi phí và tổng hợp. Cần kiểm tra thêm quyền service proxy, thời gian chờ và khả năng nhận metric trên cluster thật.

# Ghi chép trước khi thay đổi — bước 1.1

## Chuẩn bị và chạy

`setup-demo.sh` tạo hoặc dùng lại cluster kind, chuyển context hiện hành sang `kind-autoscale-demo`, đặt namespace `default`, cài monitoring, k6 Operator, ứng dụng và adapter rồi bật CPU HPA.

`run-experiment.ps1` nhận `Policy` (cpu, requests, forecast), `Profile` (burst, periodic, ramp), `Campaign` (mặc định comparison), `PrometheusUrl` (mặc định http://localhost:9090) và cờ `UseLocalK6`.

1. Dùng context hiện hành để xóa hai HPA, Deployment dự báo và ba TestRun theo tên.
2. Đặt Deployment ứng dụng về 1 replica, áp dụng chính sách đã chọn rồi nạp ConfigMap k6.
3. Chạy một trong hai nhánh dưới đây. Chưa có khóa liên tiến trình hoặc bước chờ Pod và metrics ổn định.

| Thuộc tính | Có `-UseLocalK6` | Mặc định dùng Operator |
| --- | --- | --- |
| Kịch bản | `load-tests/test.js` | `k8s/k6-comparison-script.yaml` và `k8s/k6-test-<profile>.yaml` |
| Đích HTTP | http://localhost:8080 | http://autoscale-demo |
| Script kết thúc | Sau khi k6 dừng và xử lý kết quả | Sau khi gửi TestRun, chưa biết kết quả chạy |
| Dữ liệu | File k6, CSV tài nguyên và JSON báo cáo | Cấu hình gửi metrics qua Prometheus remote write, không tự tạo các file báo cáo local |

Hai bản JavaScript trùng nội dung khi bỏ thụt dòng YAML. Cả hai gọi `/api/work?cpuMillis=100`, chạy 140 giây theo lịch và đo cùng ngưỡng SLO.

## Dữ liệu nhánh local

Thư mục `results/<Campaign>/` dùng tiền tố `<Policy>-<Profile>-<yyyyMMdd-HHmmss UTC>` cho từng lượt.

| File | Nguồn và ý nghĩa |
| --- | --- |
| `*-summary.json` | k6 xuất số request, P95, tỷ lệ lỗi HTTP và tỷ lệ request vi phạm |
| `*-resources.csv` | `tools/collect-resource-samples.py` lấy các mốc chung của ba chuỗi Prometheus, bước 10 giây, tối thiểu hai mẫu. Cột gồm timestamp, replicas, cpu_cores, memory_gib |
| `*-results.json` | `tools/summarize-run.py` tính ba cờ SLO, tài nguyên và chi phí. Mỗi khoảng dùng replica mong muốn ở đầu khoảng, tính từ mẫu đầu đến mẫu cuối |
| `comparison.json` | `tools/compare-results.py` đọc mọi file kết quả của đợt, nhóm theo policy và profile, tính trung vị và đếm riêng từng tiêu chí đạt |

## Các trường hợp cần xử lý khi tích hợp

- Script thay đổi cluster trước khi kiểm tra k6 local và Prometheus. Ngay cả nhánh local cũng gọi lệnh xóa TestRun nên phụ thuộc loại tài nguyên này.
- Mã thoát k6 khác 0 hiện được cảnh báo chung là trượt ngưỡng nếu tạo được báo cáo. Cần phân biệt lỗi chạy, hủy và trượt SLO.
- Bảng terminal có thể hiện 0 khi trung vị bị thiếu. Ba số đếm riêng chưa cho biết số lượt đạt đồng thời cả ba tiêu chí.
- Tên file chỉ phân biệt tới giây. Kết quả chưa lưu đủ cấu hình, trạng thái, khoảng thời gian và quan hệ giữa các lần thử lại để phục hồi hàng đợi.

## Kiểm tra ngoại tuyến ngày 15/12/2026

Hai bộ dữ liệu giả lập dùng định dạng k6 phẳng và lồng trong `values`. Với 2 replica trong 60 giây, cả hai cho chi phí 0,000300 USD. Tỷ lệ vi phạm 0% đạt và đúng 5% trượt. Trung vị 2,5% dù chỉ 1/2 lượt đạt ngưỡng này. Các file thử nằm trong thư mục tạm, không nhập vào kết quả benchmark.
