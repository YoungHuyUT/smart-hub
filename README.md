# Smart E-Mobility Hub — Final Integrated MVP

Hệ thống điều phối phương tiện điện cho Khu đô thị ĐHQG-HCM (**CO3001 — Công nghệ Phần mềm**), hợp nhất trọn vẹn chuẩn giao diện **Mobile App Sinh viên** (`feature/student-ui`), **Web Console Điều hành Operator** (`feature/operator-ui`) và toàn bộ nghiệp vụ tích hợp liên phân hệ (`SUB-01` đến `SUB-06`).

## 1. Kiến trúc & Giao diện thống nhất theo Submission #2

- **Giao diện Sinh viên (Mobile App Frame `440px` — Hình 49–54):**
  - Luồng xác thực 3 màn hình (`Welcome` → `Tạo tài khoản mới` / `Đăng nhập`) với mật khẩu băm PBKDF2-SHA256.
  - Thanh điều hướng 4 tab ở đáy: **📍 Khám phá** (`SUB-01`), **🔖 Của tôi** (`SUB-02`), **⚡ Đỗ & Sạc** (`SUB-03`) và **👤 Hồ sơ**.
- **Giao diện Nhân viên vận hành (Operator Desktop Console — Hình 55–65):**
  - Thanh Sidebar 7 chức năng kèm icon SVG & huy hiệu đếm sự cố đang mở: **Tổng quan mạng lưới**, **Điều chuyển xe**, **Giám sát tài nguyên sạc**, **Ưu tiên yêu cầu sạc**, **Lập lịch sạc**, **Sự cố**, **What-if Simulation**.
- **Nghiệp vụ lõi & Đồng bộ trạng thái (`shared/state.py` & `modules/sub01..06/service.py`):**
  - Giữ nguyên giao diện dictionary của các SUB; lớp tương thích SQLite lưu từng nhóm state thành payload JSON riêng trong `data/operational_emobility.sqlite` và phiên/kết quả What-if trong `data/simulation_sandbox.sqlite`. Đây là bước chuyển đổi ít xâm lấn; chưa phải schema quan hệ chuẩn hóa từng entity.
  - Lệnh nghiệp vụ chạy trong transaction SQLite; WAL, `busy_timeout` và khóa theo tiến trình giúp các phiên/tiến trình trên cùng máy đọc trạng thái mới nhất và tránh ghi đè đồng thời.
  - Hai file database được tạo tự động khi chạy app lần đầu và đã được gitignore.
- **Luồng telemetry sensor (`modules/sensors/`):** Adapter GBFS đọc pin/trạng thái xe, tầm hoạt động và số liệu trạm khi feed công bố; adapter hỗ trợ payload GBFS 2.x theo ngôn ngữ và 3.x. Adapter Plug Charging đọc OCPI 2.2.1 cho trạng thái EVSE và công suất định mức. Bản tin được chuẩn hóa, giữ ID nguồn, thời điểm đo/nhận và ghi vào `data/sensor_telemetry_log.csv`. Operator nhìn thấy tóm tắt API mẫu ngay trên từng thẻ Hub. Các Hub seed `HUB-01`–`HUB-05` không bị sửa; dữ liệu nguồn nước ngoài được gán xác định làm dữ liệu mẫu cho Hub Việt Nam và được đánh dấu `SAMPLE_MAPPED`. Có thể khai báo crosswalk ID tường minh khi có vị trí khớp thật.

## 2. Hướng dẫn chạy ứng dụng (Windows PowerShell)

