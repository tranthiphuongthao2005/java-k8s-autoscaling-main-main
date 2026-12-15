# Nghiệm thu hàng đợi benchmark · 15/12/2026

## Đợt ngắn trên kind-autoscale-demo

API tạo đợt `489f8ef11240443b8f796af21dfd7299` trong namespace `default`. Dùng HPA CPU 70%, 1–5 Pod, Custom 2 RPS, CPU work 30 ms, 20 giây mỗi lượt, nghỉ 3 giây. Mục tiêu là kiểm tra hàng đợi. Không dùng hai lượt này để xếp hạng chính sách.

| Lần | Mã lượt | Yêu cầu | P95 (ms) | Lỗi HTTP | Vi phạm SLO | Chi phí quy đổi (USD) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | `3027d7b39b834c7a8ba1651514025eec` | 39 | 44,69 | 0% | 0% | 0,00005 |
| 2 | `564b4e369f74400ba0ea3b764e776c21` | 39 | 41,74 | 0% | 0% | 0,00005 |

Đã đối chiếu `results/dashboard/cpu-custom-<mã lượt>-results.json` trên máy. Ngưỡng P95 dưới 500 ms, lỗi HTTP dưới 1%, vi phạm dưới 5%. Khi nhận yêu cầu tạm dừng, lượt 1 hoàn tất và API trả `paused`, lượt 2 vẫn `pending`. Sau yêu cầu tiếp tục, API ghi nhận nghỉ, kiểm tra, ổn định, kích hoạt, tạo tải và kết thúc với cả hai ô `passed`.

Sau khi khởi động lại API lúc đợt đã kết thúc, GET theo mã đợt trả đúng hai mã trên và trạng thái `passed`. Cụm còn HPA CPU và 1 Pod ứng dụng Ready.

## Kiểm thử tự động

- Backend mô phỏng hàng đợi 27 lượt với khóa CLI trong thời gian nghỉ, tạm dừng và dừng. Mô phỏng thiếu dữ liệu ở ô thứ hai, khởi tạo lại bộ quản lý từ SQLite, chạy lại đúng một ô, tiếp tục 25 ô còn lại. Thu được 27 mã hiện hành khác nhau, giữ mã lỗi trong lịch sử ô.
- Mô phỏng SQLite còn lượt đang chạy khi backend khởi động lại. Lượt này chuyển sang gián đoạn, lượt tiếp theo vẫn chờ. Không tự chạy lại.
- React dùng jsdom và API mô phỏng để tháo và gắn lại trang, kiểm tra ma trận, thao tác thử lại, tiếp tục, tạm dừng và xác nhận dừng.
- Chưa thử xuyên suốt bằng trình duyệt thật, chưa chủ động làm sập backend khi k6 đang chạy. Benchmark thật đủ 27 lượt thuộc Phase 8.
