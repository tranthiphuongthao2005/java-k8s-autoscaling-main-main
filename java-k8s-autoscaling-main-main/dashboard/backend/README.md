# API quản lý Autoscaling Lab

Xem [hướng dẫn sử dụng đầy đủ](../README.md) để cài lần đầu, chạy demo, CLI và xử lý sự cố.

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
| /api/live/{minutes} | Luồng SSE `snapshot` cho 15, 30 hoặc 60 phút. Mỗi bản tin gồm cluster, points, run và at (Unix giây). Tạm nghỉ 5 giây giữa hai lần thu thập. |

HTTP 200 cho biết API đã trả báo cáo. Đọc `status` và `reason` của từng thành phần để xác định tính sẵn sàng. Khi thiếu context, các kiểm tra cần Kubernetes được bỏ qua. Khi Prometheus phản hồi nhưng thiếu chuỗi replica, trạng thái là `missing_data`.

API chỉ truy cập cluster `kind-autoscale-demo` qua HTTPS loopback. Ứng dụng dùng namespace `default`. Setup cài thêm Metrics Server trong `kube-system`, k6 Operator và tài nguyên cấp cluster.

## Tác vụ quản lý

Gửi POST từ giao diện local cổng 5173 với header `X-Lab-Action: confirm` và không có query. Chỉ endpoint experiment nhận body JSON. Trình duyệt tự gửi Origin. HTTP 202 xác nhận đã nhận yêu cầu. Xem trạng thái cuối theo ID để biết kết quả.

| Endpoint | Thao tác |
| --- | --- |
| POST /api/tasks/setup | Tạo hoặc dùng lại cluster kind, cài monitoring, k6 Operator, build hai image, deploy ứng dụng, cài Adapter và bật CPU HPA nếu chưa có chính sách khác |
| POST /api/tasks/deploy | Áp dụng Deployment, Service và NodePort với image autoscale-demo:latest đã có trong kind |
| POST /api/tasks/rebuild | Build và nạp lại image ứng dụng, áp dụng manifest rồi restart và chờ rollout |
| POST /api/tasks/experiment | Nhận JSON từ exportConfig, kiểm tra giới hạn và tạo lượt k6 local. Cần kubeconfig riêng của lab và k6. |
| POST /api/tasks/{id}/stop | Hủy riêng lượt đang chuẩn bị hoặc đang phát tải. HTTP 202 cho biết yêu cầu đã được nhận. Chờ trạng thái cuối trước khi chạy tiếp. |
| GET /api/tasks | Tối đa 20 tác vụ gần nhất |
| GET /api/tasks/{id} | Bước hiện tại, trạng thái running/succeeded/failed, thời gian, lỗi và 500 dòng log gần nhất |
| GET /api/tasks/{id}/logs | SSE với sự kiện log và done. Đóng EventSource khi nhận done. Hỗ trợ Last-Event-ID khi kết nối lại |

Chạy một tiến trình backend. Tác vụ tiếp tục khi đóng trình duyệt. Trạng thái và log tác vụ nằm trong RAM tới khi backend dừng. API trả 409 khi đang chạy thao tác quản lý khác. Nếu CLI giữ khóa thực nghiệm hoặc có TestRun đang chạy, tác vụ báo failed trước khi triển khai.

Setup cần Docker, kind, kubectl, Helm và Internet. Backend và runner ưu tiên k6 CLI trên PATH. Trên Windows, nếu thiếu k6 trên PATH, cả hai dùng bản portable tại `dashboard/backend/data/bin/k6.exe` khi có. Thư mục này không được đưa vào Git. Nếu control plane đã dừng, khởi động lại node hiện có trước khi thử lại. Backend không tự xóa cluster. Kiểm tra log nếu cài đặt dở dang.

Backend và CLI ưu tiên kubeconfig riêng do kind xuất trong `dashboard/backend/data/kind.yaml`. Không chia sẻ file vì có thông tin xác thực. Thư mục data được loại khỏi Git và Docker build context. Context mặc định của máy được giữ nguyên.

Kiểm thử bằng máy chủ Kubernetes mô phỏng trên loopback và SQLite tạm.

```powershell
.\dashboard\backend\.venv\Scripts\python.exe -m unittest dashboard.backend.test_api dashboard.backend.test_tasks dashboard.backend.test_live dashboard.backend.test_experiments dashboard.backend.test_benchmark dashboard.backend.test_results dashboard.backend.test_comparison dashboard.backend.test_accuracy dashboard.backend.test_extended dashboard.backend.test_recovery -v
```

