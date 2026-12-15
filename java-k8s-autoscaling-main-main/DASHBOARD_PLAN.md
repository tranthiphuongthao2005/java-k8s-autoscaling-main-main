# Autoscaling Lab — Kế hoạch triển khai và theo dõi tiến độ

## Trạng thái hiện tại

| Mục | Nội dung |
| --- | --- |
| Cập nhật gần nhất | 15/12/2026 |
| Tiến độ | 31/31 đầu việc trong phạm vi, 8/8 giai đoạn hoàn thành. Bỏ qua 8.1 theo yêu cầu |
| Trạng thái | Hoàn thành Phase 8. [Hướng dẫn sử dụng và giới hạn](dashboard/README.md) |
| Bước tiếp theo | Dùng hướng dẫn để demo. Các cải tiến ngoài phạm vi sẽ lập kế hoạch riêng |
| Cần kiểm tra trước khi chạy thật | Docker, kind, kubectl, Helm, Bash trên Windows, Python, Node.js, k6 và khả năng truy cập Prometheus |

## Mục tiêu

Từ một giao diện trên Windows, người dùng có thể kiểm tra môi trường, chọn chính sách, chạy thử nghiệm, quan sát co giãn và so sánh chi phí với SLO. Giữ cách chạy bằng terminal để tái lập kết quả.

Luồng demo đi từ hai cửa sổ PowerShell → kiểm tra môi trường → thiết lập nếu cần → chọn chính sách và mẫu tải → chạy một lượt hoặc cả đợt → xem kết quả → xuất báo cáo.

