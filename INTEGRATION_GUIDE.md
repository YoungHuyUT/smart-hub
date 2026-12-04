# Tích hợp và giới hạn hiện tại

Ứng dụng là modular monolith Streamlit: `app.py` điều hướng giao diện, `shared/state.py` giữ dữ liệu dùng chung, mỗi `modules/sub01` đến `sub06` chứa nghiệp vụ riêng. Các thao tác ghi dùng chung khóa `STATE_LOCK` để tránh cập nhật chồng nhau trong một tiến trình.

## Luồng liên phân hệ

- SUB-01 tạo và tiêu thụ phiếu giữ xe; SUB-02 xác thực mã nhận xe, ghi chuyến và tạo nhu cầu sạc khi trả xe pin thấp.
- SUB-03 quản lý chỗ đỗ, phiếu đỗ và yêu cầu sạc xe cá nhân; SUB-04 xếp lịch cho cả xe cá nhân và xe dùng chung.
- SUB-05 điều phối xe, theo dõi tài nguyên và quản lý sự cố. Sự cố xe đang chạy chỉ kết thúc chuyến sau khi Operator xác nhận xe đã dừng an toàn; lịch trên trụ lỗi được giữ để Operator xử lý tại SUB-04.
- SUB-06 có 5 kịch bản What-if, chạy nền có thể hủy, đánh giá phương án theo nguồn lực thực tế và xuất CSV. Snapshot/kết quả nằm trong sandbox, không ghi vào trạng thái vận hành.

## Chạy trên Windows

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Tài khoản demo: `student` (Hồ Nguyễn Thùy Dung), `operator`; mật khẩu `123`. Student dùng được cả luồng **Đỗ & Sạc**; tài khoản demo `pstudent` đã được gỡ. Tài khoản demo chỉ phục vụ kiểm thử cục bộ.

## Kiểm tra

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s modules/sub04 -p "test_*.py" -v
```

`tests/test_ui_e2e.py` dùng Streamlit AppTest; cài dependencies từ `requirements.txt` trước khi chạy.

## Giới hạn

- Dữ liệu vận hành và sandbox nằm trong bộ nhớ, được khởi tạo lại khi tiến trình khởi động lại. Chỉ chạy một worker.
- Thiết bị, khóa xe và cảm biến được mô phỏng; chưa có lưu trữ bền vững hay tích hợp phần cứng.
- Lịch sạc chờ xử lý được biểu diễn bằng trạng thái xe `CHARGING`; trạng thái này chưa phân biệt rõ xe đang chờ với phiên sạc đang chạy.
- Mật khẩu mới dùng PBKDF2-SHA256 có salt. Mật khẩu SHA-256 cũ được nâng cấp khi đăng nhập; tài khoản demo vẫn dùng mật khẩu yếu và không dành cho triển khai công khai.