### Kết quả và lịch sử

GET `/api/results` đọc các hồ sơ `results/*/*-run.json`, dữ liệu benchmark và JSON nhập trong SQLite. GET `/api/results/{id}` trả hồ sơ, số đo và nhật ký nếu có. GET `/api/results/{id}/files/{kind}` chỉ tải file cùng tiền tố đã biết. POST `/api/results/import` nhận một báo cáo JSON tối đa 1 MiB với cùng yêu cầu Origin và X-Lab-Action như khi tạo tác vụ.

Trung vị được tính riêng theo nguồn, đợt, chính sách, mẫu tải, cấu hình đầy đủ nếu có và đơn giá. Với dữ liệu CLI thiếu plan, chỉ so sánh trong cùng thư mục chiến dịch. Báo cáo nhập không chứa mã đợt được xếp vào nguồn riêng. Không cộng các lần thử cũ. Pod-phút bằng replica_hours nhân 60. Chi phí dùng USD theo giả định quy đổi của từng báo cáo.

### So sánh và xếp hạng

`comparisons` tách theo nguồn, đợt, mẫu tải, kịch bản, CPU work, SLO và đơn giá. Mỗi cấu hình chính sách có nhóm riêng. Dùng số lần lặp đã đặt cho benchmark và tối thiểu 3 lượt cho các nguồn khác. JSON nhập thiếu plan chỉ dùng để xem số đo. Chỉ công bố hạng khi có ít nhất hai chính sách và đủ lượt ở các nhóm trong phạm vi so sánh. Nhóm trượt bất kỳ lượt nào bị loại. Ưu tiên chi phí trung vị thấp nhất, sau đó P95 trung vị thấp nhất, đồng hạng nếu cả hai bằng nhau.

Mức tiết kiệm bằng `100 × (chi phí CPU − chi phí nhóm) / chi phí CPU`. Cần duy nhất một nhóm HPA CPU đủ lượt có chi phí dương, kể cả khi nhóm mốc trượt SLO. CPU, RAM và replica mong muốn dùng giá trị đầu mỗi khoảng CSV nhân thời lượng rồi chia tổng thời gian. Đỉnh replica lấy trên tất cả mốc. Báo cáo trung vị các lượt, để trống chỉ số tài nguyên nếu bất kỳ lượt nào thiếu CSV hợp lệ.

### Phản ứng và hồi phục

Plan có thể thêm `recoverySeconds` bằng 60, 120 hoặc 180. Bỏ trường này để chạy như trước. Các lượt trong cùng benchmark phải cùng cửa sổ. Runner giữ khóa và chính sách đến hết thời gian quan sát tính từ lúc k6 kết thúc. Cooldown bắt đầu sau đó. Dừng trong giai đoạn `recovering` bỏ phần quan sát đang thực hiện và giữ kết quả tải. Nếu là Fixed, khôi phục bộ co giãn sau cửa sổ này.

Tệp `*-recovery.json` chứa kịch bản, giờ Unix làm tròn xuống giây, đơn giá và mẫu Prometheus theo bước 5 giây. API chi tiết tính lại từ dữ liệu này. Mốc tăng là đầu đoạn tăng đầu tiên. Mức nền là số Pod Ready ở điểm gần nhất tại hoặc trước mốc tăng. Độ trễ tăng kết thúc khi lần đầu quan sát Ready vượt nền. Thu hồi tính từ đầu đợt giảm cuối sau lần tăng cuối (hoặc lúc k6 dừng nếu không có đoạn giảm) tới mẫu đầu tiên sau khi mở rộng có cả Ready và replica mong muốn không vượt nền. Với tải chu kỳ đây là hai mốc đại diện của cả lượt. Đo theo số Pod của Deployment, không theo danh tính từng Pod. Độ chính xác còn phụ thuộc lịch scrape. RPS quan sát dùng cửa sổ 30 giây.

Chi phí sau tải bằng tổng replica mong muốn tại đầu mỗi khoảng nhân thời lượng, chia 3600 rồi nhân đơn giá mỗi Pod-giờ của lượt. Tính cả Pod nền. Không nội suy qua khoảng thiếu mẫu, không gán 0 khi chưa quan sát được sự kiện. Cửa sổ sau tải được báo cáo riêng từng lượt, không tham gia nhóm so sánh, chi phí khi tạo tải hoặc xếp hạng.

