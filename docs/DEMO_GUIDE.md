# Smart E-Mobility Hub · Hiểu hệ thống và tập demo

## Sản phẩm giải quyết việc gì?

Một sinh viên có thể mượn xe của Hub để đi từ trạm này đến trạm khác, hoặc đem xe riêng đến Hub để đỗ và xin sạc. Operator nhìn cùng dữ liệu để biết xe đang chạy, còn bao nhiêu ô, trụ nào được phân bổ và Hub nào cần thêm xe. Một lượt trả xe pin thấp nối được cả hai màn hình trong một câu chuyện ngắn.

| Nghiệp vụ | Tài nguyên chính | Cách nhận diện trên hai màn |
|---|---|---|
| Dùng xe của Hub | Xe, ô trả, phiên đi | Phiếu giữ xe, mã xe `EV-…`, mã chuyến `TRP-…` |
| Đem xe riêng đến đỗ và sạc | Ô đỗ theo ngày và ca, trụ sạc theo giờ | Biển số, phiếu đỗ `PRSV-…`, yêu cầu `CHRQ-…`, lịch `CS-…` |

**Private EV Student** trong phiên bản này là cách sinh viên sử dụng dịch vụ với xe của mình. Đăng nhập `student` rồi chọn **Đỗ & Sạc**. Xe riêng không tạo chuyến mượn xe dùng chung. Người dùng nhập biển số khi tạo phiếu mới. Có phiếu phù hợp thì màn gửi yêu cầu dùng biển số trên phiếu đó.

## Từ nút bấm đến bản ghi

```mermaid
flowchart LR
    A[Tab Student] --> B[Streamlit · Python trên máy chủ]
    C[Tab Operator] --> B
    B --> D[Service SUB-01 đến SUB-05]
    D --> E[(SQLite vận hành)]
    E -->|Đọc dữ liệu mới| B
    E -->|Chụp bản sao| F[SUB-06 What-if]
    F --> G[(SQLite mô phỏng)]
    H[GBFS / Plug Charging hoặc cảm biến mô phỏng] --> I[Adapter telemetry]
    I --> J[Kho bản tin quan sát và CSV]
    J -->|Vùng Dữ liệu sensor| B
    I -->|Khi bật API, tạo tồn kho Hub mô phỏng từ feed| E
```

