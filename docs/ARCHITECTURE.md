# Kiến trúc tổng thể và công nghệ

Tài liệu này mô tả kiến trúc **đang có trong mã nguồn** của Smart E-Mobility Hub. Đối tượng đọc gồm khách hàng, người vận hành và lập trình viên mới tham gia dự án. Những ý tưởng chưa triển khai được ghi rõ là giới hạn hoặc hướng phát triển, không phải tính năng hiện hành.

## 1. Tổng quan sản phẩm

Smart E-Mobility Hub là ứng dụng web demo điều phối phương tiện điện tại các Mobility Hub. Hai vai trò dùng chung một ứng dụng và một kho dữ liệu:

- **Student:** tìm Hub, giữ và nhận xe dùng chung, trả xe; hoặc đặt chỗ đỗ và gửi yêu cầu sạc cho xe cá nhân.
- **Operator:** theo dõi mạng lưới, điều chuyển xe, xử lý sự cố, ưu tiên yêu cầu và lập lịch sạc; chạy mô phỏng What-if để xem tác động trước khi thao tác thật.

Ứng dụng là **modular monolith**: UI, nghiệp vụ và truy cập dữ liệu chạy trong cùng tiến trình Python/Streamlit. Các SUB là ranh giới tổ chức mã và trách nhiệm nghiệp vụ, không phải dịch vụ triển khai độc lập.

## 2. Sơ đồ ngữ cảnh

```mermaid
flowchart LR
    Student[Student<br/>Trình duyệt] -->|Tương tác Streamlit| App[Smart E-Mobility Hub<br/>Python + Streamlit]
    Operator[Operator<br/>Trình duyệt] -->|Tương tác Streamlit| App
    App --> Auth[Đăng nhập và phiên<br/>shared/auth.py]
    App --> Domain[SUB-01 đến SUB-06<br/>UI và service]
    Domain --> Operational[(SQLite vận hành)]
    Domain --> Sandbox[(SQLite mô phỏng)]
    GBFS[Nhà cung cấp GBFS] <-->|HTTPS / JSON| Sensor[Sensor adapters]
    OCPI[Plug Charging<br/>OCPI 2.2.1] <-->|HTTPS / JSON| Sensor
    Sensor --> Operational
    Sensor --> Telemetry[(CSV telemetry runtime)]
    App --> Telemetry
```

Trình duyệt chỉ hiển thị giao diện Streamlit. Các quy tắc như kiểm tra chỗ trống, trạng thái đặt xe, khả năng cấp trụ và giới hạn công suất được xử lý ở backend Python, không nằm trong trình duyệt. Mã nguồn hiện không có REST API riêng cho frontend.

## 3. Sơ đồ thành phần

```mermaid
flowchart TB
    Entry[app.py<br/>Khởi tạo và điều hướng theo vai trò]
    Entry --> Auth[shared/auth.py]
    Entry --> StudentUI[Student UI<br/>sub01/ui - sub03/ui]
    Entry --> OperatorUI[Operator UI<br/>sub04/ui - sub06/ui]
    StudentUI --> StudentServices[SUB-01 / SUB-02 / SUB-03 services]
    OperatorUI --> OperatorServices[SUB-04 / SUB-05 / SUB-06 services]
    StudentServices --> State[shared/state.py<br/>atomic transactions]
    OperatorServices --> State
    State --> Store[shared/sqlite_store.py<br/>JSON state adapter]
    Store --> DB1[(operational_emobility.sqlite)]
    Store --> DB2[(simulation_sandbox.sqlite)]
    OperatorUI --> SensorService[modules/sensors/service.py]
    SensorService --> GBFSAdapter[modules/sensors/gbfs.py]
    SensorService --> OCPIAdapter[modules/sensors/plug_ocpi.py]
    GBFSAdapter --> HTTP[modules/sensors/http.py]
    OCPIAdapter --> HTTP
    SensorService --> CSV[sensor_telemetry_runtime.csv]
    SensorService --> State
```

UI của Student và Operator được làm mới theo cơ chế rerun/fragment của Streamlit. Service nghiệp vụ được gọi trực tiếp trong cùng tiến trình; các luồng liên SUB cũng là lời gọi Python trực tiếp, không qua message broker.

## 4. Các mô-đun và trách nhiệm

| Thành phần | Trách nhiệm |
|---|---|
| `app.py` | Điểm khởi chạy; tạo khung Student/Operator, điều hướng trang, khởi động các tác vụ định kỳ và gọi UI theo vai trò. |
| `shared/auth.py` | Đăng nhập, đăng ký Student, đăng xuất và lưu thông tin phiên vào Streamlit session. |
| `shared/constants.py` | Vai trò, trạng thái vòng đời tài nguyên và nhãn dùng chung. |
| `shared/state.py` | Tạo dữ liệu demo, cung cấp state dùng chung, transaction boundary và các phép kiểm tra tính khả dụng chung. |
| `shared/sqlite_store.py` | Adapter tương thích giữa dictionary Python hiện có với các bảng SQLite lưu payload JSON. |
| `modules/sub01/` | Khám phá Hub, lọc nguồn xe và quản lý reservation trước khi nhận xe. |
| `modules/sub02/` | Nhận xe, quản lý chuyến, trả xe và các ngoại lệ liên quan. |
| `modules/sub03/` | Đỗ xe cá nhân, phiếu đỗ, check-in/check-out và yêu cầu sạc xe cá nhân. |
| `modules/sub04/` | Hàng đợi/ưu tiên yêu cầu sạc, lập và xác nhận lịch, theo dõi phiên và thay trụ. Nhận yêu cầu từ SUB-02 và SUB-03. |
| `modules/sub05/` | Dashboard mạng lưới, điều chuyển xe, audit log và hồ sơ sự cố. |
| `modules/sub06/` | Chụp snapshot, chạy các kịch bản What-if, lưu kết quả và tạo đề xuất; không tự thực thi đề xuất lên vận hành. |
| `modules/sensors/` | Adapter GBFS/OCPI, thu thập telemetry, đồng bộ một phần tồn kho demo và cung cấp trạng thái nguồn dữ liệu. |
| `tests/` | Kiểm thử service, luồng liên phân hệ, giao diện Streamlit và hồi quy đồng bộ sensor. |
| `docs/`, `TEST_PLAN.md` | Hướng dẫn demo, kiểm thử và thông tin kỹ thuật liên quan. |

### Quy tắc phụ thuộc khi thay đổi mã

1. Widget và điều hướng thuộc UI; quy tắc và chuyển trạng thái thuộc `service.py`.
2. Service dùng `shared.state.atomic` cho thay đổi dữ liệu vận hành. Các cập nhật nhiều bước phải nằm trong cùng transaction để tránh ghi một phần.
3. Mô-đun khác gọi service công khai của SUB sở hữu nghiệp vụ thay vì tự thay đổi bản ghi đó. Ví dụ, SUB-02 gọi SUB-01 khi tiêu thụ reservation sau khi nhận xe.
4. Adapter bên ngoài chuyển dữ liệu về dạng telemetry chuẩn trước khi phần còn lại của ứng dụng sử dụng.
5. SUB-06 chỉ làm việc trên snapshot sandbox. Chạy mô phỏng hoặc xem khuyến nghị không làm thay đổi tài nguyên đang vận hành.

## 5. Các luồng nghiệp vụ liên phân hệ

### Xe dùng chung

