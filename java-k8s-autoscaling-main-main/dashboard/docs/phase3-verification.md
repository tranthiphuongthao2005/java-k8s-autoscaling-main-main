# Nghiệm thu Phase 3 ngày 15/12/2026

Đã đối chiếu dữ liệu cấp cho biểu đồ qua SSE với Prometheus và Kubernetes trên cụm kind thật. Không kiểm tra trực quan trình duyệt trong lượt này. Giờ trong báo cáo là giờ Việt Nam (UTC+7).

## Môi trường và phạm vi

- Nối lại node cũ `autoscale-demo-control-plane` với mạng Docker `kind`. Context mặc định vẫn là `docker-desktop`. Dashboard dùng kubeconfig riêng trong thư mục data được Git bỏ qua.
- Spring Boot, Prometheus, Grafana, Metrics Server, Prometheus Adapter và k6 Operator đều sẵn sàng. Kiểm thử bằng k6 CLI portable v2.4.0 trên Windows, đã kiểm tra SHA-256.
- Backend trước đó nhầm CPU HPA và Deployment vì cùng tên. Đã sửa phân loại theo loại tài nguyên và thêm kiểm thử hồi quy.
- Chạy duy nhất CPU HPA, ngưỡng 70%, giới hạn 1–5 Pod, profile Burst 2→6→2 RPS. Không sử dụng kết quả này để xếp hạng chính sách.

## Báo cáo k6

Lượt `756a713a1ce447899b1df53b9dd185fa` chạy từ 05:13:50 đến 05:16:10. Cả 559 request cho kết quả P95 111,49426 ms, tỷ lệ lỗi HTTP 0%, tỷ lệ vi phạm 0%. Cả ba tiêu chí đều đạt. Từ 15 mẫu tài nguyên cách nhau 10 giây, tích phân số replica mong muốn được 330 replica-giây. Chi phí quy đổi bằng 330 / 3600 × 0,009 = **0,000825 USD**. Đã kiểm tra lại P95 và tỷ lệ vi phạm từ NDJSON, chi phí từ CSV. Ba giá trị trùng bản tin SSE cuối.

## Đối chiếu số liệu

Đọc 14 bản tin từ `/api/live/15` với 13 thời điểm biểu đồ riêng biệt (hai lần cuối trùng mốc). Với mỗi bản tin, truy vấn trực tiếp Prometheus qua `/api/v1/query` tại timestamp của điểm cuối. Cả bốn chỉ số khớp tại 13/13 mốc với sai số tuyệt đối cho phép 1e-7. Bảng dưới trích các mốc tiêu biểu. Cột cuối ghi lần đọc Deployment bằng kubectl ngay sau khi nhận bản tin.

| Mốc biểu đồ | CPU (core) | RAM (GiB) | RPS | Ready trên biểu đồ | Ready qua kubectl |
| --- | ---: | ---: | ---: | ---: | ---: |
| 05:13:15 | 0,0098 | 0,2347 | 0 | 1 | 1 |
| 05:14:45 | 0,3554 | 0,2374 | 5,0406 | 1 | 1 |
| 05:15:00 | 0,5184 | 0,2500 | 6,0010 | 1 | 2 |
| 05:15:15 | 1,2304 | 0,4653 | 6,0007 | 1 | 3 |
| 05:15:35 | 1,8848 | 0,6835 | 5,8407 | 3 | 3 |
| 05:16:05 | 2,6715 | 1,1020 | 2,0002 | 5 | 5 |
| 05:16:20 | 1,6783 | 1,1099 | 1,2800 | 5 | 5 |

Thẻ Ready lấy từ Kubernetes API khớp kubectl 14/14 lần. Bộ ba mong muốn, hiện tại, Ready khớp 13/14 lần. Lúc 05:15:19, thẻ báo 3/3/3 và kubectl báo 5/5/3. Sự kiện SuccessfulRescale cùng giây ghi nhận tăng từ 3 lên 5. Biểu đồ lấy mẫu Prometheus nên có thể cập nhật chậm hơn thẻ Kubernetes.

HPA tăng 1 → 2 → 3 → 5, sau đó giảm 5 → 3 → 2 → 1 lúc 05:16:50, 05:17:05 và 05:17:20. Đã xác nhận Deployment còn 1/1 Ready. Thời gian hồi phục sau tải nằm ngoài cửa sổ tính chi phí.

Dữ liệu thô ở `results/phase3-check/` trên máy thử nghiệm, gồm `verification.json`, summary, samples, resources, results và runner.log. Git bỏ qua thư mục này.
