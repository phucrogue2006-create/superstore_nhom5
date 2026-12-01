# Superstore Nhóm 5 — Cloud Edition v2.0 (Quản lý Bán hàng Chuẩn 3NF)

Ứng dụng web quản lý bán hàng hoàn chỉnh cho Đồ án Kết thúc học phần Cơ sở dữ liệu (`Final_Exam_Database_Project_EN.docx`), đồng bộ bộ 6 file SQL mới nhất (`01_schema.sql` → `06_kiem_thu.sql`), thiết kế giao diện HTML5/CSS3/JS hiện đại, tích hợp xuất **CSV & Excel (`.xlsx`)** trên mọi trang dữ liệu và đóng gói sẵn để **đẩy lên Đám mây (Cloud)** cho nhiều máy thao tác chung 1 CSDL.

---

## 1. Tính năng nổi bật (Bản nâng cấp v2.0)

- **CSDL Chuẩn 3NF & Tự động hóa (`sql/01` → `sql/06`):**
  - 14 bảng chuẩn 3NF, 4 Views, hàm `fn_TinhTongTienDonHang`, 4 Triggers kiểm soát tồn kho & luồng trạng thái đơn, 11 Stored Procedures.
  - Trang **Kiểm thử Tự động (`/tests`)** chạy trực tiếp bộ ca kiểm thử từ `06_kiem_thu.sql` (`T01`–`T24`) bằng `SAVEPOINT / ROLLBACK` không làm thay đổi dữ liệu gốc.
- **Nhập liệu, CRUD & Kiểm tra hợp lệ Client + Server (Mục 3.2):**
  - Form **Master–Detail** đặt hàng (`/orders/new`) có ô tìm nhanh trong 1.072 sản phẩm, khóa mặt hàng hết kho, chống trùng mã SP và tự tính tổng tiền.
  - CRUD đầy đủ cho **Products**, **Customers**, **Suppliers** và chi tiết đơn **Pending** (`/orders/<id>`).
  - Kiểm tra dữ liệu đồng bộ ở cả **Client (`app.js`)** và **Server (`db.py`)**: trường bắt buộc, Email (`UNIQUE`), số điện thoại, `Giá vốn <= Giá bán`, `Tồn kho >= 0`, `Từ ngày <= Đến ngày`, `Ngày giao >= Ngày đặt`.
- **Xuất file CSV & Excel ở mọi phân hệ (Mục 3.3 & 3.4):**
  - Xuất **Excel (`.xlsx` có định dạng bảng, cố định dòng tiêu đề)** và **CSV (UTF-8 BOM mở trực tiếp bằng Microsoft Excel không lỗi tiếng Việt)** tại: Đơn hàng (`/orders`), Hóa đơn (`/orders/<id>`), Sản phẩm (`/products`), Khách hàng (`/customers`), Nhà cung cấp (`/suppliers`), 12 Truy vấn SQL (`/queries`), Báo cáo (`/reports`), và Kiểm thử (`/tests`).
  - Tích hợp thêm nút **Bảng HTML → CSV / Excel** xử lý trực tiếp ngay trên trình duyệt.
- **Đồng bộ Đám mây Đa thiết bị & Bảo mật (Mục 3.5 — Điểm cộng):**
  - Đăng nhập PBKDF2-SHA256 (có nút vào nhanh 1 chạm cho Admin / Staff / Customer), phân quyền RBAC.
  - Cơ chế SQLite `WAL` đa luồng + WSGI chuẩn PEP-3333 (`wsgi.py`) giúp nhiều máy tính/điện thoại cùng thao tác chung 1 CSDL trên Cloud mượt mà.
  - Trang **Sao lưu & Phục hồi (`/backup`)** cho phép tạo Hot Backup trên Cloud và **tải file `.db` về máy cá nhân**.

---

## 2. Tài khoản đăng nhập