1. Student tìm Hub và tạo reservation ở SUB-01.
2. SUB-02 xác minh reservation/xe và mở chuyến; thao tác thành công tiêu thụ reservation.
3. Khi trả xe, SUB-02 cập nhật xe, pin và chỗ đỗ. Pin thấp có thể tạo nhu cầu sạc cho SUB-04.
4. Operator xem và xác nhận lịch sạc tại SUB-04; phân bổ chỉ được giữ sau khi xác nhận phương án.

### Xe cá nhân

1. Student giữ ô đỗ có cổng sạc tại SUB-03, gắn phiếu với biển số và khoảng thời gian.
2. Yêu cầu sạc phải phù hợp với điều kiện phiếu đỗ và được chuyển vào luồng xử lý của SUB-04.
3. Operator lập/xác nhận lịch; trạng thái lịch và sự cố tài nguyên được chia sẻ cho màn Student.

### Điều chuyển và sự cố

SUB-05 kiểm tra xe đủ điều kiện và sức chứa đích, giữ xe/chỗ trước khi xuất phát, rồi ghi nhận hoàn tất sau khi Operator xác nhận đã đến. Sự cố được quản lý theo tài nguyên và có thể ảnh hưởng khả năng đặt, điều chuyển hoặc lập lịch tại các SUB khác.

## 6. Công nghệ

| Lớp | Công nghệ hiện dùng |
|---|---|
| Ngôn ngữ | Python; cấu hình Dev Container hiện tại dùng Python 3.11. Repo chưa khai báo dải phiên bản Python bằng metadata package. |
| Web UI và runtime | Streamlit (`requirements.txt` giới hạn từ 1.40 đến trước 2.0), chạy UI và backend trong cùng ứng dụng. |
| Lưu trữ | SQLite từ thư viện chuẩn Python; JSON để biểu diễn state dictionary; CSV cho nhật ký telemetry runtime. |
| Xử lý dữ liệu | NumPy, pandas và PyArrow được khai báo trong `requirements.txt` cho các chức năng xử lý/báo cáo. |
| HTTP tích hợp | `urllib` của Python; adapter yêu cầu HTTPS và xử lý JSON, lỗi mạng/HTTP cùng conditional GET cho GBFS. |
| Kiểm thử | pytest và các test `unittest`; kiểm thử UI dùng Streamlit AppTest ở các luồng tương ứng. |
| Môi trường phát triển | `.devcontainer/devcontainer.json` cho VS Code Dev Containers/Codespaces; không đồng nghĩa với cấu hình triển khai production. |

Các phiên bản phụ thuộc chính được quản lý trong [`requirements.txt`](../requirements.txt) và [`requirements-dev.txt`](../requirements-dev.txt).

## 7. Dữ liệu và lưu trữ

### Hai SQLite store

Mặc định dữ liệu nằm trong thư mục `data/`; có thể đổi thư mục bằng biến môi trường `EMOBILITY_DATA_DIR`.

| File | Nội dung |
|---|---|
| `operational_emobility.sqlite` | Tài khoản demo, Hub, xe, phiếu, chuyến, chỗ đỗ, yêu cầu/lịch sạc, điều chuyển, sự cố, audit và state sensor cần cho UI. |
| `simulation_sandbox.sqlite` | Phiên mô phỏng và kết quả What-if. |

`SQLiteStateStore` không ánh xạ từng entity thành bảng quan hệ chuẩn hóa. Mỗi nhóm state cấp cao được lưu thành payload JSON trong một hàng của bảng state tương ứng. Đây là adapter giúp giữ các service dictionary-based trong MVP; không nên hiểu cấu trúc này là schema dữ liệu quan hệ cuối cùng.

Store dùng transaction SQLite, `WAL`, `busy_timeout` và khóa trong tiến trình. State được tải lại từ SQLite để các phiên trên cùng máy nhìn thấy thay đổi mới. Mỗi file SQLite chỉ thực hiện một giao dịch ghi tại một thời điểm. SQLite/WAL không phù hợp để đặt file trên network filesystem hoặc dùng chung trực tiếp giữa nhiều host.

### Telemetry

- Dữ liệu sensor runtime được ghi vào `data/sensor_telemetry_runtime.csv`; file này được gitignore.
- [`data/sensor_telemetry_log.csv`](../data/sensor_telemetry_log.csv) là dữ liệu tham khảo có trong repository, không phải database vận hành.
- Mỗi observation có nguồn, entity, metric, giá trị, đơn vị, thời điểm đo/nhận và chất lượng dữ liệu.

## 8. Tích hợp sensor

### Nguồn và chuẩn dữ liệu

- **GBFS:** discovery feed và các feed xe/trạm; mức pin chỉ có khi nhà cung cấp công bố trường tương ứng.
- **Plug Charging OCPI 2.2.1:** dữ liệu location, EVSE, connector, trạng thái và công suất được công bố. API cần token do nhà cung cấp cấp.
- **DemoSensorAdapter:** tạo observation mô phỏng từ state hiện tại, không kết nối thiết bị vật lý.

Các adapter trong `modules/sensors/` chuẩn hóa kết quả về telemetry chung. GBFS feed được tải đồng thời và hỗ trợ ETag/Last-Modified; các nguồn được gọi qua HTTPS. Tác vụ làm mới tự động chạy nền trong tiến trình ứng dụng, có lịch thử lại/backoff và có thể được Operator yêu cầu cập nhật thủ công.

### Mapping và giới hạn ý nghĩa

Có thể khai báo crosswalk ID nguồn → ID Hub hiện có trong các mục `sensors.gbfs_station_map` và `sensors.plug_location_map` của `.streamlit/secrets.toml`. Nếu không khai báo mapping, dữ liệu nguồn nước ngoài có thể được lấy mẫu ổn định và gán vào các Hub demo theo tỷ trọng cố định để minh họa giao diện. Đây là **phân bổ mô phỏng**, không khẳng định nguồn API ở vị trí đó hoặc phản ánh phân bố thực tế tại Việt Nam.

Khi đồng bộ, dữ liệu GBFS/OCPI được dùng để bổ sung/cập nhật một phần tồn kho demo, song song với việc lưu telemetry. Vì vậy không phải mọi bản ghi feed đều là tài nguyên vận hành đã được xác minh. Xe đang có chuyến, điều chuyển, sự cố hoặc lịch sạc được bảo vệ khỏi một số cập nhật đồng bộ nhằm tránh ghi đè nghiệp vụ.

GBFS/OCPI không cung cấp số người đang hiện diện tại Hub. Ứng dụng cũng chưa điều khiển khóa xe, BMS hay trụ sạc vật lý.

## 9. Cấu hình, bảo mật và dữ liệu nhạy cảm

- Mẫu cấu hình an toàn để tham khảo là [`.streamlit/secrets.toml.example`](../.streamlit/secrets.toml.example). File `.streamlit/secrets.toml` cục bộ đã được gitignore; không commit file này hoặc ghi token vào log/tài liệu.
- Có thể cấu hình qua Streamlit secrets hoặc các biến môi trường `GBFS_FEED_URL` và `PLUG_API_KEY`. `EMOBILITY_SENSOR_OFFLINE=1` tắt việc gọi nguồn API cho tiến trình hiện tại.
- Mật khẩu tài khoản được băm PBKDF2-HMAC-SHA256 với salt riêng. Đăng ký mới chỉ cho phép vai trò Student; tài khoản Operator trong bản demo được seed sẵn.
- Tài khoản/định danh demo và cơ chế phân quyền hiện tại phục vụ trình diễn, không thay thế hệ thống IAM, quản lý bí mật, audit bảo mật hay chính sách mật khẩu production.
- Dữ liệu như email, biển số và giao dịch lưu cục bộ trong SQLite. Cần xác định chính sách truy cập, backup, retention và xóa dữ liệu trước khi dùng dữ liệu khách hàng thật.

