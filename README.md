# 🍽️ HỆ THỐNG ĐẶT HÀNG TRỰC TUYẾN VÀ ĐIỀU PHỐI ĐƠN HÀNG ĐA CHI NHÁNH CHO CHUỖI FnB

## 📌 Giới thiệu

**Xây dựng hệ thống đặt hàng trực tuyến và điều phối đơn hàng đa chi nhánh cho chuỗi FnB** là dự án phát triển ứng dụng web nhằm hỗ trợ hoạt động đặt món trực tuyến, quản lý đơn hàng và điều phối đơn hàng giữa các chi nhánh trong cùng một hệ thống.

Hệ thống hướng đến việc tối ưu hóa quy trình tiếp nhận và xử lý đơn hàng, hỗ trợ quản lý hoạt động kinh doanh tại từng chi nhánh, đồng thời mang lại trải nghiệm đặt hàng thuận tiện cho khách hàng.

Dự án được xây dựng bằng Django và triển khai trực tuyến trên Render.

## 🎯 Mục tiêu dự án

- Xây dựng website đặt hàng trực tuyến dành cho khách hàng.
- Quản lý thông tin tài khoản và phân quyền người dùng theo vai trò.
- Hỗ trợ quản lý nhiều chi nhánh trong cùng một hệ thống.
- Hỗ trợ tiếp nhận, quản lý và theo dõi trạng thái đơn hàng.
- Xây dựng giao diện quản trị riêng cho từng nhóm người dùng.
- Hỗ trợ hoạt động quản lý và điều phối đơn hàng trong chuỗi FnB.

## ✨ Chức năng hệ thống

### 1. Khách hàng (Customer)

- Truy cập trang chủ và giao diện đặt hàng trực tuyến.
- Xem thông tin món ăn và lựa chọn sản phẩm.
- Thực hiện các thao tác đặt hàng theo chức năng được triển khai.
- Quản lý tài khoản và thông tin cá nhân theo quyền được cấp.

### 2. Nhân viên chi nhánh (Branch Staff)

- Hỗ trợ xử lý các đơn hàng thuộc chi nhánh được phân công.
- Theo dõi thông tin và trạng thái đơn hàng theo quyền hạn.
- Hỗ trợ quy trình phục vụ và xử lý đơn hàng tại chi nhánh.

### 3. Quản trị viên chi nhánh (Branch Admin)

- Quản lý hoạt động của chi nhánh được phân công.
- Quản lý tài khoản nhân viên thuộc phạm vi chi nhánh.
- Hỗ trợ theo dõi và quản lý đơn hàng của chi nhánh.
- Thực hiện các thao tác quản trị trong phạm vi được cấp quyền.

### 4. Nhân viên giao hàng (Delivery)

- Tự xem và bấm **Nhận đơn** cho các đơn `Sẵn sàng giao` chưa có shipper của chi nhánh mình trong mục **Giao hàng**.
- Theo dõi các đơn đã nhận và xác nhận hoàn tất sau khi giao xong.
- Hệ thống tự ghi nhận thanh toán khi hoàn tất đơn COD.

### 5. Quản trị viên hệ thống (Super Admin)

- Quản lý tổng thể hệ thống.
- Theo dõi hoạt động của các chi nhánh.
- Quản lý dữ liệu và tài khoản theo quyền quản trị hệ thống.
- Hỗ trợ giám sát hoạt động chung của hệ thống.

> **Lưu ý:** Các chức năng thực tế phụ thuộc vào mức độ hoàn thiện của từng module trong mã nguồn.

## 🛠️ Công nghệ sử dụng

| Công nghệ | Vai trò |
|---|---|
| Python | Ngôn ngữ lập trình chính |
| Django | Framework phát triển ứng dụng web |
| HTML5 | Xây dựng cấu trúc giao diện |
| CSS3 | Thiết kế và định dạng giao diện |
| JavaScript | Xử lý tương tác phía trình duyệt |
| SQLite hoặc cơ sở dữ liệu được cấu hình | Lưu trữ dữ liệu ứng dụng |
| Gunicorn | Chạy ứng dụng Django trên môi trường triển khai |
| WhiteNoise | Hỗ trợ phục vụ file tĩnh |
| Git và GitHub | Quản lý mã nguồn và làm việc nhóm |
| Render | Triển khai ứng dụng trực tuyến |

