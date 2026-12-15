# Sử dụng ScaleLab

Dashboard quản lý thực nghiệm trên `kind-autoscale-demo`, namespace `default`. Các màn hình gồm Tổng quan, Quản lý cụm, Chính sách, Thiết kế tải, Benchmark, Kết quả, Lịch sử và Nhật ký tác vụ.

## Cài đặt lần đầu trên Windows

Cài Docker Desktop, kubectl, kind, Helm, Git, Python có pip và venv, Node.js có npm, cùng k6. Đã kiểm tra Node.js 24 và Python 3.12. Chạy các lệnh từ thư mục gốc project, nơi có DASHBOARD_PLAN.md. Mở Docker Desktop và chờ Engine sẵn sàng.

```powershell
python -m venv dashboard/backend/.venv
.\dashboard\backend\.venv\Scripts\python.exe -m pip install -r dashboard/backend/requirements.txt
npm.cmd --prefix dashboard/frontend ci
```

Backend tìm k6 trong PATH hoặc `dashboard/backend/data/bin/k6.exe`. Chỉ cần Bash nếu dùng các script .sh của project. Setup từ dashboard cần tải Helm chart, manifest và image qua mạng.

## Khởi động hằng ngày

Nếu node kind đang dừng, chạy lệnh dưới đây trước. Chỉ dùng khi cluster autoscale-demo đã tồn tại.

```powershell
docker start autoscale-demo-control-plane
```

Mở hai terminal tại thư mục gốc, mỗi terminal chạy một lệnh.

```powershell
.\dashboard\backend\.venv\Scripts\python.exe -m dashboard.backend.main
```

```powershell
npm.cmd --prefix dashboard/frontend run dev
```