| Vai trò | Tên đăng nhập / Email | Mật khẩu |
|---|---|---|
| **Admin (Demo nhanh)** | `demo_admin` | `Admin@123` |
| **Staff (Demo nhanh)** | `demo_staff` | `Staff@123` |
| **Customer (Seed SQL)** | `emily.phan.13915@example.com` | `Khach@123` |

*(Các tài khoản gốc của nhóm trong bảng `Users` gồm `admin`, `manager`, `staff01`, `staff02` vẫn giữ nguyên mật khẩu riêng của nhóm).*

---

## 3. Hướng dẫn Đẩy lên Đám mây (Cloud) để nhiều máy cùng thao tác

### Cách 1: PythonAnywhere.com (Khuyên dùng nhất — Miễn phí 100%, KHÔNG cần cài Git, lưu DB vĩnh viễn)
Dự án đã đóng gói sẵn file **`superstore_cloud_bundle.zip`** để bạn đẩy lên Cloud chỉ trong 2 phút:

1. Đăng ký tài khoản miễn phí (gói *Beginner*) tại: https://www.pythonanywhere.com
2. Vào tab **Files** → nhấn **Upload a file** → chọn file `superstore_cloud_bundle.zip` trong thư mục dự án.
3. Mở tab **Consoles** → chọn **Bash** và chạy 2 lệnh:
   ```bash
   mkdir -p ~/superstore && unzip -o ~/superstore_cloud_bundle.zip -d ~/superstore
   pip install --user Jinja2 openpyxl
   ```
4. Mở tab **Web** → nhấn **Add a new web app** → **Next** → chọn **Manual configuration** → chọn **Python 3.10 / 3.12** → **Next**.
5. Trong trang cấu hình **Web**:
   - Mục **Source code:** điền `/home/<ten_tai_khoan_cua_ban>/superstore`
   - Mục **WSGI configuration file:** bấm vào link file WSGI, xóa toàn bộ nội dung mẫu và dán 4 dòng sau:
     ```python
     import sys
     path = '/home/<ten_tai_khoan_cua_ban>/superstore'
     if path not in sys.path:
         sys.path.insert(0, path)
     from wsgi import application
     ```
   - Nhấn **Save**, quay lại tab **Web** bấm nút xanh **Reload**.
6. Mở đường dẫn `https://<ten_tai_khoan_cua_ban>.pythonanywhere.com` trên bất kỳ máy tính hay điện thoại nào — mọi thao tác đặt đơn, thêm/sửa sản phẩm, xuất CSV/Excel đều dùng chung 1 CSDL thời gian thực!

### Cách 2: Render.com hoặc Railway.app (Miễn phí qua GitHub Web)
1. Tạo repository mới trên https://github.com → chọn **uploading an existing file** trên trình duyệt và kéo toàn bộ thư mục mã nguồn lên (đã có sẵn `render.yaml`, `Procfile`, `Dockerfile`, `requirements.txt`).
2. Đăng nhập https://render.com → **New +** → **Blueprint** (hoặc **Web Service**) → kết nối repository vừa tạo → nhấn **Deploy**.

---

## 4. Chạy Local trên máy Giảng viên (Mục 8)

### Chế độ mặc định (SQLite tự khởi tạo từ `sql/02_seed_data.sql` — không cần cài SQL Server)
```powershell
pip install -r requirements.txt
python app.py
```
Truy cập: `http://127.0.0.1:8000`

### Chế độ kết nối trực tiếp SQL Server (`Superstore_Nhom5`)
Sau khi chạy lần lượt `01_schema.sql` → `02_seed_data.sql` → `03_programmability.sql` trong SSMS:
```powershell
$env:DB_BACKEND = "mssql"
$env:MSSQL_CONN_STR = "DRIVER={ODBC Driver 17 for SQL Server};SERVER=localhost;DATABASE=Superstore_Nhom5;Trusted_Connection=yes;TrustServerCertificate=yes;"
python app.py
```