## 🏗️ Cấu trúc dự án

Cấu trúc tổng quan của dự án:

```text
Xay-dung-he-thong-dat-hang-truc-tuyen-va-dieu-phoi-don-hang-da-chi-nhanh-cho-chuoi-FnB/
│
├── requirements.txt
├── prototype.html
│
└── myproject/
    ├── manage.py
    │
    ├── myproject/
    │   ├── settings.py
    │   ├── urls.py
    │   ├── wsgi.py
    │   └── ...
    │
    ├── accounts/
    ├── branches/
    ├── customers/
    ├── dashboard/
    ├── delivery/
    └── orders/
```

**Vai trò của các thành phần chính:**

- `manage.py`: Công cụ thực hiện các lệnh quản lý Django.
- `myproject/settings.py`: Cấu hình ứng dụng, database, static files và các thành phần liên quan.
- `myproject/urls.py`: Khai báo và điều hướng URL cấp dự án.
- `accounts/`: Quản lý tài khoản và các thành phần liên quan đến người dùng.
- `branches/`: Quản lý thông tin chi nhánh.
- `customers/`: Xử lý các chức năng phía khách hàng.
- `dashboard/`: Các thành phần liên quan đến giao diện quản trị.
- `delivery/`: Các thành phần liên quan đến giao hàng.
- `orders/`: Các thành phần liên quan đến đơn hàng.
- `requirements.txt`: Danh sách thư viện Python cần thiết.

*Cấu trúc trên mang tính tổng quan; các file và module cụ thể có thể thay đổi theo phiên bản mã nguồn.*

## ⚙️ Cài đặt và chạy dự án trên máy tính

### 1. Yêu cầu hệ thống

- Python tương thích với phiên bản Django trong `requirements.txt`.
- Git.
- Visual Studio Code hoặc IDE Python tương đương.

### 2. Tải mã nguồn

```bash
git clone https://github.com/nextzenarationgg/Xay-dung-he-thong-dat-hang-truc-tuyen-va-dieu-phoi-don-hang-da-chi-nhanh-cho-chuoi-FnB.git
```

Di chuyển vào thư mục dự án:

```bash
cd Xay-dung-he-thong-dat-hang-truc-tuyen-va-dieu-phoi-don-hang-da-chi-nhanh-cho-chuoi-FnB
```

### 3. Tạo môi trường ảo

```bash
python -m venv .venv
```

Kích hoạt môi trường ảo trên Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Cài đặt thư viện

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 5. Di chuyển vào thư mục Django

```bash
cd myproject
```

### 6. Khởi tạo database

```bash
python manage.py migrate
```

### 7. Tạo tài khoản quản trị

```bash
python manage.py createsuperuser
```

Làm theo hướng dẫn trong terminal để tạo tài khoản.

### 8. Chạy ứng dụng

```bash
python manage.py runserver
```

Mở trình duyệt và truy cập:

```text
http://127.0.0.1:8000/
```

> Nếu dự án yêu cầu biến môi trường hoặc cấu hình database riêng, hãy thiết lập các giá trị tương ứng trước khi chạy ứng dụng.

### Biến môi trường Django

| Biến | Ý nghĩa | Mặc định khi phát triển |
|---|---|---|
| `DJANGO_SECRET_KEY` | Khóa bí mật của Django (bắt buộc đặt khi triển khai) | khóa dev cố định |
| `DJANGO_DEBUG` | Bật/tắt chế độ gỡ lỗi (`true`/`false`) | `true` |
| `DJANGO_ALLOWED_HOSTS` | Danh sách host, phân tách bằng dấu phẩy | `xay-dung-he-thong-dat-hang-truc-tuyen-va.onrender.com,localhost,127.0.0.1` |
| `DJANGO_TIME_ZONE` | Múi giờ hiển thị và tính ngày | `Asia/Ho_Chi_Minh` |

## 🛒 Đặt hàng (giai đoạn 1)

Danh mục món ăn, giỏ hàng theo tài khoản khách hàng và đơn hàng được lưu bằng Django database. Sau khi cập nhật mã nguồn, chạy migration để tạo các bảng và nạp danh mục món mẫu:

