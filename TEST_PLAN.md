# Kịch bản kiểm thử bản tích hợp 6 SUB

Phạm vi là bản Streamlit tích hợp trên nhánh `fix/mvp-demo-backend`. Các ca tự động dùng SQLite tạm cho từng test. Kịch bản thủ công dùng hai tab trên cùng một tiến trình. Mã và số lượng có thể khác nếu giữ lại dữ liệu của lượt tập trước.

## Chuẩn bị

Mở PowerShell tại thư mục chứa `app.py`. Tạo môi trường nếu máy chưa có `.venv`.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Chạy ứng dụng bằng lệnh sau. Mở [ứng dụng cục bộ](http://127.0.0.1:8505).

```powershell
$env:EMOBILITY_DATA_DIR = Join-Path (Get-Location).Path 'data\demo-mvp'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8505
```

- Dùng mật khẩu `123` cho cả `student` và `operator`. Mở mỗi vai trò ở một tab trên cùng URL.
- Chọn một thư mục dữ liệu mới và khởi động Streamlit để có dữ liệu mẫu sạch. Dùng lại thư mục cũ sẽ giữ giao dịch trong SQLite.
- Ghi các mã phiếu, xe, yêu cầu, lịch sạc, trụ và lệnh theo giá trị thực tế. Chọn **Trạm Ga Metro ĐHQG (HUB-01)** cho xe dùng chung và đổi trụ. Chọn **Trạm ĐH Bách Khoa (CS2)** (`HUB-03`) cho xe cá nhân. Tên trạm hiển thị giống nhau trên Student và Operator.
- Check-in và bắt đầu sạc dựa trên giờ máy chạy server. Chọn ca bao gồm giờ hiện tại nếu cần kiểm tra check-in. Các ca đến mốc hết hạn hoặc đang sạc có kiểm thử tự động với đồng hồ cố định.

## Kiểm thử tự động

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest modules.sub04.test_service -v
```

Bộ AppTest đi qua đăng nhập, điều hướng, nhận và trả xe, đỗ và sạc cá nhân, xác nhận và đổi trụ, tạm ẩn và hiện lại yêu cầu, mở lịch hẹn, ngắt phiên sạc và What-if. Bộ service kiểm tra các trường hợp phân bổ đồng thời, thiếu dữ liệu, phiếu hết hạn, lỗi tài nguyên và cô lập sandbox.

## Kiểm thử thủ công

Chạy theo thứ tự dưới đây hoặc dùng lượt dữ liệu mới cho từng cụm ca.

| Mã | Người dùng và thao tác | Kết quả mong đợi |
|---|---|---|
| UI-01 | Student đăng nhập, cuộn **Khám phá**, chuyển qua **Của tôi**, **Đỗ & Sạc** và **Hồ sơ**. | Thanh 4 tab vẫn nằm trong vùng nhìn thấy khi cuộn. Trang tương ứng tải được. |
| UI-02 | Operator đăng nhập rồi mở lần lượt 7 mục sidebar. Từ **Tổng quan mạng lưới**, mở một Hub, quay lại và bấm **Chạy What-if →**. | Sidebar chọn đúng mục. Tiêu đề, bộ chọn Hub, thẻ chỉ số và bảng hiển thị đọc được. Nút tắt chuyển đúng màn. |
| E2E-01 · SUB-01 | Student lọc Hub còn xe, mở Metro và đặt xe. Đọc mã lấy xe. Nếu kiểm tra hủy phiếu, hủy rồi đặt lại để tiếp tục. | Phiếu `PENDING`, có mã lấy xe. Hủy giải phóng lượt đặt. |
| E2E-02 · SUB-02 | Ở Metro, nhập mã sai thử một lần. Báo lỗi chiếc xe đang chọn, chọn xe khác, nhập mã đúng và xác nhận. Trả xe về Metro với pin **12%**. | Mã sai giữ phiếu. Xe lỗi bị cô lập mà phiếu vẫn dùng được. Nhận xe đóng phiếu đặt. Trả xe đóng chuyến, ghi ô trả và sinh yêu cầu sạc xe dùng chung. |
| E2E-03 · SUB-03 | `student` đặt ô có sạc tại Trạm ĐH Bách Khoa (CS2), ví dụ **P-201** nếu còn trống. Chọn ngày, ca và nhập biển số. Gửi yêu cầu sạc cùng ngày trong ca đỗ rồi mở **Phiếu đỗ & Lịch sạc của tôi**. Check-in khi đang trong ca. | Có phiếu và yêu cầu `PENDING` liên kết cùng Hub, ô và biển số. Check-in hợp lệ chuyển phiếu sang `IN_USE`. Check-in ngoài ca bị từ chối. |
| E2E-04 · SUB-04 | Operator mở **Ưu tiên yêu cầu sạc** tại Metro. Nếu có yêu cầu được liệt kê ở mục thiếu dữ liệu, thử **Tạm ẩn** và **Hiện lại**. Trên dòng xe vừa trả ở 12%, chọn giờ tương lai và bấm **Lưu giờ cần xe**. | Tạm ẩn và hiện lại chỉ đổi cách hiển thị trong phiên. Xe 12% thuộc nhóm dưới 30%. Giờ mới được dùng khi tạo đề xuất. |
| E2E-05 · SUB-04 | Mở **Lập lịch sạc** → **Lập phương án theo thứ tự ưu tiên** → **Lập tất cả đề xuất** → **Xác nhận phần khả thi**. Mở **Giám sát tài nguyên sạc**, chọn khoảng giờ giao với lịch, sau đó **Xem lịch hẹn**. | Phương án giữ chỗ sau xác nhận. Trụ và đỉnh công suất xuất hiện trong khung giờ. **Xem lịch hẹn** đưa đến danh sách lịch đã xác nhận tại cùng Hub. |
| E2E-06 · SUB-04/05 | Trước khi phiên bắt đầu, Operator báo sự cố cho đúng trụ đã được phân bổ ở Metro. Từ hồ sơ sự cố mở **Lập lịch sạc**, bấm **Tìm trụ thay thế** rồi xác nhận. | Trụ cũ bị cô lập. Lịch giữ mã đến khi xác nhận phương án. Trụ được đổi nếu còn đáp ứng giờ và công suất. |
| E2E-07 · SUB-04 | Trên ca riêng, chờ đến giờ bắt đầu của một lịch xe dùng chung. Cập nhật tiến độ lên **40%**. Ở màn **Giám sát tài nguyên sạc**, mở **Ngắt an toàn** rồi **Xác nhận ngắt**. | Phiên đi vào lịch sử ở trạng thái **Đã ngắt**, vẫn ghi tiến độ 40%. Xe pin thấp vẫn chờ sạc và có yêu cầu tiếp theo. |
| E2E-08 · SUB-05 | Ở **Điều chuyển xe**, chọn **Trạm KTX Khu A → Trạm ĐH Bách Khoa (CS2)**, nhập 1 xe khả dụng và xác nhận. Kiểm tra chỗ đích giữ trước, bấm **Xuất xe**, rồi bấm **Hoàn tất** khi xác nhận xe đã đến. Ở **Sự cố**, thử bật tắt **Hiện cả sự cố đã giải quyết** sau khi giải quyết một mục. | Lệnh chuyển từ đang điều chuyển sang hoàn tất. Chỗ đích đã giữ được phản ánh trong số có thể tiếp nhận. Bộ lọc sự cố hiện đúng danh sách. |
| E2E-08A · SUB-05 | Với Hub có 2/10 xe khả dụng, tạo lệnh để bổ sung 1 xe. Xem cảnh báo khi lệnh chờ xuất, sau khi xuất và sau khi xác nhận đã đến. Thử hủy trước khi xuất. | Khi đã có lệnh hợp lệ, Dashboard chuyển sang **Theo dõi xe đến** và số xe khả dụng vẫn là 2. Sau bàn giao, số tăng thành 3/11 và hết cảnh báo thiếu xe. Hủy trước khi xuất làm xuất hiện lại việc cần bổ sung. Hồ sơ xe hỏng vẫn mở đến khi được xử lý. |
| E2E-09 · SUB-06 | Bấm **Chụp snapshot toàn mạng lưới**. Chạy **Peak student arrivals** ở Metro với nền 6 và tăng 100%. Thử **Full parking**, **Charging surge**, **Charging-point failures** và **Vehicle concentration**. Tải CSV, so sánh Dashboard trước và sau. | Hiện đủ chỉ số trước/sau, khuyến nghị có đủ nguồn lực, tải được CSV. Dữ liệu vận hành giữ nguyên. Hủy phiên khi phép tính còn chạy thì kết quả phiên đó không xuất hiện. |

### Các ca biên để nhóm đối chiếu

- **Công suất và tranh chấp.** Hai yêu cầu trùng giờ chỉ được xác nhận khi còn cổng phù hợp và tổng kW trong giới hạn. Nếu một dòng đổi trạng thái sau khi xem phương án, xác nhận lại phải báo lỗi và giữ phần còn lại nguyên vẹn.
- **Thời gian.** Kiểm tra phiếu đỗ hiển thị đúng ngày đã chọn và chạy ca Operator xếp lịch sau giờ bắt đầu mong muốn nhưng vẫn trong khung sạc. Thu hồi lịch đã qua giờ kết thúc mà chưa bắt đầu, xử lý phiếu đỗ chưa check-in và chặn việc hủy phiên đang sạc qua luồng hủy lịch thông thường.
- **Mất kết nối.** Mở cùng lúc hai phiên Operator. Một phiên báo sự cố, phiên kia xem trạng thái tự cập nhật. Với Hub đích mất kết nối, thử tạo hoặc hoàn tất điều chuyển và đọc lý do từ chối.
- **Kích thước màn hình.** Kiểm tra Student ở chiều rộng khoảng 440 px và Operator ở 1440 px. Kiểm tra thêm ở 1024 px nếu nhóm dùng máy chiếu hoặc laptop hẹp.

Ghi mỗi kết quả theo dạng **mã ca · giờ thử · dữ liệu dùng · kết quả thực tế · đạt/chưa đạt · ảnh hoặc bước tái hiện**. Các phép đo đáp ứng cần ghi điều kiện và số phiên đồng thời.

## Hồi quy luồng ngoại lệ sau review

Chạy riêng các ca nghiệp vụ với `python -m unittest discover -s tests -p "test_exception_flows.py" -v`. Các ca giả lập lỗi gọi service dùng dữ liệu khởi tạo mới.

| Phân hệ | Ca lỗi | Kết quả sau lỗi và khi thử lại |
|---|---|---|
| SUB-01 · UC-03 | Cho riêng một trụ mất kết nối. Dùng lại mã yêu cầu đặt xe cho một Hub khác. | Đặt xe dùng chung tại Hub vẫn hợp lệ nếu dịch vụ xe còn hoạt động. Cùng mã và thông tin trả phiếu cũ. Thông tin khác bị từ chối. |
| SUB-02 · UC-05 | Giả lập lỗi nhận nhu cầu sạc sau xác nhận khóa. Trên Student, thử **Thử đối soát lượt trả**. | Có trạng thái chờ đối soát. Thử lại cùng chuyến dùng đúng ô đã ghi và chỉ tạo một yêu cầu sạc. ACK khóa thất bại trước khi ghi nhận thì giữ nguyên lượt đi và ô đỗ. |
| SUB-02/05 · UC-14 A1 | Báo sự cố giữa đường khi đang có chuyến. | Xuất hiện hồ sơ sự cố. Chuyến còn mở và chưa cấp ô đỗ. Xác nhận dừng an toàn được xử lý tại Operator. |
| SUB-03 · UC-07-01 | Mở **Đăng ký lịch sạc** khi chưa có phiếu. Nhập pin hiện tại 95%, mục tiêu 85%. | UI báo lỗi. Số phiếu đỗ, yêu cầu sạc và ô trống không đổi. |
| SUB-04 · UC-10 | Trụ mất kết nối dữ liệu sau khi xác nhận lịch. | Chặn bắt đầu trên trụ mất dữ liệu. Hiện lịch cần đổi. Giữ mã, giờ và phân bổ cũ trong lúc xem đề xuất. Chỉ thay trụ khi xác nhận phương án hợp lệ. |
| SUB-05 · UC-13 | Điều chuyển hai xe, gây lỗi ghi ô cho xe thứ hai. | Hai xe vẫn trong lệnh đang điều chuyển. Ô đích vẫn giữ, không công bố cập nhật nửa lệnh. Hiện **Chờ đối soát**. Thử lại sau khi xử lý lỗi để hoàn tất cả lệnh. ETA cho biết thời gian dự kiến. Operator bấm **Hoàn tất** sau khi xác nhận xe đã đến. |
| SUB-05 · UC-14 | Nâng hồ sơ sự cố Hub từ trung bình lên nghiêm trọng. | Giữ mã sự cố và cập nhật Hub mất kết nối. Đặt xe và điều chuyển liên quan bị chặn đến khi giải quyết. |
| SUB-06 · UC-16 | Chụp snapshot khi có lệnh `PREPARING`. Thử đưa một bản ghi xe sai cấu trúc vào dữ liệu mẫu. | Snapshot đã loại xe và ô đỗ đang giữ khỏi tài nguyên khả dụng. Dữ liệu sai bị từ chối trước khi tạo phiên. |

## Kiểm thử các lần đồng bộ API

Bộ `tests.test_sensor_sync_regressions` dùng feed kiểm soát và hai SQLite tạm. Kiểm tra trả xe sang Hub khác, giảm hoặc hết xe sau khi giữ phiếu, nguồn bị lỗi, thiếu pin hoặc công suất, trụ mất khả dụng trước và trong phiên sạc, và gợi ý What-if khi đổi Hub. Thao tác What-if chỉ ghi đề xuất khi Operator bấm **Lập tất cả đề xuất**.

## Gửi nhánh cho nhóm bằng Git

Tại repo tích hợp, xác nhận đang ở `fix/main-demo-stability`. Sau đó kiểm tra các file đã stage rồi mới commit và push.

```powershell
git branch --show-current
git status --short
git add -- .gitignore app.py README.md TEST_PLAN.md docs/DEMO_GUIDE.md modules shared tests
git diff --cached --check
git diff --cached --stat
git commit -m "Protect demo transactions during live sensor sync"
git push -u origin fix/main-demo-stability
```

Nếu GitHub yêu cầu xác thực lại, dùng `git credential-manager github login --browser --force`, hoàn tất trên trình duyệt rồi chạy lại lệnh push. Sau khi push lên repo đã cấp quyền, mở Pull Request vào nhánh của nhóm. Ghi các ca đã chạy và đính kèm ảnh những màn Operator đã kiểm tra.

Thành viên đã clone cùng repo có thể lấy nhánh bằng `git fetch origin` rồi chạy `git switch --track origin/fix/main-demo-stability` ở lần đầu. Nếu máy đã có nhánh theo dõi, dùng `git switch fix/main-demo-stability` và `git pull --ff-only`.
