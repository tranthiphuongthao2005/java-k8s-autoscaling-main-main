# Nghiệm thu 7.3 · Phản ứng và hồi phục sau tải

Ngày 15/12/2026, chạy một lượt HPA CPU Custom qua API trên kind-autoscale-demo, namespace default. Trong [Lịch sử](http://127.0.0.1:5173/#history), mở lượt `da0daf4c7a0b41f7b662913568226951` và chọn **Hồi phục JSON**. Tệp cục bộ là `results/dashboard/cpu-custom-da0daf4c7a0b41f7b662913568226951-recovery.json`.

## Kịch bản

HPA CPU 70%, 1–5 Pod, ổn định tăng 30 giây và giảm 60 giây. CPU work 100 ms mỗi yêu cầu. Giữ 1 RPS trong 10 giây, tăng lên 6 trong 10 giây, giữ 60 giây rồi giảm về 1 trong 10 giây. Quan sát sau tải 180 giây. k6 ghi nhận 439 yêu cầu, P95 130,573 ms, lỗi HTTP 0% và vi phạm 0%.

## Đối chiếu 56 mẫu Prometheus

| Giờ Việt Nam | Mốc | Mong muốn | Ready |
| --- | --- | ---: | ---: |
| 13:10:09 | Bắt đầu tải | 1 | 1 |
| 13:10:19 | Bắt đầu tăng tải | 1 | 1 |
| 13:11:24 | Lần đầu thấy yêu cầu tăng replica | 5 | 1 |
| 13:11:29 | Bắt đầu giảm tải | 5 | 1 |
| 13:11:40 | Kết thúc k6 | 5 | 1 |
| 13:11:55 | Lần đầu thấy Ready vượt mức nền | 5 | 5 |
| 13:13:25 | Thu hồi một phần | 2 | 2 |
| 13:13:55 | Trở về mức nền | 1 | 1 |
| 13:14:40 | Kết thúc quan sát | 1 | 1 |

- Từ đầu đoạn tăng tải tới mẫu Ready vượt nền là 96 giây. Mẫu đầu tiên này xuất hiện 15 giây sau khi k6 dừng.
- Từ đầu đoạn giảm cuối đến khi cả hai số replica về nền là 146 giây, tương ứng 135 giây sau khi kết thúc k6.
- Sau tải có 37 mốc, 36 khoảng dài 5 giây. Tích phân replica mong muốn là 5 × 105 + 2 × 30 + 1 × 45 = 630 Pod-giây, tương đương 10,5 Pod-phút. Đơn giá 0,009 USD/Pod-giờ cho chi phí 0,001575 USD, gồm cả Pod nền.
- Chi phí cửa sổ tải trong kết quả gốc và bảng xếp hạng vẫn là 0,000325 USD. Đã đối chiếu CSV, JSON và xem bản PDF kết xuất bằng Poppler. Sau thử nghiệm, HPA CPU hoạt động và Deployment có 1/1 Pod Ready.

Các mốc tính theo đồng hồ runner, làm tròn xuống giây và quan sát theo bước 5 giây. Độ trễ còn phụ thuộc lịch thu thập của Prometheus. Một lượt xác minh cách tính, chưa đại diện cho mọi kịch bản hoặc chính sách.