- **Frontend (FE)** là màn Streamlit trên trình duyệt. Phiên của mỗi tab nhớ tài khoản, màn đang mở và giá trị đang nhập. Trình duyệt gửi sự kiện nút bấm qua kết nối của Streamlit.
- **Backend** là mã Python chạy trên server. `app.py` điều hướng theo vai trò. `modules/subXX/ui.py` thu thập dữ liệu từ widget và hiển thị. `modules/subXX/service.py` quyết định nghiệp vụ, như xác nhận có đúng mã nhận xe, có ô trống và có đủ công suất.
- **Modular monolith** là một ứng dụng chạy chung với sáu mô-đun nghiệp vụ. Khi SUB-02 trả xe pin thấp, mã gọi trực tiếp service của SUB-04 trong cùng ứng dụng. Các SUB có trách nhiệm riêng về dữ liệu.
- **Rerun và fragment** là cách Streamlit vẽ lại giao diện từ dữ liệu mới. Giao diện không tự làm mới theo timer để tránh nhấp nháy; thao tác trong trang sẽ chạy lại phần cần thiết. Nếu một phiên Student/Operator khác vừa đổi dữ liệu, hãy tải lại trang để xem trạng thái mới. [Tài liệu Streamlit](https://docs.streamlit.io/develop/concepts/architecture/fragments)
- **Phiên xác thực** ghi ai đang đăng nhập trong `st.session_state` của tab. Tài khoản đăng ký được lưu trong SQLite vận hành, với mật khẩu băm PBKDF2-SHA256 và salt riêng. Hai tab cùng server thấy cùng kho nghiệp vụ. Hai máy tự mở hai server với hai thư mục dữ liệu riêng có hai bộ tài khoản và trạng thái riêng.

Ví dụ bấm **Xác nhận trả xe** ở Student. SUB-02 kiểm tra chuyến còn mở, Hub có ô trả và kết quả đóng khóa giả lập. Service giữ đúng ô, ghi 12% và gọi SUB-04 tạo nhu cầu sạc. SQLite ghi giao dịch. Lượt đọc tiếp theo của Operator hiển thị cùng mã xe trong hàng ưu tiên. Nếu app đã ghi nhận khóa nhưng bước bàn giao gặp lỗi, luồng đối soát phục hồi theo giao dịch đó.

| Mô-đun | Người thao tác | Khi nào dữ liệu đổi |
|---|---|---|
| SUB-01 · Khám phá và đặt xe | Student | Đặt thành công tạo phiếu giữ có mã và hạn nhận. |
| SUB-02 · Nhận, đi và trả xe | Student | Mã hợp lệ mở chuyến. Trả thành công kết thúc chuyến và cập nhật xe, pin, ô đỗ. |
| SUB-03 · Đỗ và đăng ký sạc xe cá nhân | Student | Phiếu gắn với biển số, Hub, ngày và ca. Gửi yêu cầu sạc đưa phiếu vào hàng xử lý liên quan. |
| SUB-04 · Quản lý sạc | Operator | Xác nhận đề xuất ghi lịch và giữ tài nguyên. Tiến độ sạc cập nhật khi đủ điều kiện. |
| SUB-05 · Theo dõi, sự cố và điều chuyển | Operator | Cảnh báo được tính từ tài nguyên và các lệnh đang thực hiện. Tạo lệnh giữ xe và ô đích. Xác nhận đến cập nhật tồn kho. |
| SUB-06 · What-if | Operator | Ghi lần mô phỏng riêng. Đề xuất dùng bản chụp của mạng lưới lúc chạy. |

## Trạng thái lưu ở đâu? Vì sao hai database?

| File | Ai dùng | Ví dụ |
|---|---|---|
| `operational_emobility.sqlite` | Student và Operator dùng chung | Tài khoản, xe, ô, phiếu đỗ, chuyến, yêu cầu và lịch sạc, lệnh điều chuyển. Bản tin sensor lưu trong nhóm dữ liệu quan sát riêng. |
| `simulation_sandbox.sqlite` | SUB-06 What-if | Phiên mô phỏng và kết quả dự báo |

- **SQLite** là cơ sở dữ liệu nhúng trong Python và lưu trên đĩa máy chạy app. Lần đầu seed tạo tài nguyên mẫu. Tắt và mở lại app với cùng thư mục dữ liệu thì phiếu, chuyến và lịch vẫn còn.
- Hệ thống lưu mỗi nhóm bản ghi nghiệp vụ thành **JSON** trong một hàng SQLite. JSON biểu diễn được danh sách và trường dữ liệu của các SUB. Cách này giúp tái sử dụng các service Python hiện có.
- **Transaction** là một lần làm việc với trạng thái có ranh giới rõ. Với hai lượt đặt cạnh tranh, lần viết sau phải đọc số chỗ đã cập nhật rồi mới quyết định. `BEGIN IMMEDIATE` lấy quyền ghi, `busy_timeout` chờ khóa trong giới hạn cấu hình. **WAL** cho phép giao dịch đọc tiếp tục khi một giao dịch khác đang ghi. Mỗi file có một giao dịch ghi tại một thời điểm. [Tài liệu SQLite WAL](https://www.sqlite.org/wal.html)
- Một file cũng có thể chứa bảng vận hành và bảng mô phỏng riêng. Bản này có hai file để SUB-06 ghi kết quả và quản lý phiên riêng. Nó chỉ đọc ảnh chụp của kho vận hành. Trong demo, đổi số lượng giả định trong What-if chỉ làm đổi báo cáo và khuyến nghị. Tạo lệnh thật vẫn là một thao tác riêng ở màn **Điều chuyển xe**.
- **Mã chống lặp** giúp một ý định gửi lại có thể nhận đúng bản ghi đã tạo. Ví dụ SQLite đã lưu lệnh điều chuyển trước khi UI nhận phản hồi. Gửi lại cùng mã, Hub và số lượng trả về lệnh cũ. Dùng lại mã cho thông tin khác bị từ chối.
- **Seed** là dữ liệu ban đầu. **Snapshot** là ảnh chụp tại một thời điểm. Hai khái niệm này chỉ nguồn khác nhau. Seed tạo xe và ô cho lần chạy mới. Snapshot What-if sao chép các bản ghi hiện có để mô phỏng.

## Sensor, API và các thuật ngữ dễ nhầm

| Thuật ngữ | Vai trò trong bài |
|---|---|
| Telemetry | Bản tin quan sát gồm đối tượng, chỉ số, giá trị, nguồn và thời điểm đo hoặc nhận. |
| HTTPS, GBFS, OCPI | Backend gọi nguồn đọc qua HTTPS. GBFS mô tả xe/trạm chia sẻ. Plug Charging công bố trụ, đầu kết nối và trạng thái qua OCPI. Khi chưa có feed Việt Nam, nguồn nước ngoài được gán ổn định vào Hub mô phỏng theo tỷ trọng cố định 32:25:20:14:9 rồi lấy mẫu khoảng 5% thực thể; tỷ trọng này là chính sách demo, không lấy từ API hay thể hiện vị trí Việt Nam thật. |
| Adapter | Mã chuyển định dạng của từng nguồn về cùng dạng bản tin để Operator đọc và tải CSV. |
| CSV | Tệp hàng cột để đọc hoặc dùng làm minh chứng. CSV runtime được tách khỏi các file SQLite. Tệp CSV lịch sử trong repo chỉ là dữ liệu tham khảo. |
| BMS, EVSE | BMS quản lý và đo pin trên xe. EVSE là thiết bị cấp điện cho xe. Bản demo có thể ghi snapshot mô phỏng từ trạng thái hiện tại. |
| REST | Hướng phát triển API nghiệp vụ qua HTTP. Ví dụ giao diện gọi endpoint trả xe, backend vẫn dùng quy tắc SUB-02 hiện có. |
| SSE, WSS | SSE gửi sự kiện một chiều từ server đến Operator. WSS là WebSocket có TLS và hữu ích nếu cần kênh hai chiều riêng cho chuyến. Bản hiện tại cập nhật màn bằng cơ chế của Streamlit và đọc lại dữ liệu định kỳ. |
| MQTT, broker | Hướng phát triển kênh bản tin cho thiết bị. Backend gửi lệnh khóa, thiết bị gửi phản hồi qua broker. Trong bản hiện tại, xác nhận khóa và mức pin trả xe được giả lập để kiểm tra quy trình. |

Khi bật API, nguồn nước ngoài được dùng làm dữ liệu mô phỏng thay cho feed Việt Nam chưa có. Entity chưa crosswalk được gán ổn định theo tỷ trọng demo cố định HUB-01…HUB-05 là 32:25:20:14:9; sau đó hệ thống lấy mẫu ổn định khoảng 5% entity API và không giới hạn tổng số theo kho Hub nội bộ. Dữ liệu entity đến từ API, nhưng phân bổ Hub mô phỏng không đại diện vị trí thật tại Việt Nam. Bản tin thiếu phép đo vẫn hiển thị ở khu vực sensor. Nếu nguồn mất xe, hệ thống giữ phiếu cũ nhất trong số lượng có thể đáp ứng và thông báo hủy các phiếu còn lại cho Student. Trụ đã có lịch và báo không khả dụng sẽ hiện cảnh báo để Operator đổi trụ hoặc ngắt phiên an toàn. [GBFS](https://gbfs.org/documentation/reference/) · [PLUG Charging Open Data](https://plugcharging.co.uk/open-data)

Khi mở rộng, REST tiếp nhận thao tác như đặt và trả xe rồi gọi các service hiện có. SSE có thể thông báo cho Operator sau khi giao dịch đã ghi thành công. WSS có thể truyền cập nhật hai chiều của chuyến khi cần kênh riêng. Với MQTT, thiết bị thật cần có định danh khớp tài nguyên nội bộ. Backend đối chiếu loại, thời điểm và nguồn bản tin trước khi dùng làm căn cứ thay đổi trạng thái.

## Chạy trên máy đang dùng

Mở PowerShell và chạy một lần:

```powershell
Set-Location 'C:\BachKhoa\Study\CNPM\smart-hub'
$env:EMOBILITY_DATA_DIR = Join-Path (Get-Location).Path 'data\demo-mvp-final'
$env:EMOBILITY_SENSOR_OFFLINE = '1'
& '..\smart-e-mobility-hub-git\.venv\Scripts\python.exe' -m streamlit run app.py --server.address 127.0.0.1 --server.port 8505
```

Nếu chưa có môi trường Python ở đường dẫn đó, xem [README](../README.md) để cài trong repo. Mở [cổng 8505](http://127.0.0.1:8505) trên **hai tab**. Đăng nhập `student` ở một tab và `operator` ở tab còn lại, mật khẩu `123`. Dùng cùng địa chỉ để cả hai thấy chung dữ liệu.

Thư mục `data\demo-mvp-final` cho phép tập riêng với dữ liệu mới. Biến ngoại tuyến vô hiệu hóa nguồn API của tiến trình, kể cả khi máy có cấu hình từ lượt trước. Muốn giữ lượt tập thì dùng lại thư mục đó. Muốn bắt đầu lượt sạch, dừng app bằng **Ctrl+C** rồi chạy CLI trong PowerShell từ thư mục repo:

```powershell
.\.venv\Scripts\python.exe .\reset_demo.py
```

CLI yêu cầu nhập `RESET` để xác nhận. Lệnh đặt lại dữ liệu vận hành về seed ban đầu, xóa lịch sử What-if và CSV telemetry runtime; tài khoản đăng ký trong lúc demo cũng trở về tài khoản seed. Sau đó khởi động lại app. Hãy chạy lệnh với cùng `EMOBILITY_DATA_DIR` đã dùng để mở app. Có thể bỏ qua xác nhận bằng `--yes` khi chủ động chạy tự động.

## Tập lượt xe của Hub

1. **Student:** Mở **Khám phá → Còn xe → Trạm Ga Metro ĐHQG**, chọn xe đạp điện và **Xác nhận đặt giữ xe ngay**. Ghi mã sáu số từ phiếu. **Operator:** Trên **Tổng quan mạng lưới**, nhìn thẻ **Đã đặt** tăng. Xe chưa chuyển sang đang dùng.
2. **Student:** Bấm **Đến nhận xe**, chọn xe tại bãi, nhập mã trên phiếu và xác nhận mở khóa. **Operator:** Chuyến bắt đầu, **Đang dùng** tăng, lượt giữ được tiêu thụ. Theo dõi cùng mã xe ở chi tiết Hub.
3. **Student:** Trong **Của tôi**, mở trả xe, chọn lại Metro và chỉnh **Mức pin giả lập khi trả** xuống **12%**. Bấm xác nhận. **Operator:** Xe thôi tính là đang dùng. Một ô đỗ được sử dụng và hàng **Ưu tiên yêu cầu sạc** xuất hiện yêu cầu của đúng xe đó. Pin dưới **20%** tạo nhu cầu sạc khi trả. Dòng mới có thể ở **Chờ xác minh** cho tới khi bổ sung giờ cần xe. Pin dưới **30%** được ưu tiên cao khi yêu cầu đủ thông tin.
4. **Operator:** Chọn Metro, tìm đúng dòng, **Lưu giờ cần xe** với giờ tương lai rồi **Tạo đề xuất → Xác nhận**. Mở **Lịch hẹn đã xác nhận** để chỉ mã lịch và trụ. Khi chỉ có đề xuất, chưa giữ trụ. Khi xác nhận, lịch mới chiếm trụ theo khung giờ.

Thử ngoại lệ nếu có thời gian. Mã nhận sai giữ phiếu và chuyến chưa mở. Hub hết ô thì lượt đi còn mở để chọn điểm trả khác.

## Tập lượt xe cá nhân

1. **Student:** Vào **Đỗ & Sạc → ĐH Bách Khoa (CS2) → Đặt chỗ đỗ xe**. Chọn ngày mai, ca **Cả ngày** và ô có nhãn **Có sạc**, ví dụ **P-201** nếu còn. Nhập `59A-12345` rồi xác nhận. **Operator:** Khả dụng bãi đỗ giảm khi ô được giữ. Chưa xuất hiện yêu cầu sạc vì mới đặt đỗ.
2. **Student:** Mở **Đăng ký lịch sạc**, chọn đúng Hub và ngày đã đặt, rồi chọn một khung trong ca. Màn sẽ hiển thị **Dùng phiếu đỗ** và biển số. Gửi yêu cầu. Nếu đi thẳng vào sạc khi chưa có phiếu thích hợp, nhập biển số ở màn sạc để hệ thống giữ kèm một ô có sạc.
3. **Operator:** Vào **Lập lịch sạc**, chọn Bách Khoa CS2, tìm dòng theo **biển số**, tạo đề xuất và xác nhận. **Student:** Mở **Đỗ & Sạc → Phiếu đỗ & Lịch sạc của tôi** rồi tải lại trang để thấy trụ được phân bổ.
4. **Tập thêm:** Dùng ca đang diễn ra nếu muốn bấm **Check-in**. Chờ đúng khung giờ và đã check-in thì Operator có thể cập nhật tiến độ sạc. Dùng **Check-out rời bãi** để hoàn tất việc đỗ khi đã đáp ứng điều kiện của phiên sạc.

Thử ngoại lệ dành cho phản biện. Để trống biển số khi vào sạc trực tiếp phải báo lỗi và giữ số ô nguyên. Với trụ mất khả dụng sau xác nhận, Operator tìm trụ thay thế. Student thấy cảnh báo rồi thấy trụ mới sau khi xác nhận.

## Demo 1–2 phút

| Thời gian | Thao tác | Câu nói |
|---|---|---|
| Trước giờ | Chuẩn bị một chuyến xe đang chạy ở Metro. Mở Operator ở hàng ưu tiên Metro. Đặt sẵn phiếu xe cá nhân cho Bách Khoa nếu cần chỉ cả hai luồng. | Giữ đúng mã xe để đối chiếu. |
| 0–45 giây | Student trả xe ở 12%. Chuyển sang Operator và chỉ cùng mã xe đã vào hàng sạc. | “Lượt trả đóng chuyến, ghi ô và sinh nhu cầu sạc trong cùng luồng nghiệp vụ.” |
| 45–85 giây | Bổ sung giờ cần xe, tạo đề xuất và xác nhận. | “Operator đã cấp một trụ theo khung giờ và công suất.” |
| 85–115 giây | Chỉ phiếu xe cá nhân, biển số và trụ đã được phân bổ. Nếu hội đồng hỏi API, mở **Dữ liệu sensor** và ghi snapshot mô phỏng. | “Biển số nối phiếu đỗ với yêu cầu sạc. Dữ liệu mẫu trên bảng sensor phục vụ quan sát.” |

**Giới hạn cần nói rõ.** Demo dùng khóa và số đo giả lập. Kết nối nguồn API trực tiếp và điều khiển thiết bị thật qua broker cần kiểm thử riêng. Dữ liệu seed có tám trụ đang bận và chưa có phiên tương ứng. Khi diễn tập bắt đầu, kết thúc hoặc ngắt sạc, hãy tạo một lịch mới và chọn khung giờ phù hợp với giờ máy chủ. SQLite và các thử nghiệm ở đây phục vụ một máy chạy ứng dụng. Để chạy lại bộ kiểm thử, xem [TEST_PLAN](../TEST_PLAN.md).
