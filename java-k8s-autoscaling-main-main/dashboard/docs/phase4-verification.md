# Kiểm thử Phase 4 ngày 15/12/2026

Đã chạy API của dashboard trên cụm kind hiện có với k6 local. Mỗi lượt hoàn tất dùng một giai đoạn Custom dài 30 giây, tăng từ 2 lên 3 RPS. Các thông số khác nhau để kiểm tra hành vi của hệ thống nên không dùng bảng này để xếp hạng chính sách.

| Chính sách | CPU work | Mục tiêu P95 | Request | P95 | Vi phạm | Kết quả |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| HPA RPS | 50 ms | < 10 ms | 75 | 70,75 ms | 100% | Trượt ngưỡng kiểm thử có chủ đích |
| Forecast | 50 ms | < 500 ms | 74 | 58,36 ms | 0% | Đạt |
| HPA CPU | 100 ms | < 500 ms | 74 | 136,56 ms | 0% | Đạt |

- Tất cả lượt hoàn tất đều có tỷ lệ lỗi HTTP 0%. Mỗi lượt dùng 30 replica-giây, tương đương 0,000075 USD theo mô hình quy đổi. Đã tính lại P95 và tỷ lệ vi phạm từ NDJSON, chi phí từ CSV và kiểm tra cấu hình khớp giữa bản ghi lượt và báo cáo.
- Khi tạo tải, từng lượt chỉ có một chính sách hoạt động. Yêu cầu chạy lượt khác trả HTTP 409. Client HTTP mới đọc lại cùng ID và nhận được bản tin SSE chứa đúng cấu hình SLO. Forecast dùng 8 mẫu và dự báo trước 20 giây.
- Một lượt CPU riêng đã dừng sớm khi k6 đang chạy. Backend chuyển qua bước khôi phục, ghi cancelled, không tạo báo cáo hoàn tất và cho phép chạy lượt RPS tiếp theo. Sau chuỗi thử, HPA CPU hoạt động với 1/1 Pod Ready. Context mặc định vẫn là docker-desktop.
- React được kiểm thử riêng qua jsdom và API mô phỏng cho cả ba chính sách, gồm xác nhận, mở lại trang, khóa chính sách và dừng. Công cụ trình duyệt tích hợp không khởi tạo được nên chưa kiểm tra trực quan hay thao tác từ trình duyệt thật xuyên suốt tới cluster.

## Bằng chứng cục bộ

Tra các ID trong `results/dashboard/` trên máy thực nghiệm. Thư mục này không đưa lên Git.

| Lượt | ID |
| --- | --- |
| CPU hủy sớm | `12929c7f31134ed89e528aeeac537d98` |
| RPS | `c1c49bfd91ef44c8b32e95ced380e647` |
| Forecast | `7c6ce6932ac340b1a720c62238403091` |
| CPU | `b3548e5ca56c4e73832a1d48520bb58a` |
