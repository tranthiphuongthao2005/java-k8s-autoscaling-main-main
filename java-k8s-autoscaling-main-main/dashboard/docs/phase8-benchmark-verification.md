# 8.3 — Benchmark 27 lượt

Bắt đầu ngày 15/12/2026 trên kind-autoscale-demo, namespace default. Mã benchmark `8f9f8431d8f2490a922a4bbf81057fdb`.

Đã hoàn tất ba chính sách CPU, RPS, Forecast với ba mẫu tải Burst, Periodic, Ramp, lặp ba lần. Mỗi lượt 140 giây, cooldown 60 giây, 100 ms CPU/request. SLO P95 dưới 500 ms, lỗi HTTP dưới 1%, tỷ lệ vi phạm dưới 5%. Dùng cấu hình mặc định của dashboard.

Cấu hình yêu cầu và trạng thái tạm được lưu tại `dashboard/backend/data/phase83/`. Dữ liệu gốc từng lượt lưu tại `results/dashboard/`. Hai thư mục này được Git bỏ qua. Bộ minh chứng cố định nằm tại [evidence/phase83](evidence/phase83/).

Kiểm tra API môi trường ban đầu xác nhận Docker, k6, metrics-server, adapter, Prometheus và ứng dụng sẵn sàng, HPA CPU active, 1 Pod Ready. Benchmark được gửi tới cùng API dùng bởi giao diện. Chưa kiểm tra bằng trình duyệt thật trong bước này.

## Kết quả

Chạy từ 13 giờ 33 phút 44 giây đến 15 giờ 21 phút 53 giây ngày 15/12/2026, giờ Việt Nam, tổng cộng 1 giờ 48 phút 9 giây. Đủ 27/27 lượt, tất cả đạt SLO, không thử lại hay bỏ lượt. Có chín nhóm hợp lệ, mỗi nhóm ba lượt. Ba bộ so sánh đều ở trạng thái ready.

| Mẫu tải | Chính sách | P95 trung vị, ms | Chi phí trung vị, USD | Tiết kiệm so với CPU |
| --- | --- | --- | --- | --- |
| Burst | CPU | 106,69 | 0,000825 | Mốc |
| Burst | RPS | 104,75 | 0,000700 | 15,15% |
| Burst | Forecast | 106,79 | 0,001000 | −21,21% |
| Periodic | CPU | 105,43 | 0,000550 | Mốc |
| Periodic | RPS | 104,63 | 0,000525 | 4,55% |
| Periodic | Forecast | 106,48 | 0,000775 | −40,91% |
| Ramp | CPU | 105,07 | 0,000750 | Mốc |
| Ramp | RPS | 104,99 | 0,000575 | 23,33% |
| Ramp | Forecast | 106,61 | 0,000950 | −26,67% |

Tỷ lệ lỗi HTTP và vi phạm SLO đều bằng 0 ở cả 27 lượt. RPS xếp hạng đầu trong cả ba bộ tải theo quy tắc hiện có. Forecast tăng chi phí trong cấu hình này. Ba lần lặp trên một cluster cục bộ chưa đủ để khái quát cho môi trường khác hoặc chứng minh khác biệt có ý nghĩa thống kê. Tải chưa tạo ra sự phân hóa về tỷ lệ vi phạm SLO.

Chi phí chỉ quy đổi từ số replica mong muốn và tài nguyên request trong cửa sổ tải, dùng 0,2 CPU và 0,25 GiB mỗi Pod, giá 0,04 USD/core-giờ và 0,004 USD/GiB-giờ. Đây là giả định của project. Chưa gồm cooldown, chuẩn bị, node, mạng và lưu trữ.

## Đối chiếu và minh chứng

- Kiểm tra đủ ba lần lặp cho mỗi cặp chính sách và mẫu tải.
- Đối chiếu số request, P95, lỗi HTTP và tỷ lệ vi phạm với summary trực tiếp của k6.
- Tính lại chi phí từ các khoảng thời gian liên tiếp trong CSV replica bằng tích phân từng đoạn. Đối chiếu trung vị P95 và chi phí của chín nhóm.
- Xuất chín file gồm CSV, JSON, PDF cho ba mẫu tải. CSV và JSON mỗi file có đúng chín mã lượt, số request, P95 và chi phí khớp dữ liệu gốc. PDF kiểm tra phần đầu và kết thúc file, chưa kiểm tra bố cục trực quan.
- Kiểm tra ZIP không lỗi và SHA-256 khớp cho 108 file gốc gồm run, results, summary và resources của 27 lượt.

[audit.json](evidence/phase83/audit.json) lưu kết quả kiểm tra, trung vị, thứ hạng và SHA-256. [source-data.zip](evidence/phase83/source-data.zip) chứa 108 file trên, cấu hình chính sách, trace Forecast và yêu cầu benchmark. Log request-level NDJSON của k6 vẫn ở results/dashboard và không đưa vào ZIP.

Các báo cáo Burst có mã `005a8050bf47`, Periodic có mã `643f4a52dd88`, Ramp có mã `3b02326f1e43`. Mở các file cùng mã trong thư mục minh chứng để xem CSV, JSON hoặc PDF.

Để kiểm tra lại với backend và dữ liệu gốc còn trên máy, chạy từ thư mục gốc project

```powershell
.\dashboard\backend\.venv\Scripts\python.exe dashboard/docs/evidence/phase83/verify.py
```

Lệnh chỉ đọc benchmark đã lưu và ghi lại báo cáo minh chứng. Muốn tái dựng trên máy khác, giải nén source-data.zip vào thư mục gốc rồi khôi phục bản ghi benchmark từ job.json vào hệ thống lưu trữ trước khi đối chiếu API. ZIP và SHA-256 có thể kiểm tra độc lập với API.

Sau benchmark, cluster connected, ứng dụng 1/1 Ready, metrics-server và adapter ready. Forecast là chính sách cuối còn chạy, HPA CPU/RPS đã được gỡ theo quy trình. Chưa thực hiện 8.4.