Nếu một API key thật từng được chia sẻ ngoài kênh bí mật, hãy thu hồi/cấp lại key từ nhà cung cấp; chỉ xóa khỏi file hiện tại không làm key cũ mất hiệu lực.

## 10. Chạy và kiểm thử

Ví dụ PowerShell trên Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:EMOBILITY_DATA_DIR = Join-Path (Get-Location).Path 'data\local-demo'
$env:EMOBILITY_SENSOR_OFFLINE = '1'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Chạy kiểm thử:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m unittest discover -s modules/sub04 -p "test_*.py" -v
```

Các test hiện có bao phủ nghiệp vụ, ngoại lệ liên SUB, UI end-to-end, đồng bộ sensor và cô lập dữ liệu mô phỏng. Xem [`TEST_PLAN.md`](../TEST_PLAN.md) và [`docs/DEMO_GUIDE.md`](DEMO_GUIDE.md) để biết kịch bản kiểm thử/demo chi tiết.

## 11. Giới hạn kiến trúc hiện tại

Đây là MVP/demo đơn máy, không phải cấu hình production đã được chứng nhận tải:

- Chưa có API gateway/REST service tách biệt, message broker, hàng đợi bền vững, hệ thống phân tán hoặc hạ tầng triển khai production được định nghĩa trong repository.
- Tác vụ sensor và simulation nền chạy bằng thread trong tiến trình; restart tiến trình sẽ dừng các công việc đang chạy.
- SQLite và state dạng JSON phù hợp với tải demo cần lưu bền vững, nhưng cần đo tải và thiết kế lại trước khi cam kết số lượng người dùng đồng thời lớn hoặc triển khai nhiều host.
- Một số hành động thiết bị (mở khóa, dữ liệu pin trả xe, đo sensor) được mô phỏng.
- Nguồn GBFS/OCPI bên ngoài có thể không cùng vị trí hoặc cùng nhà vận hành với các Hub trong dữ liệu demo.
- Repository không định nghĩa pipeline CI/CD, Docker image hay cấu hình hạ tầng production; cần thiết kế riêng theo môi trường khách hàng.

## 12. Lộ trình đọc code để hiểu sâu

Đừng cố đọc từng dòng theo thứ tự file. Hãy theo một yêu cầu từ giao diện tới dữ liệu, rồi dùng luồng đó để suy ra kiến trúc:

1. **Điều hướng ứng dụng:** đọc [`app.py`](../app.py), đặc biệt phần cuối file. Xác định lúc chưa đăng nhập thì app dừng ở đâu, role nào thấy Student UI, role nào thấy Operator sidebar, và module UI nào được gọi.
2. **Đăng nhập:** đọc [`shared/auth.py`](../shared/auth.py). Tách ba khái niệm: bản ghi user nằm trong state SQLite, mật khẩu lưu dạng hash, còn user hiện tại của mỗi tab nằm trong `st.session_state`.
3. **Transaction và lưu trữ:** đọc [`shared/state.py`](../shared/state.py) cùng [`shared/sqlite_store.py`](../shared/sqlite_store.py). Theo dấu `@atomic`, `get_state()` và `SQLiteStateStore.transaction()`; đừng nhầm dictionary trong service là database lâu dài.
4. **Xe dùng chung:** lần theo `modules/sub01/ui.py` → `modules/sub01/service.py:create_reservation` → `modules/sub02/ui.py` → `modules/sub02/service.py:pickup_vehicle` / `return_vehicle` → `modules/sub04/service.py:receive_shared_vehicle_charging_need`.
5. **Xe cá nhân:** lần theo `modules/sub03/ui.py` → `modules/sub03/service.py:request_charging_at_hub` → `modules/sub04/service.py` để thấy điều kiện phiếu đỗ, yêu cầu sạc, lập lịch và xác nhận là các bước riêng.
6. **Vận hành:** đọc [`modules/sub05/service.py`](../modules/sub05/service.py) cho điều chuyển/sự cố và [`modules/sub04/service.py`](../modules/sub04/service.py) cho phân bổ sạc.
7. **What-if:** đọc [`modules/sub06/service.py`](../modules/sub06/service.py) từ `get_network_snapshot` tới `start_simulation`; kiểm chứng rằng snapshot được sao chép và kết quả ghi vào sandbox.
8. **Sensor:** đọc [`modules/sensors/service.py`](../modules/sensors/service.py) trước, sau đó [`modules/sensors/gbfs.py`](../modules/sensors/gbfs.py), [`modules/sensors/plug_ocpi.py`](../modules/sensors/plug_ocpi.py) và [`modules/sensors/http.py`](../modules/sensors/http.py). Phân biệt “đọc feed”, “lưu observation” và “đồng bộ tài nguyên demo”.
9. **Đối chiếu bằng test:** xem [`tests/test_workflows.py`](../tests/test_workflows.py), [`tests/test_exception_flows.py`](../tests/test_exception_flows.py), [`tests/test_sensor_sync_regressions.py`](../tests/test_sensor_sync_regressions.py) và [`tests/test_ui_e2e.py`](../tests/test_ui_e2e.py). Khi bảo vệ một nhận định, nêu cả file triển khai lẫn ca test tương ứng.

### Từ điển mô hình nghiệp vụ

| Khái niệm | Ý nghĩa trong code | Điểm cần phân biệt |
|---|---|---|
| Hub | Điểm tập kết có xe, chỗ đỗ và trụ sạc trong dữ liệu vận hành. | Một Hub seed không tự động đồng nghĩa với địa điểm thật của một nhà cung cấp sensor. |
| Reservation | Giữ quyền nhận xe tại một Hub trong thời hạn nhất định. | Reservation chưa gắn với một xe cụ thể; xe được chọn và kiểm tra lại lúc pickup. |
| Trip | Một chuyến đi cụ thể, gắn Student, reservation và xe. | Chỉ bắt đầu sau khi pickup hợp lệ; trả xe đóng trip và bàn giao tài nguyên. |
| Parking reservation | Giữ chỗ đỗ cho xe cá nhân trong một khoảng thời gian; có thể yêu cầu chỗ có sạc. | Khác với reservation xe dùng chung và khác với lịch sạc. |
| Charging request | Nhu cầu sạc, từ xe cá nhân hoặc xe dùng chung. | SUB-04 quản lý thứ tự ưu tiên và phân bổ; một yêu cầu chưa chắc đã có trụ. |
| Charging schedule | Phương án/lịch gắn với một yêu cầu, trụ và thời gian. | `PROPOSED` là đề xuất; chỉ sau xác nhận mới giữ phân bổ. |
| Dispatch order | Lệnh chuyển xe giữa hai Hub, có các bước chuẩn bị, xuất phát và xác nhận đến. | Tạo lệnh giữ tài nguyên; không có nghĩa xe đã đến Hub đích. |
| Incident | Hồ sơ sự cố trên Hub hoặc tài nguyên. | Có thể khóa tài nguyên; việc xóa cảnh báo không thay cho bước xử lý/đối soát. |
| Telemetry | Quan sát có nguồn, metric, giá trị và timestamp. | Observation không mặc nhiên là trạng thái nghiệp vụ đã được xác minh. |
| Snapshot | Bản sao state tại thời điểm mô phỏng. | Không phải bản ghi vận hành mới và không được ghi ngược vào kho vận hành. |

Một mẹo trả lời: trước hết xác định đang nói về **nhu cầu**, **đề xuất**, **phân bổ đã xác nhận**, hay **trạng thái thiết bị**. Nhiều câu hỏi “xoáy” bắt nguồn từ việc gọi các khái niệm này bằng cùng một từ như “đã đặt”.

## 13. Đi sâu vào transaction và vòng đời trạng thái

### Một thao tác ghi đi qua những bước nào?

```mermaid
sequenceDiagram
    actor User as Student / Operator
    participant UI as Streamlit UI
    participant S as SUB service (@atomic)
    participant DB as SQLiteStateStore
    User->>UI: Bấm xác nhận
    UI->>S: Gọi service với input đã nhập
    S->>DB: BEGIN IMMEDIATE
    DB->>DB: Đọc state mới nhất từ SQLite
    S->>S: Kiểm tra điều kiện và cập nhật state
    S->>DB: So sánh payload trước/sau, ghi các nhóm đổi
    DB->>DB: COMMIT
    S-->>UI: Trả kết quả nghiệp vụ
    UI-->>User: Hiển thị thành công hoặc lý do từ chối
