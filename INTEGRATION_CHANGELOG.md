# Change log tích hợp

| Mã | File | Trước | Sau | Lý do |
|---|---|---|---|---|
| INT-01 | app.py | Menu SUB-01 đến SUB-06 | Menu chức năng theo role | Một sản phẩm thay vì sáu demo riêng |
| INT-02 | shared/state.py | `temporary_holds`/`shared_charging_requests` tạo động | Khai báo nhất quán ở seed | Schema chung minh bạch |
| INT-03 | sub02/service.py | Low-battery request `CRQ-` dùng `battery_level` trong private list | Gọi SUB-04 service, lưu `SHRQ-` với `current_battery` | Sửa contract SUB-02→04 |
| INT-04 | sub02/service.py | Code rỗng được coi như không cần kiểm tra | Bắt buộc code khớp | Phù hợp UC-04 |
| INT-05 | sub05/service.py | Gọi expire không có state, lỗi bị bỏ qua | Truyền `get_state()` | Đảm bảo reservation hết hạn khi mở dashboard |
| INT-06 | sub06/service.py | Chỉ đọc private charging_requests | Đếm cả shared_charging_requests | Simulation phản ánh thêm nhu cầu sạc xe dùng chung |
| INT-07 | shared/auth.py | Có thể tự tạo role Operator | Chỉ Student/Private EV Student đăng ký | Phù hợp quyền demo ban đầu |
| INT-08 | tests/ | Thiếu E2E service chung | Thêm 4 integration tests | Chặn regression khi ghép module |
| INT-09 | shared/auth.py | SHA-256 không salt | PBKDF2-SHA256 có salt; tự nâng cấp hash cũ khi đăng nhập; khóa thao tác đăng nhập/đăng ký | Tăng chi phí dò mật khẩu và tránh trùng ID khi đăng ký đồng thời |
| INT-10 | modules/sub02..05/service.py | Tương thích ngược nuốt lỗi ở lời gọi liên phân hệ | Gọi contract hiện hành trực tiếp; lỗi sự cố không còn bị bỏ qua | Không để UI báo thành công khi dữ liệu liên quan chưa được ghi |
| INT-11 | INTEGRATION_GUIDE.md, README.md | Tài liệu mâu thuẫn code và đường dẫn máy cá nhân | Cập nhật hướng dẫn chạy, luồng module và giới hạn đang có | Tài liệu khớp với bản code tích hợp |
| INT-12 | modules/sub06/, tests/ | Đề xuất chưa xét đủ thiếu hụt/công suất; ẩn một số chỉ số và thiếu CSV | Áp dụng ngưỡng năng lực đầy đủ, hiển thị mọi chỉ số, tách danh sách khuyến nghị, thêm CSV; giữ giao diện Figma hiện có | What-if phản ánh nguồn lực khả dụng và xuất được kết quả |
| INT-13 | requirements.txt | NumPy, Pandas, PyArrow gián tiếp và `.venv` đang chứa wheel CPython 3.13 cho Python 3.10 | Khai báo phiên bản tương thích và cài lại wheel `cp310` | Bảng Streamlit hoạt động với đúng ABI Python |
| INT-14 | modules/sub03/service.py | Gửi lại xác nhận cùng `holdId` báo lỗi sau khi hold bị tiêu thụ | Lưu `holdId` trên phiếu đỗ và trả kết quả cũ khi retry | Đảm bảo UC-06 idempotent theo FS-R07 |
| INT-15 | modules/sub05/service.py, modules/sub05/ui.py | Dừng phiên xe ngay khi báo sự cố; trụ sạc làm hủy lịch đang chạy | Chỉ kết thúc chuyến sau xác nhận xe dừng an toàn; giữ lịch trụ sạc để Operator xử lý tại SUB-04 | Tuân thủ FS-R05 và quyền sở hữu SUB-04 |
| INT-16 | shared/auth.py | Tên tài khoản mẫu `student` không khớp thành viên | Đổi tên hiển thị thành Hồ Nguyễn Thùy Dung | Dữ liệu demo đúng thành viên |
| INT-17 | modules/sub06/ui.py, tests/test_ui_e2e.py | Chạy mô phỏng tự chụp snapshot, Operator không thấy hoặc chủ động chọn thời điểm dữ liệu | Đặt nút chụp tại Phạm vi mô phỏng; chụp toàn mạng từ state dùng chung Student/Operator; hiện thời điểm và số Hub/xe/trụ; chạy kịch bản theo Hub chọn trên bản chụp đó | Làm rõ dữ liệu đầu vào và giữ kết quả sandbox chỉ đọc |

Các bug chưa sửa được liệt kê ở `INTEGRATION_GUIDE.md`. Thay đổi giữ cấu trúc modular monolith, không chuyển framework hay thêm database.