```bash
cd myproject
python manage.py migrate
```

Các API khách hàng hiện có:

- `GET /api/products/`: danh mục món đang bán, kèm `available_branches`/`total_branches` (số chi nhánh đang thực sự phục vụ được món: đang mở, đang nhận đơn, chưa quá tải, món không bị tắt và đủ nguyên liệu cho 1 phần) và bản đồ `availability` theo chi nhánh.
- `GET /api/cart/`: giỏ hàng của tài khoản đang đăng nhập.
- `POST /api/cart/items/<product_code>/`: thêm món; `PATCH` cập nhật số lượng; `DELETE` xóa món. Trả 409 nếu món đã hết ở tất cả chi nhánh đang hoạt động.
- `GET /api/orders/`: lịch sử đơn của tài khoản đang đăng nhập.
- `POST /api/orders/`: tạo đơn từ giỏ hàng; máy chủ tự tính giá theo danh mục trong database, chặn 409 nếu có món hết ở mọi chi nhánh và điều phối + gán chi nhánh trong cùng transaction (khóa các chi nhánh ứng viên để không vượt công suất).
- `GET /api/orders/<code>/`: xem đơn của chính tài khoản đó.
- `POST /api/orders/<code>/cancel/`: khách tự hủy đơn đang `pending`/`confirmed` (chưa chế biến) của chính mình; đơn QR đã thanh toán hoặc đơn đã vào bếp bị từ chối 409. Hủy đơn đã giao cho chi nhánh sẽ hoàn nguyên liệu và đồng bộ lại trạng thái món; giao dịch QR đang chờ bị chuyển sang `voided`; giải phóng công suất chi nhánh/shipper.

### Tiếp nhận và xử lý đơn tại chi nhánh

Đơn mới vào hộp đơn chung của các chi nhánh. Nhân viên đã được gán `BranchMembership` có thể xem đơn chờ; chi nhánh nào nhận trước sẽ được gán đơn đó. Đơn thanh toán QR (`qr`) chỉ được nhận và hiển thị cho chi nhánh sau khi SePay xác nhận thanh toán (`payment_status = paid`); đơn COD (`cod`) được nhận ngay. Chỉ chi nhánh đã nhận mới được chuyển trạng thái theo thứ tự `Đã xác nhận` → `Đang chuẩn bị` → `Sẵn sàng giao`. Khi đơn ở trạng thái `Sẵn sàng giao`, shipper thuộc chính chi nhánh sẽ thấy đơn trong mục **Giao hàng** và tự bấm **Nhận đơn**; đơn chuyển sang `Đang giao` và gắn shipper đó (thao tác nguyên tử, shipper khác không nhận lại được). Nhân viên/quản trị chi nhánh không phân công shipper và từ bước này không được đổi trạng thái đơn nữa — chỉ shipper đã nhận đơn được xác nhận `Hoàn thành` trong tab **Giao hàng** (giao diện shipper hiển thị đơn sẵn sàng chưa có người nhận của chi nhánh và các đơn của chính mình). Các trạng thái và shipper được lưu trong database.

Khi giao diện chi nhánh đang mở và tab trình duyệt hiển thị, danh sách đơn tự đồng bộ mỗi 5 giây; khi quay lại tab, giao diện kiểm tra đơn ngay. Trong chi tiết đơn ở trạng thái `Sẵn sàng giao`, khối dưới tổng tiền chỉ hiển thị trạng thái **Shipper đang nhận đơn** (không có nút chọn/phân công shipper); đơn đang giao hiển thị **Shipper đang giao đơn** kèm thông tin shipper đã tự nhận.