```

Trong triển khai, `@atomic` ở [`shared/state.py`](../shared/state.py) mở transaction vận hành và khóa trong tiến trình. `BEGIN IMMEDIATE` lấy lượt ghi trước khi kiểm tra/cập nhật, để hai thao tác ghi cạnh tranh không cùng quyết định dựa trên một lượt đọc cũ. [`shared/sqlite_store.py`](../shared/sqlite_store.py) chỉ ghi lại các state collection có payload đổi. Lượt đọc có thể dùng `read_only=True`.

Các lời gọi `@atomic` lồng nhau trên **cùng store và cùng thread** dùng transaction ngoài cùng; chúng không mở transaction SQLite mới. Vì thế SUB-02 gọi SUB-01/SUB-03/SUB-04 trong một thao tác trả xe vẫn cùng nằm trong biên transaction vận hành. Đây không phải distributed transaction: operational DB và simulation DB là hai file, không có commit nguyên tử xuyên qua cả hai.

Ngoại lệ cần hiểu kỹ: không phải mọi kết quả thất bại đều ném exception. Một số service trả `{ok: False, ...}` sau khi chủ động không sửa dữ liệu; một số luồng đã bắt lỗi và ghi trạng thái `reconciliation` để lần sau thử tiếp. Vì hàm ngoài cùng kết thúc bình thường, marker đối soát đó được commit có chủ đích. Do đó khi đọc code hoặc trả lời “lỗi thì rollback không?”, cần nói **tùy luồng**: exception thoát khỏi transaction thì rollback; kết quả nghiệp vụ được xử lý và trả về bình thường có thể giữ marker đối soát.

### Những chuyển trạng thái cần nắm

**Giữ và nhận xe**

```text
Reservation: PENDING ──pickup hợp lệ──> CONSUMED
             PENDING ──Student hủy───> CANCELLED
             PENDING ──quá hạn───────> EXPIRED

Trip:        chưa có ──pickup─────────> đang hoạt động
             đang hoạt động ──return─> kết thúc
```

Reservation giữ chỗ ở cấp Hub và trừ khả năng đáp ứng reservation tiếp theo. Lúc pickup, service vẫn kiểm tra quyền sở hữu, mã nhận, Hub của xe, pin và khả dụng; nếu kiểm tra thất bại, reservation vẫn có thể được dùng lại (ví dụ chọn xe khác). Điều này giải thích tại sao giữ xe chưa đồng nghĩa với xe đã được bàn giao.

**Trả xe và đối soát**

1. Service kiểm tra trip còn hoạt động, đúng chủ sở hữu, pin hợp lệ, Hub đích còn chỗ và tín hiệu đóng khóa đã xác nhận.
2. Nếu khóa chưa xác nhận, chuyến tiếp tục mở và chỗ đỗ không bị chiếm.
3. Sau xác nhận khóa, hệ thống ghi ý định bàn giao gồm Hub, pin và mô tả lỗi; sau đó mới ghi nhận ô đỗ, cập nhật xe và có thể tạo nhu cầu sạc.
4. Nếu các bước bàn giao sau đó lỗi, giữ thông tin đối soát để retry cùng thông tin và không cấp một ô khác tùy tiện. Nếu pin dưới ngưỡng vận hành, nhu cầu được chuyển sang hàng chờ SUB-04; nếu xe có sự cố, xe không được công bố là khả dụng.

Đây là mô phỏng quy trình ACK/reconciliation, không phải tích hợp khóa xe thật. Có thể tìm ca kiểm thử tương ứng bằng `test_acknowledged_return_can_retry_failed_charging_handoff_in_same_space` trong [`tests/test_exception_flows.py`](../tests/test_exception_flows.py).

**Yêu cầu và lịch sạc**

```text
Charging request: PENDING ──Operator xác nhận phân bổ──> CONFIRMED
                                      │
                                      └──thực hiện phiên──> COMPLETED / trạng thái kết thúc khác

Charging schedule: PROPOSED ──xác nhận──> CONFIRMED ──bắt đầu──> IN_USE ──đạt mục tiêu──> COMPLETED
```

Một đề xuất chỉ là phương án để người vận hành xem. Khi xác nhận, service kiểm tra lại trụ, công suất, thời gian và trạng thái yêu cầu so với dữ liệu hiện tại; nếu một phần không còn hợp lệ thì không được âm thầm coi đề xuất cũ là hợp lệ. Với xác nhận nhiều lịch, service kiểm tra trên bản sao kế hoạch rồi mới công bố kết quả cùng nhau.

**Điều chuyển**

```text
PREPARING ──Operator xuất xe──> TRANSITING ──Operator xác nhận đến──> COMPLETED
     └──hủy trước khi đi──> CANCELLED