Trên máy đã cài phụ thuộc, mở Docker Desktop và đứng ở thư mục gốc project. Nếu node kind đang dừng, chạy `docker start autoscale-demo-control-plane`. Chạy `.\dashboard\backend\.venv\Scripts\python.exe -m dashboard.backend.main` ở terminal thứ nhất, `npm.cmd --prefix dashboard/frontend run dev` ở terminal thứ hai. Giữ cả hai mở rồi vào [Dashboard](http://127.0.0.1:5173/).

## Cách cập nhật

- Đọc trạng thái và nhật ký trước mỗi đợt làm việc. Khi bắt đầu, ghi rõ mục đang làm.
- Sau mỗi đợt, đánh dấu các mục đã kiểm chứng bằng `[x]`, cập nhật ngày, tiến độ, vướng mắc và bước tiếp theo. Giữ `[ ]` cho phần chưa hoàn tất.
- Thêm một dòng nhật ký kể cả khi đang làm dở. Ghi file liên quan, kiểm thử đã chạy, kết quả và phần chưa kiểm chứng. Giữ lại lịch sử cũ.
- Chỉ tính hoàn thành một giai đoạn khi đạt tiêu chí nghiệm thu. Nếu thay đổi phạm vi hoặc thông số, ghi lý do và ảnh hưởng đến khả năng so sánh kết quả.

## Kiến trúc đã triển khai

| Thành phần | Vai trò |
| --- | --- |
| React, TypeScript, Vite, Tailwind CSS, Lucide, Recharts | Giao diện tiếng Việt tại `localhost:5173`, biểu đồ và chế độ sáng/tối |
| FastAPI, REST, SSE | Backend tại `localhost:8000` quản lý tác vụ nền, truyền tiến độ, metrics và logs |
| Kubernetes Python Client, Prometheus API | Quản lý tài nguyên trong cluster thử nghiệm và đọc dữ liệu đo |
| k6 local, SQLite, thư mục `results/` | Chạy tải, lưu trạng thái, cấu hình và đường dẫn tới JSON/CSV gốc |
| Spring Boot, kind, Grafana, Prometheus Adapter, Forecast Controller | Tận dụng hệ thống hiện có, tách giao diện quản lý khỏi dịch vụ chịu tải |

Mã dashboard đặt trong `dashboard/frontend/` và `dashboard/backend/`. Tái sử dụng `tools/`, `load-tests/test.js`, `k8s/` và các script hiện có. Các thành phần giao diện dùng React và CSS của project.

## Lộ trình

### 1. Chuẩn hóa quy trình chạy một lượt

- [x] Rà soát `run-experiment.ps1`, `setup-demo.sh`, `load-tests/test.js` và ba script Python trong `tools/`. Ghi rõ khác biệt giữa k6 local và k6 Operator trong [tài liệu luồng thực nghiệm](dashboard/docs/experiment-flow.md).
- [x] Chuẩn hóa cấu hình, mã lượt chạy, thời gian bắt đầu/kết thúc, kết quả, lỗi và đường dẫn dữ liệu gốc. Dùng chung logic cho CLI và dashboard.
- [x] Kiểm tra điều kiện chạy trước khi thay đổi cluster. Khóa chạy đồng thời, tắt chính sách cũ, đưa về 1 Pod Ready, chờ tải ổn định, bật chính sách mới và kiểm tra metrics.
- [x] Phân biệt lượt đạt SLO, vi phạm SLO, lỗi hạ tầng, thiếu dữ liệu và bị hủy. Giữ kết quả khi k6 chỉ báo trượt ngưỡng.

**Nghiệm thu** — Kiểm thử được các trạng thái trên bằng dữ liệu mẫu. CLI vẫn tạo được summary JSON, resources CSV và results JSON với cùng cách tính.

### 2. Backend quản lý môi trường

- [x] Tạo FastAPI và SQLite. Chỉ lắng nghe trên loopback, giới hạn nguồn giao diện và các thao tác được phép.
- [x] Kiểm tra công cụ, cổng, cluster, ứng dụng, Metrics Server, Prometheus, Grafana, Adapter và k6. Trả về lỗi cụ thể khi thiếu thành phần.
- [x] Chỉ thao tác với context `kind-autoscale-demo`, namespace `default` và tài nguyên thuộc bài thử. Không phụ thuộc context mặc định của máy.
- [x] Hỗ trợ setup, deploy, rebuild và theo dõi logs. Tách thao tác kiểm tra chỉ đọc khỏi thao tác thay đổi môi trường.

**Nghiệm thu** — Đọc được trạng thái thật. Khi sai cluster, backend từ chối thao tác ghi. Khi mất Prometheus, API báo thiếu dữ liệu.

### 3. Tổng quan và quản lý cluster

- [x] Làm giao diện điều hướng, trang Overview và Cluster, danh sách Pod, nút kiểm tra, thiết lập, triển khai và liên kết Grafana/Prometheus.
- [x] Hiển thị replica mong muốn, hiện tại, Ready, CPU, RAM, RPS và chính sách đang chạy.
- [x] Hiển thị P95, vi phạm SLO và chi phí tích lũy khi có nguồn dữ liệu phù hợp. Ghi rõ cửa sổ đo, nguồn, đơn vị và thời điểm cập nhật.
- [x] Truyền cập nhật qua SSE, xử lý kết nối lại, dữ liệu cũ và trạng thái trống.

**Nghiệm thu** — Đối chiếu biểu đồ với kubectl và Prometheus trong cùng khoảng thời gian. Dữ liệu thiếu không bị hiển thị thành số 0.

### 4. Cấu hình chính sách và chạy thử nghiệm

- [x] Làm trang Policies cho CPU HPA, RPS HPA và Forecast. Cho chỉnh giới hạn Pod, ngưỡng, cửa sổ ổn định, số mẫu và thời gian dự báo.
- [x] Làm trang Experiment cho Burst, Periodic, Ramp và Custom. Kiểm tra giới hạn RPS, thời lượng, CPU work và ngưỡng SLO trước khi chạy.
- [x] Hỗ trợ bắt đầu, dừng, theo dõi giai đoạn tải, logs, biểu đồ và lưu cấu hình thực tế của từng lượt.
- [x] Ngăn đổi chính sách giữa lượt. Khi dừng, kết thúc đúng tiến trình tải và giải phóng khóa sau khi dọn dẹp.

**Nghiệm thu** — Chạy được từng chính sách từ giao diện, xác nhận chỉ một chính sách hoạt động. Refresh trang vẫn xem tiếp lượt đang chạy.

### 5. Tự động hóa benchmark

- [x] Cho chọn chính sách, mẫu tải, số lần lặp và cooldown. Mặc định 3 × 3 × 3 = 27 lượt tuần tự, mỗi lượt tải 140 giây, cooldown dự kiến 60 giây giữa các lượt.
- [x] Hiển thị ma trận tiến độ, lượt hiện tại, thời gian còn lại và lý do lỗi. Chờ đủ điều kiện ổn định trước lượt kế tiếp.
- [x] Hỗ trợ tạm dừng sau lượt, tiếp tục, dừng và chạy lại riêng lượt lỗi. Lưu hàng đợi để nhận diện lượt gián đoạn sau khi backend khởi động lại.
- [x] Tách tác vụ khỏi vòng đời trình duyệt. Không tính trùng lượt thử lại hoặc gộp cấu hình không tương thích.

**Nghiệm thu** — Kiểm thử hàng đợi 27 lượt, đóng/mở trình duyệt, tạm dừng và thử lại. Chạy một đợt ngắn trên cluster thật trước benchmark đầy đủ.

### 6. Kết quả, lịch sử và báo cáo

- [x] Làm trang Results và History, xem lại cấu hình, logs, dữ liệu gốc, chạy lại và nhập JSON tương thích.
- [x] Tổng hợp trung vị theo chính sách và mẫu tải. Hiển thị số lượt hợp lệ, số lượt đạt đồng thời cả ba tiêu chí, lỗi HTTP, P95, vi phạm SLO, Pod-minutes và chi phí.
- [x] Vẽ biểu đồ chi phí, SLO, CPU/RAM, replica trung bình/đỉnh và mức tiết kiệm so với CPU HPA.
- [x] Xếp hạng riêng từng mẫu tải. Mặc định chỉ xét nhóm đủ số lượt và tất cả lượt đạt SLO, chọn chi phí trung vị thấp nhất, dùng P95 trung vị khi bằng chi phí. Báo rõ khi chưa đủ dữ liệu hoặc không có nhóm đạt.
- [x] Xuất CSV, JSON và PDF kèm cấu hình, đơn giá, cửa sổ đo và giới hạn thực nghiệm.

**Nghiệm thu** — Đối chiếu số liệu với script CLI và phép tính độc lập. Kiểm tra trường hợp thiếu mẫu, trượt SLO, hòa chi phí và nhập trùng.

### 7. Mở rộng đánh giá nghiên cứu

- [x] Vẽ Actual RPS và Predicted RPS theo đúng thời điểm đích, tính MAE và RMSE trên các cặp mẫu hợp lệ.
- [x] Bổ sung Fixed Replicas làm mốc so sánh và Stress có giới hạn tải. Tách riêng khỏi bộ 27 lượt gốc.
- [x] Đo thời gian từ khi tăng tải đến lúc Pod mới Ready, thời gian thu hồi và chi phí sau tải. Báo cáo riêng cửa sổ hồi phục.

**Nghiệm thu** — Tái tính được các chỉ số từ dữ liệu lưu. Kết quả mở rộng không làm thay đổi cách so sánh với bài trình bày cũ.

### 8. Kiểm thử tích hợp và bàn giao

**8.1 bỏ qua theo yêu cầu.** Dùng 2–3 lệnh PowerShell ở trên. Không tạo script khởi động. Giữ số thứ tự các bước còn lại.

- [x] Kiểm thử từ giao diện đến cluster, gồm trường hợp mất metrics, lỗi k6, sai context, dừng giữa chừng và phục hồi.
- [x] Chạy benchmark thật đủ 27 lượt, kiểm tra báo cáo với dữ liệu gốc và lưu minh chứng.
- [x] Hoàn thiện giao diện, README, hướng dẫn demo nhanh, cách chạy CLI và xử lý sự cố.

**Nghiệm thu** — Có thể khởi động, kiểm tra môi trường, chạy thử, theo dõi, so sánh và xuất báo cáo từ giao diện. Ghi rõ các bước cài đặt ban đầu và giới hạn còn lại.

## Mốc đối chiếu với project hiện tại

| Thông số | Giá trị mặc định cần giữ |
| --- | --- |
| Chính sách | CPU 70%, RPS 2 request/giây/Pod, Forecast dự báo trước 30 giây từ tối đa 6 mẫu cách nhau 10 giây |
| Tài nguyên | 1–5 replica, mỗi replica yêu cầu 0,2 CPU và 0,25 GiB RAM |
| Tải | Burst 2→6→2, Periodic 2→4→2 lặp 3 chu kỳ, Ramp 2→6→2 RPS. Endpoint `/api/work?cpuMillis=100` |
| Request vi phạm | HTTP khác 200 hoặc thời lượng vượt 500 ms. Mỗi request được tính tối đa một lần |
| Lượt đạt SLO | P95 < 500 ms, tỷ lệ lỗi HTTP < 1% và tỷ lệ request vi phạm < 5% |
| Chi phí quy đổi | Tổng số giờ replica mong muốn × (0,2 × 0,04 + 0,25 × 0,004) = số giờ replica × 0,009 USD |

Phân biệt replica mong muốn dùng tính chi phí với Pod Ready dùng đánh giá khả năng phục vụ. Ghi lại khác biệt cấu hình giữa các chính sách, đặc biệt cửa sổ ổn định khi tăng Pod. Số liệu trên slide chỉ dùng tham khảo khi chưa có file đo gốc.

## Nhật ký thực hiện

| Ngày | Giai đoạn | Thay đổi và kiểm chứng | Việc tiếp theo |
| --- | --- | --- | --- |
| 15/12/2026 | Lập kế hoạch | Tạo `DASHBOARD_PLAN.md` và hướng dẫn cập nhật trong `AGENTS.md`. Chưa sửa mã ứng dụng hoặc chạy benchmark. | Bắt đầu giai đoạn 1 bằng cách rà soát luồng CLI và định dạng dữ liệu. |
| 15/12/2026 | 1.1 | Đối chiếu hai script k6 và ghi luồng vào `dashboard/docs/experiment-flow.md`. Hai mẫu k6 giả lập qua summarize-run và compare-results đạt kỳ vọng. Chưa kiểm tra cluster thật. Script hiện ghi vào context đang chọn trước khi kiểm tra môi trường. | 1.2 sau khi người dùng xác nhận. |
| 15/12/2026 | 1.2–1.4 | `tools/experiment.py` dùng chung với `run-experiment.ps1`. Cập nhật collector, so sánh, tài liệu và `tools/test_experiment.py`. Đạt 9/9 test ngoại tuyến và 3/3 test dự báo. PowerShell dừng trước khi gọi kubectl khi thiếu k6. Chưa chạy tải thật vì thiếu k6 và context kind-autoscale-demo. | Chờ xác nhận 2.1. Kiểm tra tích hợp khi có cluster. |
| 15/12/2026 | 2.1–2.3 | Thêm API chỉ đọc trong `dashboard/backend/`, SQLite lưu lần kiểm tra cuối, cập nhật `.gitignore`. Đạt 6/6 test với Kubernetes mô phỏng, pip check và 4 GET qua Uvicorn thật. Thiếu context lab và k6, Docker Engine chưa truy cập được, cổng 8080/3000/9090 hết thời gian chờ. Chưa xác minh cluster thật. | Dừng trước 2.4 theo yêu cầu. |
| 15/12/2026 | 2.4 | Thêm operations.py, tasks.py, test_tasks.py, NodePort, kubeconfig riêng cho CLI/API và SSE. Đạt 14 test backend, 9 runner và 3 dự báo. Uvicorn thật nhận 3 POST và trả SSE với thao tác triển khai mô phỏng. Docker 29.9.2 có cluster autoscale-demo nhưng control plane đang dừng. Không đổi context, không triển khai thật. Log tác vụ giữ trong RAM. | Dừng trước 3.1. Kiểm tra tích hợp với cluster hoạt động sau. |
| 15/12/2026 | 3.1–3.2 | Thêm dashboard/frontend và API metrics. Build đạt, 3 test render React và 16 test backend đạt. Vite trả HTTP 200, SQLite sẵn sàng. Tách dữ liệu mẫu, khóa các nút triển khai khi dùng mẫu. Chưa kiểm tra trực quan do lỗi công cụ trình duyệt và người dùng từ chối chụp ảnh headless. Chưa có cluster chạy để đối chiếu. | Chờ nhận xét trước 3.3. |
| 15/12/2026 | 3.3–3.4 | Thêm live.py, Live.tsx, mẫu NDJSON từ tools/experiment.py, xử lý dữ liệu thiếu/cũ và kết nối lại. Đạt 22 test backend, 9 runner, 4 frontend và build. Uvicorn trả hai snapshot cách nhau 5 giây, trạng thái cluster unavailable. Đối chiếu bằng dữ liệu mô phỏng, chưa chạy k6 thật hoặc kiểm tra trực quan. | Chờ xác nhận trước khi kiểm tra cụm thật. |
| 15/12/2026 | Nghiệm thu 3 | Khôi phục mạng kind, khởi động node cũ, thêm k6 portable v2.4.0, sửa lỗi HPA trùng tên Deployment. CPU Burst 559 request đạt SLO. SSE khớp Prometheus ở 13/13 mốc riêng biệt. Một lần đọc kubectl lệch khi HPA tăng Pod. Đạt 23 test backend, 10 runner và 3 dự báo. Xem dashboard/docs/phase3-verification.md. | Dừng trước Phase 4. |
| 15/12/2026 | 4.1–4.2 | Thêm Setup.tsx, config.ts, setup.css và điều hướng. Tự lưu bản nháp theo chế độ, xem trước tải, kiểm tra giới hạn và xuất JSON. Build đạt, 9/9 test frontend đạt, Vite trả 200 cho các module và API báo CPU HPA active. Chưa kiểm tra trực quan do lỗi khởi tạo trình duyệt. Không chạy tải hay ghi vào cụm. | Dừng trước 4.3. |
| 15/12/2026 | 4.3–4.4 | Tích hợp experiments.py, RunPanel.tsx, Tasks, runner, k6 và Forecast. 27 test backend, 10 runner, 4 Forecast, 11 frontend và build đạt. Trên cụm thật đã chạy ba chính sách qua API, hủy sớm thêm một lượt CPU, kiểm tra khóa và kết nối lại. Giao diện kiểm thử bằng jsdom với API mô phỏng do trình duyệt tích hợp lỗi khởi tạo. Đã đối chiếu dữ liệu và lưu biên bản. | Giữ HPA CPU, 1/1 Pod Ready. Dừng trước 5.1. |
| 15/12/2026 | 5.1–5.2 | Thêm benchmark.py, tích hợp Tasks, experiments.py và Benchmark.tsx. 30 test backend và 12 frontend đạt, build đạt với cảnh báo kích thước gói. Mô phỏng 27 lượt, 26 khoảng nghỉ, khóa CLI, lỗi và mở lại trang bằng jsdom. API khỏe, cấu hình rỗng trả 422, Vite trả 200. | Hàng đợi còn trong RAM. Chưa chạy tải thật hoặc kiểm tra trực quan. Dừng trước 5.3. |
| 15/12/2026 | 5.3–5.4 | Thêm điều khiển trong Benchmark.tsx, lưu SQLite qua Tasks, chạy lại từng ô trong benchmark.py. 33 test backend và 13 frontend đạt. Build đạt, Vite cảnh báo dung lượng. Hai lượt thật CPU Custom đều đạt SLO, tạm dừng, tiếp tục và đọc lại đúng mã sau khi khởi động API. | Mở lại trang kiểm thử bằng jsdom, gián đoạn và thử lại bằng mô phỏng. Xem dashboard/docs/phase5-verification.md. Dừng trước 6.1. |
| 15/12/2026 | 6.1–6.2 | Thêm results.py, Results.tsx, lưu nhật ký và nhập JSON trong SQLite. 37 test backend, 14 frontend và build đạt. API đọc 8 hồ sơ, 6 hợp lệ thuộc 5 nhóm. P95 benchmark (44,68777 + 41,74158) / 2 = 43,214675 ms. P95, lỗi HTTP, vi phạm và chi phí CPU Burst khớp phase3-check/comparison.json. Đọc được log và tải CSV. | Chạy lại kiểm thử bằng jsdom với API mô phỏng. Không tạo tải thật. Vite cảnh báo kích thước gói. Dừng trước 6.3. |
| 15/12/2026 | 6.3–6.4 | Thêm comparison.py và Comparison.tsx. 41 test backend, 15 frontend và build đạt. Đã thử hòa chi phí, trượt SLO, thiếu lượt và thiếu mốc CPU. API đối chiếu CLI Burst với CSV đạt 1017,85 mCPU và 2,36 replica trung bình. 5 bộ thiếu lượt, 1 bộ chỉ có CPU. | Giao diện thử qua jsdom. Vite cảnh báo dung lượng gói. Chưa chạy tải mới. Dừng trước 6.5. |
| 15/12/2026 | 6.5 | Thêm exports.py và ExportLinks.tsx, xuất toàn bộ hoặc từng bộ so sánh. 42 test backend và 15 frontend đạt, build đạt với cảnh báo kích thước gói. API trả 200 cho ba định dạng. CSV và JSON khớp 7 lượt và chi phí từng lượt. Kiểm tra trực quan 3 trang PDF bằng Poppler. | Chưa đủ dữ liệu để công bố hạng nhất. Thử liên kết bằng jsdom, chưa thao tác trình duyệt thật. Dừng trước Phase 7. |
| 15/12/2026 | 7.1 | Thêm ghi dự báo trong forecast.py, ghép mốc trong accuracy.py và biểu đồ ForecastAccuracy.tsx. 47 test backend, 5 Forecast, 11 runner, 16 frontend và build đạt. Hai lần thử lỗi Windows bị loại. Lượt 1a3694bd đạt SLO, 5 cặp khớp, MAE 1,082 và RMSE 1,115 RPS. Đã khôi phục CPU HPA, 1/1 Pod Ready. | Xem dashboard/docs/phase7-forecast-verification.md. Giao diện thử bằng jsdom, Vite cảnh báo dung lượng. Dừng trước 7.2. |
| 15/12/2026 | 7.2 | Thêm Fixed 1–5 Pod và Stress giới hạn 20 RPS, 120 giây, 200 ms CPU/yêu cầu trong experiments.py, config.ts, Setup và Benchmark. Tách nhóm mở rộng trong Results, comparison và exports. 52 test backend, 5 Forecast, 11 runner, 17 frontend và build đạt. API xuất 3 định dạng trả 200. | Lượt 8fa4b1560b3f4b9a92c1da332b649775 trong results/extended chạy 40 giây, đỉnh 8 RPS, 199 yêu cầu, P95 67,803 ms, 0% vi phạm, 5/5 mẫu giữ 2 replica, 0,0002 USD. Đã khôi phục HPA CPU và 1/1 Pod Ready. Giao diện thử bằng jsdom. Vite cảnh báo dung lượng. Dừng trước 7.3. |
| 15/12/2026 | 7.3 | Thêm recovery.py, Recovery.tsx, tùy chọn đo sau tải 60/120/180 giây mặc định tắt, xuất riêng CSV/JSON/PDF. 58 test backend, 5 Forecast, 11 runner, 18 frontend và build đạt. Lượt da0daf4c có 56 mốc, tăng đến Ready sau 96 giây, thu hồi 146 giây, sau tải 0,001575 USD. Đối chiếu tại dashboard/docs/phase7-recovery-verification.md. | Đã kiểm tra API, PDF và jsdom, chưa kiểm tra trình duyệt thật. Vite cảnh báo dung lượng. Dừng trước Phase 8. |
| 15/12/2026 | 8.1 | Bỏ qua theo yêu cầu, giảm từ 32 xuống 31 việc. Ghi cách chạy thủ công bằng 2–3 lệnh trong DASHBOARD_PLAN.md. | Giữ nguyên số thứ tự và cấu hình benchmark. |
| 15/12/2026 | 8.2 | Thêm test_integration.py, integration.test.mjs, cập nhật trial.test.mjs và package.json. 61 test backend, 5 Forecast, 11 runner, 19 frontend, build và 1 test cluster đạt. Dừng 1112cbca, khôi phục HPA CPU, chạy 69dffaf1 đạt SLO và đối chiếu Lịch sử. Xem dashboard/docs/phase8-integration.md. | React trong jsdom, chưa kiểm tra trình duyệt thật. Mô phỏng 3 lỗi cách ly. Vite cảnh báo kích thước gói. Dừng trước 8.3. |
| 15/12/2026 | 8.3 | Benchmark 8f9f8431 đủ 27/27 lượt, tất cả đạt SLO, không thử lại. Đối chiếu summary k6 và chi phí CSV, trung vị chín nhóm, chín báo cáo CSV/JSON/PDF. Lưu tài liệu phase8-benchmark-verification.md, verify.py, audit.json và ZIP nguồn tại dashboard/docs/evidence/phase83. 108 SHA-256 khớp, ZIP và phần đầu/cuối PDF hợp lệ. git diff --check đạt. | RPS rẻ nhất trong bộ tải này, tiết kiệm 4,55–23,33% so với CPU. Chưa kiểm tra bố cục PDF hay trình duyệt thật. Sau chạy còn Forecast, app 1/1 Ready. Dừng trước 8.4. |
| 15/12/2026 | 8.4 | Thêm dashboard/README.md, cập nhật ba README và kiến trúc thực tế trong plan. Lazy-load Setup, Benchmark, Results, tách charts, thêm focus bàn phím, skip link, aria-current và CSS giảm chuyển động. navigation.test.mjs cùng bộ frontend đạt 20 test, backend đạt 61 test, CLI --help, bảy liên kết tài liệu và git diff --check đạt. Build không còn cảnh báo chunk trên 500 kB, entry 247 kB và charts 472 kB trước gzip. | Hoàn thành Phase 8 với 31/31 việc, 8.1 bỏ qua. Chưa kiểm tra trực quan trình duyệt thật và PDF benchmark cuối. Không chạy lại tải hoặc thay đổi cluster trong 8.4. |