Giữ hai terminal mở. Vào [dashboard](http://127.0.0.1:5173/). Dừng bằng Ctrl+C trong từng terminal sau khi tác vụ đã kết thúc. Không cần script khởi động riêng.

Mở **Quản lý cụm → Kiểm tra môi trường**. Nếu chưa có cluster hoặc thiếu thành phần, chọn **Thiết lập** và xác nhận. Setup cài môi trường, xây image và triển khai ứng dụng, có thể mất nhiều phút. **Triển khai** áp dụng manifest ứng dụng. **Xây dựng lại** xây và nạp lại image ứng dụng. Xem nhật ký cho đến khi tác vụ kết thúc rồi kiểm tra lại.

Ứng dụng tại [8080](http://127.0.0.1:8080/actuator/health), [Prometheus](http://127.0.0.1:9090/) và [Grafana](http://127.0.0.1:3000/) được ánh xạ bằng NodePort của kind. Cluster do project tạo có sẵn các ánh xạ này. Không cần port-forward nếu các cổng hoạt động.

## Demo nhanh

1. Kiểm tra nguồn **Dữ liệu thật**, cluster đã kết nối, ứng dụng Ready, metrics-server và adapter sẵn sàng. **Dữ liệu mẫu** dùng để xem giao diện và khóa thao tác ghi.
2. Mở **Chính sách**, chọn CPU, RPS hoặc Forecast. Việc chọn chỉ sửa bản nháp. Chính sách được áp dụng khi bắt đầu chạy.
3. Mở **Thiết kế tải**. Để demo ngắn, chọn Custom, tải đầu 2 RPS, một giai đoạn 30 giây kết thúc ở 2 RPS, CPU work 30 ms. Giữ SLO mặc định và tắt quan sát hồi phục. Đây là tải kiểm tra luồng thao tác, chưa đủ để đánh giá chất lượng co giãn.
4. Chọn **Bắt đầu thực nghiệm → Xác nhận chạy**. Quan sát tiến độ, dữ liệu trực tuyến và nhật ký. Chuẩn bị cluster có thể lâu hơn thời gian tạo tải.
5. Có thể đổi màn hình hoặc tải lại trang để xem tiếp. **Dừng thực nghiệm → Xác nhận dừng** dừng k6 và khôi phục chính sách trước lượt, rồi mở khóa.
6. Khi hoàn tất, vào **Lịch sử**, chọn mã lượt để xem cấu hình, số đo và file gốc. **Kết quả** hiển thị trung vị theo nhóm và xuất CSV, JSON, PDF. Lượt hủy hoặc thiếu dữ liệu không được tính vào so sánh.

Muốn xem benchmark đã nghiệm thu, mở **Benchmark** và chọn đợt `8f9f8431`, hoặc xem [minh chứng 27 lượt](docs/phase8-benchmark-verification.md). Không cần chạy lại toàn bộ để xem báo cáo đã lưu.

## Chạy benchmark

Mặc định ba chính sách × ba mẫu tải × ba lần lặp, 140 giây tải mỗi lượt, cooldown 60 giây. Chạy thật đã mất khoảng 1 giờ 48 phút. Thời gian còn lại trên giao diện chưa gồm toàn bộ thời gian chuẩn bị cluster.

Giữ backend, Docker và máy hoạt động. Đóng trình duyệt vẫn tiếp tục chạy. **Tạm dừng sau lượt** chờ lượt hiện tại kết thúc. **Tiếp tục** chạy phần còn lại. **Chạy lại lượt** dành cho ô lỗi, bị hủy hoặc gián đoạn. Lượt trượt SLO vẫn là dữ liệu hợp lệ. Không chạy CLI cùng lúc với benchmark.

Sau lượt hoàn tất bình thường, chính sách vừa thử có thể tiếp tục chạy. Sau dừng hoặc lỗi, runner khôi phục chính sách cũ. Thử nghiệm Fixed và Stress thuộc phạm vi mở rộng, có bộ so sánh riêng.

## Chạy bằng CLI

Dùng môi trường Python đã cài phụ thuộc của backend, trên cùng cluster và cổng dịch vụ. Chạy từ thư mục gốc khi dashboard không có tác vụ đang chạy.

```powershell
.\dashboard\backend\.venv\Scripts\python.exe tools/experiment.py --policy cpu --profile burst --campaign cli-demo --local
```

Đổi policy thành `requests` hoặc `forecast`, profile thành `periodic` hoặc `ramp`. Để dùng wrapper PowerShell với Python trong PATH đã có đủ phụ thuộc

```powershell
.\run-experiment.ps1 -Policy cpu -Profile burst -Campaign cli-demo -UseLocalK6
```

Kết quả CLI nằm trong `results/cli-demo/`, còn lượt dashboard nằm trong `results/dashboard/`. Lệnh không có `--local` dùng k6 Operator và không tạo đầy đủ bộ kết quả local ngay khi gửi TestRun. Xem [luồng thực nghiệm](docs/experiment-flow.md).

## Xử lý sự cố

| Hiện tượng | Cách kiểm tra và xử lý |
| --- | --- |
| Dashboard trống hoặc API offline | Giữ terminal backend mở, kiểm tra http://127.0.0.1:8000/api/health. Frontend dùng cổng 5173, API dùng 8000 trên loopback. |
| Vite báo cổng 5173 đã dùng | Dùng phiên frontend đang mở hoặc dừng phiên đó trước khi chạy lại. |
| Cluster không kết nối | Kiểm tra Docker Engine, chạy docker start nếu node bị dừng, sau đó kiểm tra môi trường. Backend dùng kubeconfig riêng trong dashboard/backend/data/kind.yaml. |
| missing_context, wrong_cluster, ConfigException | Kiểm tra context kind-autoscale-demo bằng kubectl config get-contexts. Dùng Thiết lập hoặc Triển khai để backend xuất lại kubeconfig đúng cụm. Không đổi context mặc định chỉ để chữa lỗi. |
| Thiếu Prometheus hoặc metrics | Kiểm tra 9090 và Quản lý cụm. Xem nhật ký và trạng thái Pod. Thiếu số liệu được ghi missing_data, cần xử lý nguồn đo trước khi chạy lại. |
| k6 not found hoặc thoát lỗi | Kiểm tra k6 version trong terminal mở backend và nhật ký tác vụ. Mã 99 do trượt ngưỡng vẫn có thể tạo kết quả hợp lệ, các lỗi thực thi khác cần sửa trước khi thử lại. |
| Chính sách bị khóa, API trả 409 | Có tác vụ đang giữ cluster. Mở Benchmark hoặc Nhật ký, chờ hoàn tất hay dừng bằng nút tương ứng. |
| Backend bị tắt giữa benchmark | Khởi động lại backend, kiểm tra nhật ký, cluster và tiến trình k6 cũ. Dừng tiến trình k6 của lượt cũ nếu còn, rồi chạy lại ô gián đoạn và tiếp tục. Backend không tự phát tải khi mở lại. |
| Kết quả chưa có thứ hạng | Chọn đúng bộ tải và nguồn. Cần đủ lượt hợp lệ theo cấu hình và chính sách đạt toàn bộ SLO. Xem Lịch sử để phân biệt thiếu dữ liệu với trượt SLO. |
| Biểu đồ cũ hoặc mất kết nối | Xem nhãn thời gian, chờ tự kết nối lại hoặc nhấn Làm mới. Ô thiếu dữ liệu hiển thị dấu gạch. |

## Dữ liệu và giới hạn

Giữ `dashboard/backend/data/lab.sqlite3`, `results/` và cấu hình gốc khi cần bảo toàn lịch sử. JSON tổng hợp có thể nhập ở Kết quả, nhưng nhập JSON riêng không khôi phục hàng đợi, log và toàn bộ trace. Xem [minh chứng lưu kèm Git](docs/evidence/phase83/) khi dữ liệu local không còn.

Chi phí USD là ước tính theo replica mong muốn, tài nguyên request và đơn giá giả định. Chưa gồm máy chủ, mạng, lưu trữ hoặc thời gian ngoài cửa sổ đo. Benchmark hiện tại tất cả đều đạt SLO, nên chưa phân hóa khả năng chịu tải bằng tỷ lệ vi phạm. HPA RPS tiết kiệm nhất trong cấu hình đã thử, kết quả có thể đổi khi thay tải hay tham số.

Giao diện đã kiểm tra bằng jsdom, API và cluster thật. Còn thiếu kiểm tra trực quan trên trình duyệt thật và bố cục PDF của benchmark cuối. Chỉ dùng backend trên máy cá nhân với loopback, chưa có cơ chế đăng nhập cho triển khai dùng chung.

## Kiểm tra mã nguồn

```powershell
npm.cmd --prefix dashboard/frontend test
npm.cmd --prefix dashboard/frontend run build
$labTests = Get-ChildItem dashboard/backend/test_*.py | ForEach-Object { 'dashboard.backend.' + $_.BaseName }
.\dashboard\backend\.venv\Scripts\python.exe -m unittest $labTests
```

Test cluster tạo tải thật và cần bật riêng theo [hướng dẫn 8.2](docs/phase8-integration.md). Xem [API](backend/README.md), [giao diện](frontend/README.md) và [kế hoạch](../DASHBOARD_PLAN.md) để tra chi tiết.

