# Smart E-Mobility Hub — Final Integrated MVP

Hệ thống điều phối phương tiện điện cho Khu đô thị ĐHQG-HCM (**CO3001 — Công nghệ Phần mềm**), hợp nhất trọn vẹn chuẩn giao diện **Mobile App Sinh viên** (`feature/student-ui`), **Web Console Điều hành Operator** (`feature/operator-ui`) và toàn bộ nghiệp vụ tích hợp liên phân hệ (`SUB-01` đến `SUB-06`).

Đọc [hướng dẫn kiến trúc và demo](docs/DEMO_GUIDE.md) để tập hai vòng Student ↔ Operator, hiểu SQLite và trình bày đúng phần sensor.

Xem thêm [tài liệu kiến trúc tổng thể và công nghệ](docs/ARCHITECTURE.md) để nắm cấu trúc hệ thống, trách nhiệm từng phân hệ, luồng dữ liệu, cấu hình và các giới hạn hiện tại.

## 1. Kiến trúc & Giao diện thống nhất theo Submission #2

- **Giao diện Sinh viên (Mobile App Frame `390px` — Hình 49–54):**
  - Mở app vào form đăng nhập (tên đăng nhập/email và mật khẩu); màn Welcome và đăng ký vẫn truy cập được. Mật khẩu được băm PBKDF2-SHA256.
  - Thanh điều hướng 4 tab ở đáy: **📍 Khám phá** (`SUB-01`), **🔖 Của tôi** (`SUB-02`), **⚡ Đỗ & Sạc** (`SUB-03`) và **👤 Hồ sơ**.
- **Giao diện Nhân viên vận hành (Operator Desktop Console — Hình 55–65):**
  - Thanh Sidebar 7 chức năng kèm icon SVG & huy hiệu đếm sự cố đang mở: **Tổng quan mạng lưới**, **Điều chuyển xe**, **Giám sát tài nguyên sạc**, **Ưu tiên yêu cầu sạc**, **Lập lịch sạc**, **Sự cố**, **What-if Simulation**.
- **Nghiệp vụ lõi & Đồng bộ trạng thái (`shared/state.py` & `modules/sub01..06/service.py`):**
  - Giữ nguyên giao diện dictionary của các SUB; lớp tương thích SQLite lưu từng nhóm state thành payload JSON riêng trong `data/operational_emobility.sqlite` và phiên/kết quả What-if trong `data/simulation_sandbox.sqlite`. Đây là bước chuyển đổi ít xâm lấn; chưa phải schema quan hệ chuẩn hóa từng entity.
  - Lệnh nghiệp vụ chạy trong transaction SQLite; WAL, `busy_timeout` và khóa theo tiến trình giúp các phiên/tiến trình trên cùng máy đọc trạng thái mới nhất và tránh ghi đè đồng thời.
  - Hai file database được tạo tự động khi chạy app lần đầu và đã được gitignore.
- **Luồng telemetry sensor (`modules/sensors/`):** Adapter giữ ID nguồn và thời điểm đo, ghi bản tin và xuất `sensor_telemetry_runtime.csv`. Khi bật API, GBFS và OCPI bổ sung dữ liệu đủ điều kiện vào kho demo. SQLite giữ kết quả trả xe và điều chuyển, xét lại các phiếu khi nguồn xe giảm, và chặn cập nhật sạc khi trụ đã hẹn báo sự cố.

## 2. Hướng dẫn chạy ứng dụng (Windows PowerShell)

```powershell
Set-Location 'C:\BachKhoa\Study\CNPM\smart-hub'
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:EMOBILITY_DATA_DIR = Join-Path (Get-Location).Path 'data\demo-mvp-final'
$env:EMOBILITY_SENSOR_OFFLINE = '1'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8505
```

### Tài khoản mẫu (Mật khẩu chung: `123`)
- **`student` / `123`** (`student@vnu.edu.vn`, Hồ Nguyễn Thùy Dung) — *Student*: Khám phá trạm, đặt/nhận/trả xe và dùng luồng **Đỗ & Sạc** (`SUB-01`, `SUB-02`, `SUB-03`).
- **`operator` / `123`** (`operator@vnu.edu.vn`) — *Operator*: Giám sát mạng lưới, điều chuyển xe, quản lý sự cố, ưu tiên & lập lịch sạc, chạy đủ 5 kịch bản What-if (`SUB-04`, `SUB-05`, `SUB-06`).

### Cấu hình nguồn sensor API

`secrets.toml` cục bộ chứa URL GBFS và Plug Charging key; file này đã được gitignore. Khi không có API Việt Nam, ứng dụng dùng API nước ngoài làm dữ liệu mô phỏng. Các crosswalk sau là tùy chọn nếu muốn gán thủ công một nguồn vào Hub:

```toml
[sensors]
gbfs_feed_url = "<GBFS discovery URL>"
gbfs_station_map = { "<GBFS station_id>" = "HUB-01" }
plug_location_map = { "<OCPI location_id>" = "HUB-01" }
```

Không cần khai báo crosswalk để chạy demo: bản tin chưa map được gán ổn định vào Hub mô phỏng theo tỷ trọng demo cố định HUB-01…HUB-05 là 32:25:20:14:9 (không suy ra từ feed API). Sau đó hệ thống lấy mẫu ổn định khoảng 5% số thực thể xe GBFS và EVSE Plug; không giới hạn tổng số theo kho Hub nội bộ. Với feed rất nhỏ, tổng mẫu có thể làm tròn lên ít nhất một thực thể. Dữ liệu thực thể vẫn đến từ API, nhưng phân bổ Hub mô phỏng không đại diện cho tỷ lệ hay vị trí thật tại Việt Nam. GBFS chỉ có pin khi feed công bố `current_fuel_percent`.

Khi một người dùng đăng nhập và đã cấu hình nguồn, hệ thống lên lịch làm mới nền sau khoảng 30 giây kể từ lần làm mới thành công. Khi các nguồn đều lỗi liên tiếp, hệ thống giãn nhịp thử lại. Nút **Cập nhật API** cho phép lấy snapshot theo yêu cầu. Để dùng API, chạy `Remove-Item Env:EMOBILITY_SENSOR_OFFLINE -ErrorAction SilentlyContinue` trước khi khởi động app. Để demo ngoại tuyến, đặt biến trên bằng `1` và dùng **Ghi snapshot cảm biến mô phỏng**.

## 3. Thứ tự demo 6 phân hệ

1. Đăng nhập `student`, vào **Khám phá**, lọc và đặt xe tại một Hub. Mở **Của tôi** để nhận xe bằng mã mô phỏng. Trả xe với pin 12% để tạo nhu cầu sạc xe dùng chung.
2. Đăng nhập `student`, vào **Đỗ & Sạc**. Chọn ô có sạc, ngày và ca, rồi nhập biển số khi xác nhận phiếu. Gửi yêu cầu sạc trong giờ đỗ bằng chính phiếu đó. Chọn ca bao gồm giờ hiện tại nếu muốn check-in ngay.
3. Đăng nhập `operator`, mở **Ưu tiên yêu cầu sạc**, chọn cùng Hub và bổ sung giờ cần xe cho yêu cầu xe dùng chung. Ngưỡng ưu tiên sạc là 30%. Ngưỡng vận hành của xe dùng chung là 20%. Xem phương án, xác nhận phần khả thi rồi đối chiếu công suất và trụ theo khung giờ. [Các bước demo SUB-04](modules/sub04/DEMO.md)
4. Mở **Tổng quan mạng lưới**, xem cảnh báo và tạo lệnh điều chuyển giữa hai Hub khả dụng. Sau đó dùng **Sự cố** để báo hỏng một trụ đã có lịch và xác nhận trụ thay thế ở **Lập lịch sạc**.
5. Trong **Tổng quan mạng lưới**, dùng **Cập nhật API** nếu đã cấu hình GBFS hoặc Plug Charging. Mở **Dữ liệu sensor · luồng thu thập** để xem nguồn, thời điểm ghi nhận và tải CSV. Có thể bấm **Ghi snapshot cảm biến mô phỏng** ngay trong khu vực đó để demo ngoại tuyến.
6. Mở **What-if Simulation**, chọn Hub và chạy từng kịch bản. Trong khi một phiên còn chạy, có thể mở Dashboard rồi quay lại để hủy phiên. Kết quả lưu trong sandbox.

Đổi vai trò trong cùng tiến trình Streamlit hoặc mở nhiều phiên trình duyệt; dữ liệu nghiệp vụ được đọc/ghi qua hai SQLite file dùng chung trên máy. Khởi động lại tiến trình để phục hồi trạng thái đã lưu. SQLite phù hợp với demo và tải đọc nhiều; mỗi file vẫn chỉ có một writer tại một thời điểm, vì vậy cần load test trước khi cam kết 5.000 người hoạt động đồng thời. Không đặt WAL database trên network filesystem hoặc chia sẻ file giữa nhiều host. CSV telemetry vẫn được giữ lại. Số xe/trụ đang khả dụng không phải số người hiện diện; muốn đếm người cần cảm biến occupancy/cổng riêng.

## 4. Chạy bộ kiểm thử tự động

Xem [kịch bản kiểm thử 6 SUB và cách gửi nhánh cho nhóm](TEST_PLAN.md).

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m unittest discover -s modules/sub04 -p "test_*.py" -v
```