- `GET /api/branch/orders/`: danh sách đơn chờ chung (ẩn đơn QR chưa thanh toán) và đơn của chi nhánh đang đăng nhập; tài khoản `delivery` thấy các đơn `Sẵn sàng giao` chưa có shipper của chi nhánh mình cùng các đơn đã do chính mình nhận/giao.
- `POST /api/branch/orders/<code>/claim/`: nhận một đơn chờ; yêu cầu `branch_admin`/`branch_staff` và đơn QR phải đã thanh toán. Trong cùng transaction có khóa, máy chủ kiểm tra lại chi nhánh đang bật nhận đơn, chưa quá tải (`max_capacity`), đơn nằm trong bán kính 10 km (khi cả đơn và chi nhánh có tọa độ hợp lệ), món không bị tắt và đủ nguyên liệu cho toàn bộ đơn; không đạt trả 409 kèm lý do và không trừ kho. Khi nhận thành công, hệ thống trừ nguyên liệu theo công thức và tự đồng bộ trạng thái món (`on`/`low`/`off`).
- `POST /api/branch/orders/<code>/status/`: chuyển trạng thái đơn theo luồng; không cho lùi trạng thái hay hoàn tất đơn QR chưa thanh toán. `branch_admin`/`branch_staff` chỉ được `Đã xác nhận` → `Đang chuẩn bị` → `Sẵn sàng giao` (gọi `Hoàn thành` bị từ chối 403, kèm thông báo phân biệt đơn chưa có shipper hay đã có shipper). Tài khoản `delivery` chỉ được xác nhận hoàn tất đơn `Đang giao` có `shipper` là chính mình; khi hoàn tất đơn COD, hệ thống tự tạo phiếu thanh toán và đánh dấu đã thanh toán.
- `POST /api/branch/orders/<code>/claim-delivery/`: tài khoản `delivery` tự nhận đơn `Sẵn sàng giao` chưa có shipper của chi nhánh mình (đơn QR phải đã thanh toán), gắn shipper và chuyển sang `Đang giao`; trả 409 nếu đơn đã có người nhận, không còn sẵn sàng hoặc shipper đang giao tối đa 3 đơn cùng lúc, 404 nếu đơn không thuộc chi nhánh.
- `POST /api/branch/orders/<code>/cod-payment/`: xác nhận thu tiền COD cho đơn đã hoàn thành, tạo phiếu thanh toán và đánh dấu đã thanh toán.
- `PATCH /api/branch/accepting-orders/`: bật/tắt nhận đơn của chi nhánh (chỉ `branch_admin`).

Tài khoản shipper cần có role `delivery` và `BranchMembership` gắn với chi nhánh. Phí giao hàng đang cố định 15.000đ. Phương thức thanh toán chỉ gồm COD (`cod`) và chuyển khoản QR qua SePay Sandbox (`qr`).

### Quản lý nhân sự và bảng lương chi nhánh

- Trên thanh điều hướng của `branch_admin`, **Quản lý thành viên** và **Lương tháng** được gộp thành một mục duy nhất **Nhân sự & lương** với **một bảng duy nhất** theo kỳ lương đang chọn: mỗi dòng là một thành viên gồm thông tin tài khoản, vai trò, số điện thoại, trạng thái hoạt động, lương cơ bản, phụ cấp/thưởng, khấu trừ, thực lĩnh, trạng thái lương/ghi chú và cột **Thao tác** dùng chung (thao tác lương + đổi vai trò/xóa). Phía trên bảng là thống kê nhân sự, thống kê quỹ lương, thanh chọn kỳ lương và nút xuất CSV. Thêm/xóa/đổi vai trò thành viên sẽ tự đồng bộ lại bảng lương của kỳ đang chọn (chỉ tính nhân viên đang hoạt động). Các đường dẫn hash cũ `#b-members`, `#b-payroll` vẫn mở mục hợp nhất này.
- `GET /api/branch/members/`, `GET /api/branch/members/stats/`, `POST /api/branch/members/add/`, `DELETE /api/branch/members/<user_id>/remove/`, `PATCH /api/branch/members/<user_id>/role/`: chỉ `branch_admin` quản lý thành viên chi nhánh. Nếu bỏ trống mật khẩu, hệ thống tự sinh mật khẩu tạm an toàn và trả về **một lần** trong trường `temporary_password` của phản hồi tạo tài khoản (giao diện hiển thị một lần để bàn giao; mật khẩu không lưu dạng rõ và không xuất hiện ở API danh sách); luôn bảo vệ quản trị viên chi nhánh cuối cùng và không xóa shipper đang có đơn giao. Có thể khai báo `email` khi tạo thành viên để tài khoản đăng nhập được bằng email/Gmail.
- `GET /api/branch/payroll/`, `GET /api/branch/payroll/stats/`, `POST /api/branch/payroll/upsert/`, `PATCH /api/branch/payroll/<id>/status/`, `GET /api/branch/payroll/export/`: chỉ `branch_admin`. Trạng thái bảng lương `Chờ duyệt` → `Đã duyệt` → `Đã thanh toán` (có thể từ chối và mở lại); không sửa được bảng lương đã duyệt/đã thanh toán. Thực lĩnh = lương cơ bản + phụ cấp − khấu trừ. Trên giao diện hợp nhất, nút **Cấu hình lương** mở hộp thoại thêm mới; ngay trong bảng, mỗi dòng có nút **Chốt lương** (khi chưa có bản ghi), nút **Sửa** (khi đang chờ duyệt/bị từ chối) và các nút chuyển trạng thái tương ứng.