```

Khi tạo lệnh, xe nguồn và ô đích được giữ. Khi xuất phát, mã đánh dấu xe đang điều chuyển; khi đến, hệ thống chuẩn bị cập nhật tất cả xe/chỗ trên state tạm rồi mới áp dụng. Vì vậy lỗi ở xe thứ hai không được phép để xe thứ nhất chuyển Hub một nửa. Hệ thống không tự nhận biết GPS/xe đã tới; Operator xác nhận bàn giao.

## 14. Tích hợp sensor và mô phỏng: những điểm dễ nhầm

Luồng cập nhật API gồm bốn pha:

1. Lấy cấu hình nguồn và xác nhận tiến trình không có lượt refresh khác đang giữ lease.
2. Gọi GBFS/OCPI ngoài transaction ghi nghiệp vụ; hai provider có thể được gọi đồng thời.
3. Chuẩn hóa, kiểm tra và lấy mẫu ổn định; lưu observation/snapshot.
4. Đồng bộ những entity đủ dữ liệu vào tài nguyên demo và giữ nguyên các tài nguyên đang có giao dịch hoặc sự cố cần bảo vệ.

**Lỗi provider không giống feed rỗng.** Khi một request lỗi hoặc payload không hợp lệ, nguồn đó được báo lỗi và snapshot/tồn kho thành công trước đó không bị xóa chỉ vì lần refresh lỗi. Khi provider trả về một feed rỗng hợp lệ, hệ thống có thể ghi snapshot rỗng và reconcile nguồn đó. Chi tiết này được kiểm tra trong [`tests/test_sensor_sync_regressions.py`](../tests/test_sensor_sync_regressions.py) và [`tests/test_final_demo_regressions.py`](../tests/test_final_demo_regressions.py).

Nguồn provider có thể là dữ liệu thật, nhưng cách phân bổ entity chưa map vào các Hub demo vẫn là quy tắc mô phỏng. Vì vậy câu trả lời chính xác cho “đây có phải dữ liệu của Hub ở Việt Nam không?” là: **không thể kết luận như vậy nếu chưa có feed và crosswalk được đơn vị vận hành xác nhận**.

Với What-if:

1. Chụp và deep-copy các collection cần thiết từ kho vận hành.
2. Chuẩn hóa snapshot để loại/đánh dấu tài nguyên đang giữ, chuyển, lỗi hoặc stale trước khi tính.
3. Chạy kịch bản trên snapshot; worker có thể chạy nền.
4. Lưu phiên/kết quả trong sandbox. Khuyến nghị là nội dung để Operator cân nhắc, không phải lệnh tự chạy.

Nếu bị hỏi “hủy simulation có rollback dữ liệu thật không?”, câu trả lời là không cần rollback dữ liệu thật vì kịch bản không chạy trên state vận hành. Hủy không cưỡng bức dừng thread Python đang tính; session được đánh dấu `CANCELLED`, worker kiểm tra trạng thái tại các checkpoint và trước khi commit, nên kết quả bị hủy không được ghi vào lịch sử như kết quả thành công. Kho vận hành vẫn tách riêng.

## 15. SUB-06 What-if: công thức và cách sinh khuyến nghị

### 15.1. Bản chất của mô hình

SUB-06 là **mô phỏng kịch bản tất định dựa trên luật (rule-based what-if)**, không phải AI, machine learning, tối ưu hóa vận trù hay dự báo từ dữ liệu lịch sử. Cùng một snapshot và cùng tham số sẽ cho cùng kết quả. Người Operator cung cấp giả định; chương trình tính chỉ số trước/sau, áp ngưỡng để phân loại vấn đề, rồi tìm một số hành động khả thi theo rule.

Luồng mã chính nằm trong [`modules/sub06/service.py`](../modules/sub06/service.py):

```text
get_network_snapshot
  -> validate_scenario_parameters
  -> _prepare_session (ghi session RUNNING vào sandbox)
  -> _calculate_result
       -> _simulate_<scenario> (metrics + assumptions)
       -> evaluate_simulation_impact (issues)
       -> generate_recommendations (actions)
  -> _commit_simulation_result (ghi kết quả vào sandbox)