### Thực nghiệm mở rộng

API dashboard nhận `policy=fixed` với `settings` chỉ gồm `min` và `max` bằng nhau, từ 1 đến 5. Runner dùng kubectl scale, kiểm tra thế hệ Deployment, Pod Ready, số replica Prometheus và sự vắng mặt của bộ co giãn trước khi chạy. Sau tải, kiểm tra lại Deployment và toàn bộ mẫu replica mong muốn. Luôn thử khôi phục số Pod và chính sách trước đó trong bước dọn dẹp. YAML Scale lưu thông số tham chiếu. Không dùng kubectl apply với file này.

Với `profile=stress`, backend xác minh hình dạng 5 giai đoạn, tối đa 20 RPS, 120 giây và 200 ms CPU mỗi yêu cầu. Dashboard dùng k6 local với LAB_CONFIG. CLI giữ các lựa chọn cũ. Lượt Fixed hoặc Stress ghi trong `results/extended/`. Các lượt đối chứng có cấu hình thường vẫn lưu theo đường dẫn cũ và được gắn cờ `extended` theo mã benchmark trong SQLite. Xếp hạng tách riêng từng đợt và phạm vi.

### Độ chính xác Forecast

Với lượt Forecast trên dashboard, module trong ConfigMap ghi dòng `LAB_FORECAST` gồm mốc Prometheus cuối, thời điểm phát dự báo, khoảng dự báo và giá trị chưa làm tròn. Sau khi thu kết quả, backend đọc log controller, truy vấn trực tiếp Prometheus với cùng biểu thức RPS cửa sổ 30 giây tại từng mốc đích. Tệp `*-forecast.json` nằm cạnh hồ sơ lượt. API chi tiết tính lại từ các điểm trong tệp. Dữ liệu bổ sung này không tham gia xếp hạng hoặc tính chi phí.

Thời gian trong JSON tính bằng mili giây Unix. Chỉ lấy điểm thỏa `start_ms <= origin_ms <= issued_ms < target_ms <= end_ms` với `target_ms = origin_ms + horizon_s * 1000`. Khi trùng đích, lấy dự báo phát sớm nhất. Yêu cầu `observed_ms == target_ms`, giá trị hữu hạn, không âm. Điểm thiếu quan sát có actual bằng null, không nội suy. Với sai số `e = predicted - actual`, MAE bằng `sum(abs(e))/n` và RMSE bằng `sqrt(sum(e²)/n)`. Cả hai bằng null nếu n bằng 0. API trả số cặp hợp lệ và các đích trong cửa sổ. Nếu controller khởi động lại, log trước đó có thể mất.

### Xuất báo cáo

GET `/api/results/export/{scope}/{kind}` nhận `all` hoặc mã `comparisons[].id` và định dạng `csv`, `json`, `pdf`. Không có nhóm phù hợp sẽ trả 404. PDF dùng ReportLab từ requirements.txt và Arial trên Windows hoặc DejaVu Sans trên Linux. PDF hiển thị thời gian UTC tới giây. CSV UTF-8 BOM và JSON giữ mốc ISO có múi giờ của nguồn.

CSV có một dòng mỗi lượt hợp lệ. Số đo trung vị của nhóm lặp lại trên từng dòng. Các cột số đo trùng tên có tiền tố `run_` cho giá trị từng lượt. Không cộng các trung vị này. JSON tách `comparisons`, `groups` và `runs`. Hạng để trống nếu chưa thể kết luận. Chi phí là ước tính theo tài nguyên yêu cầu, không phải hóa đơn đám mây.

### Hàng đợi benchmark

`POST /api/tasks/benchmark` nhận `plans`, `repeats`, `cooldown`. Dùng POST đến `/api/tasks/{id}/pause`, `resume`, `stop` hoặc `retry/{index}` với chỉ số ô từ 0. Các thao tác dùng cùng Origin và X-Lab-Action như chạy đơn. Dùng GET theo mã tác vụ để xem trạng thái.

Bảng SQLite `benchmarks` lưu cấu hình, từng ô và tối đa 500 dòng log gần nhất mỗi đợt. Mỗi ô thuộc một đợt, một cặp chính sách và mẫu tải, một lần lặp. Chỉ dùng `rows[].run_id` hiện tại có trạng thái `passed` hoặc `slo_failed` khi tổng hợp trong đợt. `attempts` lưu các lần thử trước để truy vết. Chạy backend một tiến trình.