### Báo cáo thu chi tại tab Tổng quan chi nhánh

- Tài khoản `branch_admin` và `branch_staff` mở tab **Tổng quan** sẽ thấy khối **Thu chi & doanh thu**: 4 thẻ KPI, biểu đồ cột SVG theo ngày (doanh thu – chi phí), biểu đồ vòng cơ cấu phương thức thanh toán (COD, QR, tiền mặt/QR tại bàn), top món bán chạy và sổ thu chi gần đây. Có thể đổi kỳ **Hôm nay / 7 ngày / 30 ngày / Tháng này** hoặc bấm **Làm mới**; số liệu tự đồng bộ khi poll tab Tổng quan (tối đa mỗi 15 giây) và sau mỗi thao tác đơn/kho.
- `GET /api/branch/finance-report/?range=today|7d|30d|month` (mặc định `7d`, giá trị sai trả 400): chỉ `branch_admin` và `branch_staff`; tài khoản `delivery` nhận 403. Doanh thu gồm đơn giao `Hoàn thành` đã thu tiền (COD hoặc QR đã thanh toán) theo ngày tạo đơn và đơn tại bàn `Hoàn thành` & đã thanh toán theo ngày hoàn tất. Chi phí gồm phiếu nhập kho thực tế (`PurchaseLog`) và lương phân bổ theo kỳ = tổng thực lĩnh cấu hình lương hiện hành của nhân sự đang hoạt động × số ngày / 30 (làm tròn từng ngày); lợi nhuận = doanh thu − tổng chi.
- `branch_staff` không nhận được `salary_cost`, `monthly_salary_total`, `profit`, `profit_margin`, `payroll_cost` trong chuỗi ngày và mục lương trong `expense_breakdown`; giao diện thay bằng 4 KPI **Doanh thu**, **Chi nhập hàng**, **Đơn hoàn tất**, **Giá trị TB/đơn** kèm ghi chú phân quyền. Tài khoản `delivery` vẫn chỉ thấy trang giao hàng.

### Kho nguyên liệu, bàn và đặt món tại bàn

- `GET|POST /api/branch/ingredients/`, `PATCH|DELETE /api/branch/ingredients/<id>/`, `POST /api/branch/inventory/save/`: `branch_admin` và `branch_staff` quản lý nguyên liệu, nhập/xuất kho; mọi dòng được kiểm tra trước khi ghi. Mỗi lần thay đổi kho hoặc công thức món, trạng thái bán của các món có công thức được đồng bộ lại theo tồn kho thực tế (đủ làm 1 phần trở lên → `on`, nếu sau khi làm 1 phần nguyên liệu còn lại ≤ mức tối thiểu → `low`, không đủ 1 phần → `off`); món được tắt thủ công vẫn có thể bị tính lại khi kho thay đổi.
- `GET /api/branch/tables/`, `POST /api/branch/tables/`, `PATCH|DELETE /api/branch/tables/<id>/`, `POST /api/branch/tables/<id>/pay/`: quản lý bàn và thanh toán tại bàn; không xóa bàn đã có đơn/giao dịch hoặc đang có khách.
- `GET /api/public/table/<qr_code>/`, `POST /api/public/dine-in-orders/`: khách quét QR gọi món tại bàn; số lượng mỗi món từ 1 đến 20, từ chối món ngừng bán/hết hàng, chi nhánh tạm ngưng nhận đơn hoặc đang quá tải (409), và 400 nếu thiếu nguyên liệu. Phản hồi bàn có thêm `branch_id` và `is_accepting_orders` để menu QR lọc món theo đúng chi nhánh.
- `POST /api/branch/dine-in-orders/<id>/status/`: luồng `Chờ xử lý` → `Đang chuẩn bị` → `Đã phục vụ`, có thể hủy khi chưa thanh toán; nguyên liệu được kiểm tra và trừ một lần khi bắt đầu chuẩn bị (thiếu trả 409), hoàn lại kho nếu hủy từ `Đang chuẩn bị` và đồng bộ lại trạng thái món.