```

UI chọn Hub/kịch bản/giả định và gọi `start_simulation` trong [`modules/sub06/ui.py`](../modules/sub06/ui.py). Engine xử lý trên snapshot; operational state không bị sửa. Kết quả được lưu ở `simulation_sandbox.sqlite`, lịch sử giữ tối đa 30 kết quả.

**Đầu vào:** bản chụp các nhóm Hub, xe, reservation, chuyến, chỗ đỗ, trụ, yêu cầu/lịch sạc, sự cố và điều chuyển; thời điểm snapshot; Hub đích; tham số do Operator nhập.

**Đầu ra:** mỗi metric có `before`, `after`, `unit`; danh sách `issues` có mã/mức độ/lý do; danh sách `recommendations` có hành động, tính khả thi, lý do và trang vận hành để Operator đi tiếp; giả định của mô hình và lý do không khả thi nếu có.

### 15.2. Snapshot có ý nghĩa gì?

`get_network_snapshot` deep-copy các collection được hỗ trợ, không thay đổi state gốc. Trên bản sao đó, code:

- Hết hạn các reservation quá giờ theo thời điểm chụp.
- Đánh dấu xe/chỗ đang được giữ bởi lệnh điều chuyển và các chỗ đang có temporary hold.
- Không tính xe/chỗ bị incident-blocked là `AVAILABLE`.
- Tính freshness/validity của Hub và trụ; Hub mất kết nối làm snapshot không hợp lệ, còn kịch bản sạc từ chối dữ liệu trụ stale/disconnected.
- Kiểm tra cấu trúc và các nhóm dữ liệu bắt buộc cho kịch bản.

Snapshot là **ảnh của state demo tại một thời điểm**, không phải bản sao lịch sử liên tục. Nếu vận hành thay đổi sau khi chụp, kết quả vẫn phản ánh snapshot cũ. Trước khi thực hiện hành động được gợi ý, service nghiệp vụ đích phải kiểm tra lại tài nguyên hiện tại.

### 15.3. Công thức từng kịch bản

Ký hiệu:

- `V`: số xe trong snapshot có `status = AVAILABLE` và pin `>= 20%` (xe đủ điều kiện vận hành trong mô hình).
- `D`: nhu cầu xe; `A`: số xe cá nhân gửi thêm; `O`: số ô `RESERVED` hoặc `IN_USE`.
- `C`: sức chứa bãi, tính bằng số ô không `UNAVAILABLE`; `R`: sức chứa slot reservation.
- `P`: số trụ có `status = AVAILABLE` và dữ liệu hợp lệ; `Q`: số yêu cầu sạc `PENDING`.
- `ceil(x)`: làm tròn lên số nguyên; `max(0, x)`: không cho số thiếu hụt âm.

| Kịch bản | Công thức chính trong code | Cách đọc kết quả |
|---|---|---|
| **Peak student arrivals / `metro_demand_surge`** | Nhu cầu sau `D₁ = ceil(D₀ × (1 + tăng% / 100))`. Thiếu trước `S₀ = max(0, D₀ − V)`; thiếu sau `S₁ = max(0, D₁ − V)`. | So sánh nhu cầu giả định với số xe đủ điều kiện trong snapshot của Metro. Kịch bản chỉ chạy khi Hub được chọn có tên chứa “metro”. |
| **Full parking / `hub_near_capacity`** | Xe thiếu `S = max(0, nhu cầu xe tăng − V)`. Ô chiếm sau `O₁ = O + A`; tỷ lệ bãi trước/sau `U₀ = 100 × O/C`, `U₁ = 100 × O₁/C`. Xe bị từ chối `J = max(0, O₁ − C)`. Slot đặt trước sau `R₁ = max(slot_đã_giữ, reservation_Pending) + nhu_cầu_xe_tăng`; tỷ lệ slot `100 × R₁/R`. | Phân biệt thiếu xe dùng chung, sức chứa vật lý của bãi và quota reservation. Trong mô hình, nhu cầu xe tăng thêm cũng được cộng vào nhu cầu slot reservation. |
| **Charging surge / `charging_pressure`** | `P₀ = số trụ AVAILABLE`; `P₁ = max(0, P₀ − trụ giả định lỗi)`; `Q₀ = số yêu cầu PENDING`; `Q₁ = Q₀ + yêu cầu tăng thêm`. Chưa phục vụ `U₀ = max(0, Q₀ − P₀)`, `U₁ = max(0, Q₁ − P₁)`. Yêu cầu mới được giả định phục vụ `N = min(yêu_cầu_tăng, max(0, P₁ − Q₀))`. | Mỗi trụ phục vụ tối đa một phiên trong khung đánh giá. Gom cả yêu cầu xe cá nhân lẫn xe dùng chung đang PENDING. Đây là đếm phiên/trụ, không phải bài toán xếp lịch theo kW và khoảng thời gian. |
| **Charging-point failures / `point_failures`** | Dùng cùng công thức `P₁` và `U₁` như Charging surge. Công suất trước `K₀ = Σ kW của trụ AVAILABLE`; giả định mất `F` trụ có công suất lớn nhất: `K_mất = tổng F công suất lớn nhất`; công suất sau `K₁ = max(0, K₀ − K_mất)`. | Mô hình chọn trụ công suất cao hỏng trước để tạo kịch bản bất lợi về kW. Đây là giả định worst-case, không dự đoán trụ nào thực sự sẽ hỏng. |
| **Vehicle concentration / `vehicle_concentration`** | Xe nguồn sau `Vₛ₁ = Vₛ₀ − M`; xe đích sau `Vₜ₁ = Vₜ₀ + M`. Bãi đích `O₁ = O₀ + M`; xe vượt chỗ `J = max(0, O₁ − C)`. | Giả định chuyển `M` xe từ Hub nguồn sang Hub đích, tổng số xe toàn mạng không đổi; mỗi xe chuyển đến chiếm một ô. Validation yêu cầu Hub nguồn khác Hub đích và `M` không vượt pool xe đủ điều kiện ở nguồn. |

#### Mô hình pin dùng chung cho các kịch bản

Các kịch bản có thể bổ sung metric pin:

1. Lấy các xe `AVAILABLE` ở Hub, có số pin hợp lệ; danh sách tính trung bình này **không lọc pin tối thiểu 20%** như pool `V` dùng để đánh giá khả dụng vận hành.
2. Sắp xếp pin giảm dần, lấy tối đa số chuyến giả định `T`; mỗi xe được chọn giảm `_BATTERY_PER_TRIP = 8` điểm phần trăm, không thấp hơn 0.
3. Nếu có `N` yêu cầu sạc mới được giả định phục vụ, sắp xếp pin sau chuyến tăng dần; lấy tối đa `N` xe pin thấp nhất, mỗi xe tăng `_BATTERY_PER_CHARGE = 15` điểm, không vượt 100.
4. Tính pin trung bình trước/sau trên nhóm xe đã lấy; đếm xe pin thấp theo ngưỡng `_LOW_BATTERY_THRESHOLD = 25`, điều kiện là **pin < 25%** (không phải `<= 25%`).

Đây là quy tắc phân bổ lượt đi/sạc cho mục đích minh họa. Không mô phỏng quãng đường, thời lượng sạc, đường đi, nhiệt độ, hiệu suất sạc hay dự báo SoC từ lịch sử.

### 15.4. Ví dụ tính tay: Peak student arrivals

Giả sử snapshot Metro có `V = 6` xe đủ điều kiện; Operator nhập nhu cầu nền `D₀ = 6` lượt và mức tăng `100%`:

```text
D₁ = ceil(6 × (1 + 100/100)) = 12 lượt
S₀ = max(0, 6 − 6) = 0 xe thiếu trước mô phỏng
S₁ = max(0, 12 − 6) = 6 xe thiếu sau mô phỏng
```

Metric `vehicle_shortage.after = 6` làm `evaluate_simulation_impact` tạo issue `vehicle_shortage` mức **high**. Sau đó `generate_recommendations` tìm Hub nguồn có thể cấp đủ 6 xe sau khi giữ các reservation và buffer. Nếu tìm được, gợi ý điều chuyển 6 xe; nếu không có nguồn đủ, danh sách gợi ý để trống và `infeasibility_reason` giải thích mạng lưới không đủ dự phòng.

Ví dụ này chứng minh phép tính, **không khẳng định snapshot hiện tại luôn có đúng 6 xe**, vì tồn kho có thể đổi sau sensor sync hoặc thao tác demo.

### 15.5. Từ metric tới issue: ngưỡng và mức độ

`evaluate_simulation_impact` là lớp diễn giải quy tắc, không tính lại mô phỏng:

| Điều kiện metric sau mô phỏng | Issue tạo ra | Mức độ |
|---|---|---|
| `vehicle_shortage > 0` | Thiếu xe dùng chung (`vehicle_shortage`) | High |
| `parking_utilization` hoặc `reservation_utilization >= 100%` | Chạm/vượt sức chứa (`*_full`) | High |
| Cùng các tỷ lệ trên nằm từ `80%` đến dưới `100%` | Gần đầy (`*_near_capacity`) | Medium |
| `unserved_charging_requests > 0` | Tồn đọng yêu cầu sạc (`charging_shortage`) | High |
| `available_charging_points.after < before` | Năng lực trụ sạc suy giảm (`charger_failure_impact`) | High nếu còn 0 trụ, nếu không Medium |
| `source_stock.after` tồn tại trong scenario concentration | Mất cân bằng (`vehicle_concentration_imbalance`) | High nếu xe nguồn còn `<= 1`, nếu không Medium |
| `low_battery_vehicles.after > 0` | Rủi ro pin thấp (`low_battery_risk`) | Medium |
| Không có issue nào | Không phát hiện vấn đề vượt ngưỡng (`no_issue_detected`) | Low |

Hai ngưỡng 20% pin vận hành và 25% pin thấp có mục đích khác nhau: **20%** quyết định xe có được tính là nguồn xe vận hành/điều chuyển; **dưới 25%** dùng để cảnh báo pin và ưu tiên sạc. Không gộp hai ngưỡng thành một.

### 15.6. Từ issue tới recommendation: vì sao code đưa ra được?

Hàm `generate_recommendations` dùng mã issue và metric để chọn nhánh rule. Sau đó các helper đếm nguồn lực trên **snapshot**:

| Issue | Rule chọn gợi ý | Điều kiện tối thiểu |
|---|---|---|
| `vehicle_shortage` | `_find_vehicle_donor`: chọn Hub khác có nhiều xe đủ điều kiện nhất; số xe cấp được = `AVAILABLE` có pin `>= 20%` − số xe đang giữ cho reservation − buffer. Nếu Hub có tối đa 3 xe thì giữ buffer 1; nếu nhiều hơn thì buffer 0. | Hub nguồn tồn tại, dữ liệu Hub `VALID`, đủ xe sau giữ chỗ/buffer, và Hub đích có ít nhất số ô `AVAILABLE` tương ứng với thiếu hụt. |
| `vehicle_concentration_imbalance` | Gợi ý cân bằng xe từ Hub đích về Hub nguồn theo `min(số xe đã dồn, số ô AVAILABLE ở Hub nguồn)`. Nếu nguồn gốc không có ô trống, tìm Hub khác có nhiều ô trống nhất. | Cần tìm được ô đỗ ở đích thay thế. Số xe đưa vào biểu mẫu còn được lọc theo xe `AVAILABLE`, không lỗi, pin `>=20%`. |
| `parking_utilization_*` | `_find_parking_alternative`: tìm Hub khác có đủ số ô `AVAILABLE`; chọn Hub có nhiều ô trống nhất. Số xe gợi ý không vượt overflow và sức chứa nhận. | Có Hub khác đủ chỗ. Đây là kiểm tra số ô trên snapshot, chưa tối ưu khoảng cách/ETA. |
| `reservation_utilization_*` | `_find_reservation_alternative`: tính slot trống = `max(0, reservation_capacity − max(reserved_slot_count, số reservation PENDING))`; chọn Hub có nhiều slot trống nhất và gợi ý người dùng chọn Hub đó. | Có Hub khác đủ số slot cho lượng nhu cầu giả định. |
| `charging_shortage` hoặc `charger_failure_impact` | `_find_charging_alternative`: tìm Hub khác có trụ `AVAILABLE` và data `VALID`; nếu không có Hub khác nhưng vẫn còn trụ tại chỗ khi có lỗi trụ, gợi ý Operator phân bổ lại tại chỗ. | Có ít nhất một trụ phù hợp theo snapshot. Đây chưa phải kiểm tra đầy đủ trùng khung giờ, connector, công suất, quãng đường đưa xe sang Hub khác. |
| `low_battery_risk` | Lấy `vehicle_ids` dưới 25% từ metric pin và gợi ý ưu tiên lập lịch sạc ở Hub đang chọn. | Số trụ đang `AVAILABLE` và data `VALID` tại chỗ phải `>= max(1, số xe pin thấp)`. Nếu không đủ, không đưa khuyến nghị này. |
| Không có issue | Khuyến nghị tiếp tục giám sát Dashboard. | Không có metric nào vượt ngưỡng hiện được phân loại. |

Nếu có vấn đề nhưng không có recommendation khả thi, engine đặt `infeasibility_reason` thay vì bịa ra một nguồn lực. Đó là lý do hai lần chạy cùng một kịch bản có thể có cùng cảnh báo nhưng một lần có gợi ý điều chuyển, lần kia không có: snapshot nguồn xe/chỗ/trụ hoặc reservation đã khác.

**Quan trọng:** “khả thi” trong SUB-06 là **lọc sơ bộ trên snapshot**, không phải cam kết lệnh thực thi chắc chắn thành công. Nút gợi ý chỉ đưa Operator sang trang vận hành và điền trước một số trường; nó không gọi `create_dispatch_order` hay xác nhận lịch. SUB-05/SUB-04 phải kiểm tra lại state hiện hành và yêu cầu Operator xác nhận. Đây là thiết kế có chủ ý để không cho kết quả mô phỏng tự thay đổi vận hành.

UI hiện trình bày từng biến thể đơn giản: **Full parking** nhập xe cá nhân gửi thêm và đặt nhu cầu xe dùng chung bằng 0; **Charging surge** nhập yêu cầu mới và đặt trụ lỗi bằng 0; **Charging-point failures** nhập số trụ lỗi và đặt yêu cầu tăng thêm bằng 0. Service engine vẫn nhận cả hai tham số trong từng cặp để kiểm thử/kịch bản kết hợp. Với Vehicle concentration, số xe hiển thị ở widget chỉ là gợi ý; validation phía service còn áp ngưỡng pin và cấu trúc snapshot. Vì vậy validation nghiệp vụ ở backend mới là điều kiện quyết định, không phải giới hạn hiển thị của widget.

### 15.7. Giả định và giới hạn cần nói rõ khi bị hỏi

- **Không có xác suất hay độ tin cậy thống kê.** Mức `high/medium/low` là severity theo rule, không phải confidence score.
- **Khung giờ UI hiện chưa tham gia công thức.** UI kiểm tra chuỗi giờ `HH:MM` và `end > start`, rồi lưu `time_window` để hiển thị/báo cáo. Engine hiện không phân bổ nhu cầu theo từng phút, không kiểm tra lịch chồng lấn theo khung này và không dùng thời lượng để tính kW hay số lượt phục vụ. Vì vậy không nên gọi đây là mô phỏng chuỗi thời gian.
- **Một trụ = tối đa một phiên trong kịch bản sạc.** Không xét một trụ phục vụ nhiều xe nối tiếp trong cửa sổ dài; không xét công suất yêu cầu của từng xe hoặc giới hạn tổng công suất Hub. kW chỉ dùng để báo phần công suất mất ở scenario lỗi trụ.
- **Sạc áp dụng +15 điểm pin cho xe được chọn**, không suy ra thời gian cần sạc từ kW, pin ban đầu, dung lượng pin hoặc hiệu suất.
- **Parking capacity** được lấy từ số ô không `UNAVAILABLE`; ô `RESERVED`/`IN_USE` tính là đã chiếm. Nhu cầu xe tăng trong scenario `hub_near_capacity` vừa tạo thiếu xe vừa được cộng vào reservation demand; số xe cá nhân gửi thêm chỉ tác động bãi đỗ.
- **Chọn nguồn lớn nhất không đồng nghĩa điều chuyển tối ưu toàn mạng.** Quy tắc chọn donor/Hub thay thế dựa chủ yếu vào số lượng khả dụng lớn nhất, không tối ưu khoảng cách, thời gian di chuyển, chi phí, vùng phục vụ hay công bằng giữa Hub.
- Recommendation về trụ sạc chưa chạy bộ phân bổ lịch đầy đủ của SUB-04. Nó chỉ là điều hướng Operator tới màn lập lịch để kiểm tra và xác nhận theo dữ liệu mới.
- Tham số demo được giới hạn validation 0–500 (và các range tương ứng); snapshot thiếu dữ liệu, Hub không hợp lệ hoặc data trụ stale sẽ bị chặn thay vì đưa kết quả nhìn có vẻ chính xác.

Khi bảo vệ SUB-06, cách diễn đạt chặt chẽ là: **“Đây là công cụ phân tích kịch bản theo giả định do Operator nhập, dùng snapshot và rule minh bạch để lượng hóa thiếu hụt/cảnh báo, rồi đưa ra hành động sơ bộ nếu snapshot có đủ tài nguyên. Nó hỗ trợ quyết định, không thay Operator ra quyết định và không phải AI dự báo.”**

## 16. Câu hỏi phản biện thường gặp

### Bài trình bày mở đầu khoảng 40 giây

> Smart E-Mobility Hub hiện là một modular monolith viết bằng Python và Streamlit, phục vụ hai vai trò Student và Operator. Sáu SUB chia trách nhiệm nghiệp vụ nhưng gọi service trực tiếp trong cùng ứng dụng. Luồng vận hành dùng SQLite transaction để giữ trạng thái nhất quán; What-if chỉ đọc snapshot và lưu kết quả ở sandbox. GBFS/OCPI được chuẩn hóa thành telemetry, nhưng nguồn nước ngoài có thể được gán vào Hub demo nên không được xem là vị trí thật. Bản hiện tại tập trung chứng minh luồng nghiệp vụ và xử lý ngoại lệ; chưa phải hệ thống production, chưa điều khiển thiết bị thật và chưa có số liệu để cam kết tải lớn.

### “Đây có phải microservices không?”

Không. Đây là modular monolith: một ứng dụng Streamlit/Python, các SUB gọi service của nhau trực tiếp và cùng truy cập state vận hành. Ranh giới module giúp phân trách nhiệm; chưa có process, API hay database độc lập cho từng SUB. Tách service chỉ hợp lý khi có nhu cầu triển khai/mở rộng/ownership độc lập và hợp đồng giao tiếp được xác định.

### “Tại sao dùng SQLite và JSON thay vì PostgreSQL với schema chuẩn hóa?”

MVP cần lưu bền vững và dùng transaction nhưng muốn giữ nguyên các service dictionary-based sẵn có. SQLite không cần server ngoài và phù hợp demo một máy. Payload JSON giảm chi phí chuyển đổi ban đầu, nhưng đổi lại khó truy vấn/index theo thuộc tính, ràng buộc dữ liệu ít hơn và migration schema khó kiểm soát hơn. Nếu vận hành nhiều instance hoặc cần truy vấn quan hệ/tải ghi lớn, cần chuyển sang database server và schema/migration rõ ràng; đổi database đơn thuần chưa đủ, còn phải xử lý connection, locking và tác vụ nền.

### “Hai người bấm cùng lúc có đặt/điều chuyển trùng không?”

Các service ghi dùng transaction `BEGIN IMMEDIATE`, kiểm tra lại state trong transaction và dùng khóa trong tiến trình. Một số thao tác quan trọng còn có idempotency key hoặc logic retry để gửi lại không tạo bản ghi thứ hai. Đây là bảo vệ trong phạm vi thiết kế hiện tại, không phải lời hứa có thể chịu mọi tải; cần test tải, timeout/retry và triển khai nhiều process trước khi công bố mức đồng thời cụ thể.

### “`@atomic` có đảm bảo mọi thao tác qua nhiều SUB đều nguyên tử không?”

Chỉ khi chúng cùng tham gia transaction của operational store trong cùng thread. Lời gọi lồng nhau trên store đó dùng transaction ngoài cùng. Không có transaction xuyên giữa operational DB, sandbox DB, CSV và API bên ngoài. Các thao tác CSV/network vì vậy cần thiết kế retry/đối soát riêng, không thể dựa vào rollback SQLite.

### “Tại sao proposal và confirm là hai nút?”

Proposal giúp Operator xem trước lựa chọn mà chưa giữ trụ/công suất. Giữa lúc xem và lúc xác nhận, yêu cầu, trụ hoặc công suất có thể đổi; vì vậy service xác nhận phải validate lại. Tách hai bước giảm nguy cơ UI hiển thị một đề xuất cũ nhưng hệ thống vẫn coi đó là tài nguyên đã cấp.

### “Sensor API thất bại thì ứng dụng làm gì?”

Hiển thị kết quả/lỗi theo nguồn; không biến lỗi thành dữ liệu rỗng hợp lệ. Snapshot cũ được giữ khi request lỗi, còn feed rỗng chỉ được xử lý như rỗng khi provider thực sự trả dữ liệu hợp lệ. Các booking và tài nguyên nội bộ vẫn dựa trên state nghiệp vụ; observation thiếu pin/công suất không tự trở thành tài nguyên đủ điều kiện.

### “Ứng dụng có biết có bao nhiêu người ở Hub hoặc điều khiển xe thật không?”

Không. Số xe/trụ/ô là số tài nguyên hoặc proxy trong dữ liệu demo. Mở/đóng khóa, pin khi trả xe và một số sự kiện sensor được giả lập. Đếm người cần nguồn occupancy phù hợp; điều khiển phần cứng cần adapter, xác thực thiết bị, giao thức ACK và kiểm thử an toàn riêng.

### “What-if có thể tự điều chuyển xe hoặc đổi lịch không?”

Không. Nó đọc snapshot, tạo metrics/khuyến nghị và lưu kết quả sandbox. Operator phải chủ động mở luồng vận hành, kiểm tra điều kiện hiện tại và xác nhận thao tác riêng. Cách này ngăn dự báo tự động làm thay đổi tài nguyên đang phục vụ người dùng.

### “SUB-06 có dùng AI hoặc machine learning không?”

Không. Năm scenario là các hàm Python xác định; metric tính bằng số đếm, phần trăm, `ceil` và ngưỡng cố định. Khuyến nghị là các nhánh rule tra nguồn lực trong snapshot. Chưa có dữ liệu huấn luyện, mô hình xác suất, đánh giá sai số hay confidence score.

### “Tại sao gọi là mô phỏng theo khung giờ nếu thời gian không đổi kết quả?”

Hiện giờ bắt đầu/kết thúc được validate ở UI và lưu vào kết quả làm nhãn phạm vi báo cáo. Chúng chưa được truyền vào công thức tính tài nguyên theo time slot. Đây là giới hạn hiện tại; để mô phỏng thật theo thời gian cần mô hình lịch trụ, overlap, công suất và thời lượng từng phiên rồi thêm test cho biên thời gian.

### “Khuyến nghị điều chuyển có đảm bảo lệnh sẽ chạy được không?”

Không đảm bảo tuyệt đối. SUB-06 kiểm tra sơ bộ số xe, reservation và ô trống trên snapshot; sau khi chuyển trang, SUB-05 kiểm tra lại các điều kiện vận hành trước khi tạo lệnh và Operator phải xác nhận. Snapshot có thể cũ và heuristic không tối ưu khoảng cách/ETA.

### “Vì sao không có đề xuất dù metric báo thiếu xe?”

Issue chỉ nói kịch bản thiếu xe. Để đưa ra hành động, engine còn phải tìm một Hub nguồn có đủ xe sau khi trừ xe đã giữ cho reservation và buffer, Hub đó phải hợp lệ, đồng thời Hub đích phải có đủ ô nhận. Nếu không thỏa, nó trả danh sách recommendation rỗng và nêu lý do không khả thi thay vì đề xuất chuyển một phần không giải quyết được thiếu hụt.

### “Con số 25% và 20% có mâu thuẫn không?”

Không. 20% là ngưỡng xe tối thiểu để được tính vào nguồn xe khả dụng/điều chuyển; dưới 25% là ngưỡng cảnh báo pin thấp để đề xuất ưu tiên sạc. Khoảng 20–24% có thể vẫn là xe vận hành được nhưng đồng thời được xếp vào nhóm pin thấp trong What-if.

### “Có thể cam kết 5.000 người dùng đồng thời không?”

Chưa. Repository không có kết quả load test để chứng minh ngưỡng đó. SQLite cho phép nhiều reader nhưng chỉ một writer tại một thời điểm trên mỗi database; Streamlit và worker hiện tại cũng chạy trong tiến trình. Cần xác định workload, chạy benchmark/load test, quan sát độ trễ/lock/CPU/IO rồi mới đưa ra giới hạn hoặc kiến trúc mở rộng.

### “Bảo mật đã đủ production chưa?”

Chưa. Có hash mật khẩu và file secrets bị loại khỏi Git, nhưng tài khoản demo, phân quyền, vận hành key, backup, retention, bảo vệ dữ liệu cá nhân và cấu hình triển khai chưa tạo thành một giải pháp IAM/production hoàn chỉnh. Không dùng credential demo hoặc secrets hiện tại cho khách hàng thật.

### Cách trả lời khi chưa chắc

Không suy diễn. Trả lời theo cấu trúc: **(1) hành vi đang có, (2) nơi trong code/test chứng minh, (3) giới hạn còn lại**. Ví dụ: “Hiện app dùng SQLite `WAL` và serialize thao tác ghi; đây không phải bằng chứng tải 5.000 concurrent, nên nhóm chưa cam kết mức đó và cần load test.” Câu trả lời giới hạn đúng thường vững hơn việc hứa một khả năng chưa được đo.

## 17. Bố cục repository

```text
app.py                    Điểm vào ứng dụng Streamlit
shared/                   Xác thực, hằng số, state và SQLite adapter
modules/sub01..sub06/     UI và service của sáu phân hệ
modules/sensors/          Adapter GBFS/OCPI, thu thập và đồng bộ telemetry
data/                     CSV tham khảo; SQLite/CSV runtime không đưa vào Git
tests/                    Kiểm thử tích hợp, regression và UI
docs/                     Hướng dẫn demo và tài liệu kỹ thuật
.streamlit/               Cấu hình Streamlit và mẫu secrets
```

Các hướng dẫn thực hành cho người dùng được tập trung ở [`README.md`](../README.md); tài liệu này tập trung giải thích cấu trúc, luồng dữ liệu, công nghệ và giới hạn của hệ thống.
