# Kiểm chứng dự báo RPS · 15/12/2026

Lượt `1a3694bd0aa443a9928ec402759fda51` chạy bằng runner của dashboard trên `kind-autoscale-demo`, namespace `default`. Thử nghiệm Custom 60 giây, tải 2 → 4 → 2 → 2 RPS theo ba giai đoạn 20 giây. CPU work 30 ms, hồi quy 4 mẫu, dự báo trước 10 giây, mục tiêu 5 RPS/Pod. k6 ghi nhận 159 yêu cầu, P95 39,068 ms, lỗi HTTP và tỷ lệ vi phạm đều 0%.

## Đối chiếu tại thời điểm đích

Mỗi mốc đích là mốc đầu vào cuối cộng 10.000 ms. Thời điểm Prometheus đánh giá truy vấn RPS cửa sổ 30 giây khớp cả 5 mốc đích. Các giá trị sau đủ để tính lại sai số ngay cả khi dữ liệu cục bộ không còn.

| Mốc đầu vào (Unix ms) | Mốc đích (Unix ms) | Dự báo RPS | Thực tế RPS |
| ---: | ---: | ---: | ---: |
| 1797313794323 | 1797313804323 | 0.5720459236930977 | 1.600128010240819 |
| 1797313804330 | 1797313814330 | 2.108168493460275 | 3.1202496199695973 |
| 1797313814344 | 1797313824344 | 4.160332346530115 | 3.3602688215057204 |
| 1797313824353 | 1797313834353 | 4.388351068085447 | 2.800336040324839 |
| 1797313834364 | 1797313844364 | 3.1844003695036576 | 2.2001760140811264 |

MAE = 1,0824932243 RPS. RMSE = 1,1146166998 RPS. Đã tải dữ liệu từ API tệp, tính độc lập bằng tổng trị tuyệt đối và tổng bình phương, đối chiếu với API chi tiết. Xem [Lịch sử](http://127.0.0.1:5173/#history) và chọn mã bắt đầu bằng `1a3694bd`.

## Giới hạn

Đợt ngắn này xác minh cách đo. Năm cặp có cửa sổ quan sát chồng lấn, chưa đủ để đánh giá tổng quát mô hình. Hai lần thử ban đầu gặp lỗi in log k6 với bảng mã Windows và lỗi quyền ghi hồ sơ. Cả hai được đánh dấu lỗi hạ tầng và loại khỏi thống kê. Đã khôi phục HPA CPU sau khi thu dữ liệu.