## 🌐 Triển khai trực tuyến

Dự án được cấu hình để triển khai trên nền tảng Render.

**Website:**  
https://xay-dung-he-thong-dat-hang-truc-tuyen-va.onrender.com

**Các thành phần triển khai chính:**

- GitHub: Lưu trữ mã nguồn và hỗ trợ quy trình cập nhật dự án.
- Render: Build và chạy ứng dụng web.
- Gunicorn: Khởi chạy ứng dụng Django.
- WhiteNoise: Hỗ trợ phục vụ CSS, JavaScript và các file tĩnh đã được thu thập.

Cấu hình triển khai cần phù hợp với cấu trúc thư mục thực tế của repository.

Ví dụ, nếu Render sử dụng thư mục gốc repository làm Root Directory, lệnh khởi chạy có thể được cấu hình như sau:

```bash
cd myproject && gunicorn myproject.wsgi:application
```

Build Command cần cài thư viện, chạy database migration và thu thập file tĩnh:

```bash
pip install -r requirements.txt && cd myproject && python manage.py migrate && python manage.py collectstatic --noinput
```

Nếu triển khai SQLite trên Render Free, database file nằm trên ổ đĩa tạm và dữ liệu giỏ hàng/đơn hàng có thể mất sau khi service khởi động lại, ngủ hoặc triển khai lại. Cần chuyển sang database bên ngoài hoặc ổ đĩa persistent phù hợp nếu cần giữ dữ liệu lâu dài.

**Lưu ý về database:** Database trên môi trường triển khai cần được cấu hình riêng và bảo đảm lưu trữ bền vững. Nếu sử dụng SQLite trên hệ thống tệp không được lưu trữ bền vững, dữ liệu có thể bị mất khi dịch vụ được khởi tạo lại hoặc triển khai lại. PostgreSQL là lựa chọn phù hợp khi cần lưu trữ dữ liệu đơn hàng và khách hàng lâu dài.

## 🔐 Phân quyền người dùng

Hệ thống định hướng phân chia quyền truy cập theo các vai trò:

| Vai trò | Phạm vi hoạt động |
|---|---|
| `customer` | Đặt hàng, giỏ hàng, xem đơn và thanh toán của chính mình |
| `branch_staff` | Xử lý đơn của chi nhánh (nhận đơn, cập nhật trạng thái tới Sẵn sàng giao, xác nhận thu COD), kho nguyên liệu, bàn và đơn tại bàn; không phân công shipper, không quản lý nhân sự/bảng lương |
| `delivery` | Tự nhận đơn `Sẵn sàng giao` chưa có shipper của chi nhánh mình và xác nhận hoàn tất đơn đang giao của chính mình trong tab Giao hàng |
| `branch_admin` | Toàn quyền nghiệp vụ chi nhánh, quản lý thành viên và bảng lương chi nhánh |
| `super_admin` | Quản lý toàn hệ thống: chi nhánh, người dùng, thống kê và lương nhân viên |

Việc phân quyền giúp giới hạn quyền truy cập vào các chức năng theo vai trò và phạm vi quản lý của người dùng.