```powershell
Set-Location D:\MinhHuy\CNPM\smart-e-mobility-hub-integration-submission-review
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Tài khoản mẫu (Mật khẩu chung: `123`)
- **`student` / `123`** (`student@vnu.edu.vn`, Hồ Nguyễn Thùy Dung) — *Student*: Khám phá trạm, đặt/nhận/trả xe và dùng luồng **Đỗ & Sạc** (`SUB-01`, `SUB-02`, `SUB-03`).
- **`operator` / `123`** (`operator@vnu.edu.vn`) — *Operator*: Giám sát mạng lưới, điều chuyển xe, quản lý sự cố, ưu tiên & lập lịch sạc, chạy đủ 5 kịch bản What-if (`SUB-04`, `SUB-05`, `SUB-06`).

### Cấu hình nguồn sensor API

`secrets.toml` cục bộ chứa URL GBFS mẫu và Plug Charging key; file này đã được gitignore. Có thể thay URL GBFS hoặc khai báo crosswalk ID nếu tìm được nguồn khớp thật. Nguồn GBFS/Plug Charging ở nước ngoài được dùng làm dữ liệu mẫu cho Hub Việt Nam, không đại diện cảm biến tại các địa điểm đó. GBFS chỉ có pin khi feed công bố `current_fuel_percent`.

Khi Operator đang mở **Tổng quan mạng lưới**, dữ liệu API tự làm mới nền mỗi 3 phút. Nếu nguồn lỗi liên tiếp, hệ thống tự giãn lần thử tiếp theo từ 1 phút đến tối đa 30 phút; các phiên trình duyệt dùng chung lease SQLite để tránh gọi trùng. Nút **Làm mới dữ liệu API** vẫn cho phép Operator chủ động lấy snapshot ngay.

## 3. Thứ tự demo 6 phân hệ

1. Đăng nhập `student`, vào **Khám phá**, lọc và đặt xe tại một Hub. Mở **Của tôi** để nhận xe bằng mã mô phỏng. Trả xe với pin 12% để tạo nhu cầu sạc xe dùng chung.
2. Đăng nhập `student`, vào **Đỗ & Sạc**. Chọn ô có sạc và ca bao gồm giờ hiện tại nếu cần check-in ngay. Xác nhận phiếu, đăng ký sạc trong giờ đỗ và check-in qua **Phiếu đỗ & Lịch sạc của tôi**.
3. Đăng nhập `operator`, mở **Ưu tiên yêu cầu sạc**, chọn cùng Hub và bổ sung giờ cần xe cho yêu cầu xe dùng chung. Ngưỡng ưu tiên sạc là 30%. Ngưỡng vận hành của xe dùng chung là 20%. Xem phương án, xác nhận phần khả thi rồi đối chiếu công suất và trụ theo khung giờ. [Các bước demo SUB-04](modules/sub04/DEMO.md)
4. Mở **Tổng quan mạng lưới**, xem cảnh báo và tạo lệnh điều chuyển giữa hai Hub khả dụng. Sau đó dùng **Sự cố** để báo hỏng một trụ đã có lịch và xác nhận trụ thay thế ở **Lập lịch sạc**.
5. Trong **Tổng quan mạng lưới**, mở **Dữ liệu sensor · luồng thu thập** rồi bấm **Làm mới dữ liệu API** để lấy snapshot GBFS/Plug Charging. Tóm tắt pin xe, trạng thái xe/trụ API mẫu xuất hiện dưới từng thẻ Hub; bản tin đầy đủ có thể tải CSV. Dùng **Ghi snapshot mô phỏng từ state** làm phương án dự phòng.
6. Mở **What-if Simulation**, chọn Hub và chạy từng kịch bản. Trong khi một phiên còn chạy, có thể mở Dashboard rồi quay lại để hủy phiên. Kết quả lưu trong sandbox.

Đổi vai trò trong cùng tiến trình Streamlit hoặc mở nhiều phiên trình duyệt; dữ liệu nghiệp vụ được đọc/ghi qua hai SQLite file dùng chung trên máy. Khởi động lại tiến trình để phục hồi trạng thái đã lưu. SQLite phù hợp với demo và tải đọc nhiều; mỗi file vẫn chỉ có một writer tại một thời điểm, vì vậy cần load test trước khi cam kết 5.000 người hoạt động đồng thời. Không đặt WAL database trên network filesystem hoặc chia sẻ file giữa nhiều host. CSV telemetry vẫn được giữ lại. Số xe/trụ đang khả dụng không phải số người hiện diện; muốn đếm người cần cảm biến occupancy/cổng riêng.

## 4. Chạy bộ kiểm thử tự động

Xem [kịch bản kiểm thử 6 SUB và cách gửi nhánh cho nhóm](TEST_PLAN.md).

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s modules/sub04 -p "test_*.py" -v
```