Khách hàng đăng nhập tại `/customer/signin/` bằng tên đăng nhập, số điện thoại hoặc email (kể cả Gmail, không phân biệt hoa/thường). Nhân viên (`branch_staff`, `delivery`), quản trị chi nhánh (`branch_admin`) và quản trị tổng (`super_admin`) đăng nhập tại cổng nội bộ `/login/` bằng tên đăng nhập hoặc email (không phân biệt hoa/thường, tự động bỏ khoảng trắng đầu/cuối). Nếu tài khoản nội bộ đăng nhập nhầm ở trang khách hàng, hệ thống báo rõ và gợi ý chuyển sang `/login/`; tài khoản khách hàng đăng nhập nhầm ở `/login/` cũng được gợi ý sang trang đăng nhập khách hàng.

## 👥 Thành viên dự án

Dự án được thực hiện theo hình thức làm việc nhóm.

Các thành viên cùng tham gia xây dựng, phát triển và hoàn thiện hệ thống thông qua GitHub.

*Danh sách thành viên và phân công công việc sẽ được cập nhật theo thực tế của nhóm.*

## 🚀 Định hướng phát triển

- Hoàn thiện các chức năng đặt hàng và quản lý đơn hàng.
- Hoàn thiện quy trình điều phối đơn hàng giữa các chi nhánh.
- Nâng cao khả năng theo dõi trạng thái đơn hàng.
- Hoàn thiện giao diện quản trị cho từng vai trò.
- Tối ưu giao diện trên máy tính và thiết bị di động.
- Tăng cường bảo mật và kiểm soát quyền truy cập.
- Hoàn thiện cấu hình database và khả năng lưu trữ dữ liệu lâu dài.
- Tối ưu hiệu năng và độ ổn định khi triển khai trực tuyến.

## 📄 Giấy phép

Dự án được phát triển phục vụ mục đích học tập và xây dựng đồ án.

Thông tin về giấy phép sử dụng và phân phối mã nguồn sẽ được bổ sung theo quyết định của nhóm.

## Tích hợp thanh toán SePay Sandbox

Luồng QR dùng cổng thanh toán SePay Sandbox. Khách hàng được chuyển sang trang checkout của SePay; đơn chỉ được hiển thị cho chi nhánh sau khi endpoint IPN xác nhận đã thanh toán.

### Cấu hình môi trường

Thiết lập các biến môi trường sau trên máy chạy Django hoặc trong phần Environment của dịch vụ triển khai:

| Biến | Giá trị |
|---|---|
| `SEPAY_ENVIRONMENT` | `sandbox` |
| `SEPAY_MERCHANT_ID` | Merchant ID Sandbox trong tài khoản SePay |
| `SEPAY_MERCHANT_SECRET_KEY` | Secret Key Sandbox dùng ký form checkout |
| `SEPAY_IPN_SECRET_KEY` | Khóa tự đặt trong cấu hình xác thực IPN của SePay |
| `SEPAY_PUBLIC_BASE_URL` | Domain HTTPS công khai của ứng dụng, không có dấu `/` ở cuối |

Trong PowerShell, đặt biến cho phiên terminal hiện tại trước khi chạy Django:

```powershell
$env:SEPAY_ENVIRONMENT = "sandbox"
$env:SEPAY_MERCHANT_ID = "YOUR_SANDBOX_MERCHANT_ID"
$env:SEPAY_MERCHANT_SECRET_KEY = "YOUR_SANDBOX_SECRET_KEY"
$env:SEPAY_IPN_SECRET_KEY = "YOUR_IPN_SECRET"
$env:SEPAY_PUBLIC_BASE_URL = "https://your-public-domain.example"
```

Không commit các giá trị bí mật vào Git. Sandbox và Production dùng bộ Merchant ID/Secret Key riêng.

### Cấu hình IPN trên SePay

Trong Cổng thanh toán → Cấu hình → IPN, khai báo URL:

```text
https://your-public-domain.example/payments/sepay/ipn/
```

Chọn xác thực bằng `SECRET_KEY` và nhập cùng giá trị đã đặt trong `SEPAY_IPN_SECRET_KEY`. SePay cần truy cập được domain công khai này; `localhost` không dùng được làm IPN URL.

Ứng dụng dùng `POST /api/orders/<mã-đơn>/payment/` để tạo form thanh toán đã ký và chuyển khách sang Sandbox. SePay gửi IPN về `POST /payments/sepay/ipn/`; các URL thành công, lỗi và hủy sẽ đưa khách về danh sách đơn hàng.
