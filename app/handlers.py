"""HTTP request router, RBAC enforcement, validation, and Jinja2 rendering."""

from __future__ import annotations

import json
import mimetypes
import re
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler
from typing import Any, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app import db
from app.auth import hash_password, sign_session, verify_password, verify_session
from app.config import DB_BACKEND, STATIC_DIR, TEMPLATES_DIR
from app.exports import export_csv, export_xlsx
from app.queries_catalog import QUERIES_CATALOG

jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def _fmt_money(val: Any) -> str:
    try:
        return f"${float(val):,.2f}"
    except (TypeError, ValueError):
        return "$0.00"


def _fmt_pct(val: Any) -> str:
    try:
        return f"{float(val) * 100:.0f}%"
    except (TypeError, ValueError):
        return "0%"


jinja_env.filters["money"] = _fmt_money
jinja_env.filters["pct"] = _fmt_pct


class SuperstoreHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise server log
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {format % args}")

    # -----------------------------------------------------------------
    # Request / Session / Response helpers
    # -----------------------------------------------------------------
    def _parse_cookies(self) -> dict[str, str]:
        raw = self.headers.get("Cookie", "")
        c = cookies.SimpleCookie()
        c.load(raw)
        return {k: v.value for k, v in c.items()}

    def _current_user(self) -> Optional[dict[str, Any]]:
        token = self._parse_cookies().get("ss_session")
        return verify_session(token)

    def _get_flash(self) -> Optional[dict[str, str]]:
        raw = self._parse_cookies().get("ss_flash")
        if not raw:
            return None
        try:
            return json.loads(urllib.parse.unquote(raw))
        except Exception:
            return None

    def _read_form(self) -> dict[str, list[str]]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        return urllib.parse.parse_qs(body, keep_blank_values=True)

    @staticmethod
    def _fval(form: dict[str, list[str]], key: str, default: str = "") -> str:
        vals = form.get(key)
        return vals[0] if vals else default

    def _send_html(
        self,
        template_name: str,
        status: int = 200,
        extra_headers: Optional[list[tuple[str, str]]] = None,
        **context: Any,
    ) -> None:
        user = self._current_user()
        flash = context.pop("flash_override", None) or self._get_flash()
        tpl = jinja_env.get_template(template_name)
        html = tpl.render(
            user=user,
            flash=flash,
            db_backend=DB_BACKEND.upper(),
            current_path=urllib.parse.urlparse(self.path).path,
            **context,
        )
        data = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if flash and not extra_headers:
            self.send_header("Set-Cookie", "ss_flash=; Path=/; Max-Age=0")
        elif flash and extra_headers and not any(k.lower() == "set-cookie" and "ss_flash=" in v for k, v in extra_headers):
            self.send_header("Set-Cookie", "ss_flash=; Path=/; Max-Age=0")
        for k, v in extra_headers or []:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str, flash: Optional[tuple[str, str]] = None, extra_cookies: Optional[list[str]] = None) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        if flash:
            payload = urllib.parse.quote(json.dumps({"kind": flash[0], "text": flash[1]}, ensure_ascii=False))
            self.send_header("Set-Cookie", f"ss_flash={payload}; Path=/; HttpOnly; SameSite=Lax")
        for c in extra_cookies or []:
            self.send_header("Set-Cookie", c)
        self.end_headers()

    def _send_bytes(self, content: bytes, content_type: str, filename: Optional[str] = None) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_export(self, fmt: str, filename_stem: str, title: str, headers: list[str], rows: list[list[Any]]) -> None:
        if fmt == "csv":
            return self._send_bytes(export_csv(headers, rows), "text/csv; charset=utf-8", f"{filename_stem}.csv")
        return self._send_bytes(
            export_xlsx(title, headers, rows),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{filename_stem}.xlsx",
        )

    def _require_login(self) -> Optional[dict[str, Any]]:
        user = self._current_user()
        if not user:
            self._redirect("/login", ("warning", "Vui lòng đăng nhập để tiếp tục."))
            return None
        return user

    def _require_staff_or_admin(self) -> Optional[dict[str, Any]]:
        user = self._require_login()
        if not user:
            return None
        if user.get("role") not in ("Admin", "Staff"):
            self._redirect("/", ("danger", "Bạn không có quyền truy cập chức năng quản trị này!"))
            return None
        return user

    def _require_admin(self) -> Optional[dict[str, Any]]:
        user = self._require_login()
        if not user:
            return None
        if user.get("role") != "Admin":
            self._redirect("/", ("danger", "Chức năng này chỉ dành cho quản trị viên (Admin)!"))
            return None
        return user

    # -----------------------------------------------------------------
    # GET Router
    # -----------------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/healthz":
            return self._send_json({"status": "ok", "backend": DB_BACKEND})

        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/"):])

        if path == "/login":
            if self._current_user():
                return self._redirect("/")
            lookups = db.get_lookups()
            return self._send_html("login.html", segments=lookups["segments"])

        if path == "/logout":
            return self._redirect(
                "/login",
                ("success", "Đã đăng xuất thành công."),
                extra_cookies=["ss_session=; Path=/; Max-Age=0"],
            )

        user = self._require_login()
        if not user:
            return

        if path == "/api/sync-status":
            return self._send_json(db.get_system_sync_info())

        if path == "/":
            cust_id = user["customer_id"] if user["role"] == "Customer" else None
            summary = db.get_dashboard_summary(customer_id=cust_id)
            sync_info = db.get_system_sync_info()
            return self._send_html("dashboard.html", summary=summary, sync_info=sync_info)

        if path == "/orders":
            return self._get_orders(user, qs)

        if path == "/orders/new":
            lookups = db.get_lookups()
            return self._send_html("order_new.html", lookups=lookups)

        m_ord_exp = re.fullmatch(r"/orders/([^/]+)/export", path)
        if m_ord_exp:
            return self._get_order_export(user, urllib.parse.unquote(m_ord_exp.group(1)), qs)

        m_inv = re.fullmatch(r"/orders/([^/]+)/invoice", path)
        if m_inv:
            return self._get_invoice(user, urllib.parse.unquote(m_inv.group(1)))

        m_ord = re.fullmatch(r"/orders/([^/]+)", path)
        if m_ord:
            return self._get_order_detail(user, urllib.parse.unquote(m_ord.group(1)))

        if path == "/products":
            return self._get_products(user, qs)

        if path == "/customers":
            if not self._require_staff_or_admin():
                return
            return self._get_customers(qs)

        if path == "/suppliers":
            if not self._require_staff_or_admin():
                return
            return self._get_suppliers(qs)

        if path == "/queries":
            if not self._require_staff_or_admin():
                return
            return self._get_queries(qs)

        if path == "/reports":
            if not self._require_staff_or_admin():
                return
            return self._get_reports(qs)

        if path == "/reports/export":
            if not self._require_staff_or_admin():
                return
            return self._get_reports_export(qs)

        if path == "/tests":
            if not self._require_staff_or_admin():
                return
            return self._get_tests(qs)

        if path == "/backup/download":
            if not self._require_admin():
                return
            return self._get_backup_download(qs)

        if path == "/backup":
            if not self._require_admin():
                return
            backups = db.list_backups()
            sql_text = (db.SQL_DIR / "05_backup_restore.sql").read_text(encoding="utf-8")
            sync_info = db.get_system_sync_info()
            return self._send_html("backup.html", backups=backups, backup_sql=sql_text, sync_info=sync_info)

        self._send_html("error.html", status=404, code=404, message="Không tìm thấy trang bạn yêu cầu.")

    # -----------------------------------------------------------------
    # POST Router
    # -----------------------------------------------------------------
    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        form = self._read_form()

        if path == "/login":
            return self._post_login(form)
        if path == "/register":
            return self._post_register(form)
        if path == "/logout":
            return self._redirect(
                "/login",
                ("success", "Đã đăng xuất."),
                extra_cookies=["ss_session=; Path=/; Max-Age=0"],
            )

        user = self._require_login()
        if not user:
            return

        if path == "/orders/new":
            return self._post_create_order(user, form)

        m = re.fullmatch(r"/orders/([^/]+)/status", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_order_status(urllib.parse.unquote(m.group(1)), form)

        m = re.fullmatch(r"/orders/([^/]+)/details/add", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_order_detail_add(urllib.parse.unquote(m.group(1)), form)

        m = re.fullmatch(r"/orders/([^/]+)/details/(\d+)/update", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_order_detail_update(urllib.parse.unquote(m.group(1)), int(m.group(2)), form)

        m = re.fullmatch(r"/orders/([^/]+)/details/(\d+)/delete", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_order_detail_delete(urllib.parse.unquote(m.group(1)), int(m.group(2)))

        m = re.fullmatch(r"/orders/([^/]+)/delete", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_order_delete(urllib.parse.unquote(m.group(1)))

        if path == "/products/create":
            if not self._require_staff_or_admin():
                return
            return self._post_product_create(form)

        m = re.fullmatch(r"/products/([^/]+)/update", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_product_update(urllib.parse.unquote(m.group(1)), form)

        m = re.fullmatch(r"/products/([^/]+)/delete", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_product_delete(urllib.parse.unquote(m.group(1)))

        if path == "/customers/create":
            if not self._require_staff_or_admin():
                return
            return self._post_customer_create(form)

        m = re.fullmatch(r"/customers/([^/]+)/update", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_customer_update(urllib.parse.unquote(m.group(1)), form)

        m = re.fullmatch(r"/customers/([^/]+)/delete", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_customer_delete(urllib.parse.unquote(m.group(1)))

        if path == "/suppliers/create":
            if not self._require_staff_or_admin():
                return
            return self._post_supplier_create(form)

        m = re.fullmatch(r"/suppliers/(\d+)/update", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_supplier_update(int(m.group(1)), form)

        m = re.fullmatch(r"/suppliers/(\d+)/delete", path)
        if m:
            if not self._require_staff_or_admin():
                return
            return self._post_supplier_delete(int(m.group(1)))

        if path == "/backup/create":
            if not self._require_admin():
                return
            try:
                info = db.create_backup()
                return self._redirect("/backup", ("success", f"Đã sao lưu thành công: {info['name']} ({info['orders']} đơn, integrity={info['integrity']})."))
            except db.BusinessError as exc:
                return self._redirect("/backup", ("danger", str(exc)))

        if path == "/backup/verify":
            if not self._require_admin():
                return
            try:
                info = db.verify_backup(self._fval(form, "filename"))
                return self._redirect("/backup", ("success", f"Kiểm tra '{info['name']}' hợp lệ (integrity={info['integrity']}, {info['orders']} đơn, {info['order_details']} chi tiết)."))
            except db.BusinessError as exc:
                return self._redirect("/backup", ("danger", str(exc)))

        if path == "/backup/restore":
            if not self._require_admin():
                return
            try:
                info = db.restore_backup(self._fval(form, "filename"))
                return self._redirect("/backup", ("success", f"Đã khôi phục dữ liệu từ '{info['name']}' ({info['orders']} đơn, {info['order_details']} chi tiết)."))
            except db.BusinessError as exc:
                return self._redirect("/backup", ("danger", str(exc)))

        self._send_html("error.html", status=404, code=404, message="Endpoint POST không tồn tại.")

    # -----------------------------------------------------------------
    # Static files
    # -----------------------------------------------------------------
    def _serve_static(self, rel_path: str) -> None:
        safe = (STATIC_DIR / rel_path).resolve()
        if not str(safe).startswith(str(STATIC_DIR.resolve())) or not safe.is_file():
            self.send_error(404)
            return
        ctype, _ = mimetypes.guess_type(str(safe))
        self._send_bytes(safe.read_bytes(), ctype or "application/octet-stream")

    # -----------------------------------------------------------------
    # Auth handlers
    # -----------------------------------------------------------------
    def _post_login(self, form: dict[str, list[str]]) -> None:
        username = self._fval(form, "username").strip()
        password = self._fval(form, "password")
        if not username or not password:
            return self._redirect("/login", ("danger", "Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu."))

        acc = db.get_login_account(username)
        if not acc or not acc.get("IsActive") or not verify_password(password, acc["PasswordHash"]):
            return self._redirect("/login", ("danger", "Sai tên đăng nhập hoặc mật khẩu (hoặc tài khoản đã bị khóa)."))

        token = sign_session(
            {
                "user_id": acc["UserID"],
                "username": acc["Username"],
                "role": acc["Role"],
                "customer_id": acc["CustomerID"],
                "display_name": acc["TenHienThi"] or acc["Username"],
            }
        )
        return self._redirect(
            "/",
            ("success", f"Chào mừng {acc['TenHienThi'] or acc['Username']} ({acc['Role']})!"),
            extra_cookies=[f"ss_session={token}; Path=/; HttpOnly; SameSite=Lax"],
        )

    def _post_register(self, form: dict[str, list[str]]) -> None:
        name = self._fval(form, "customer_name")
        email = self._fval(form, "email")
        phone = self._fval(form, "phone")
        password = self._fval(form, "password")
        confirm = self._fval(form, "confirm_password")
        try:
            seg_id = int(self._fval(form, "segment_id", "1") or 1)
        except ValueError:
            return self._redirect("/login#register", ("danger", "Phân khúc khách hàng không hợp lệ!"))

        if len(password) < 6:
            return self._redirect("/login#register", ("danger", "Mật khẩu phải có ít nhất 6 ký tự!"))
        if password != confirm:
            return self._redirect("/login#register", ("danger", "Mật khẩu xác nhận không khớp!"))

        try:
            cid = db.register_customer(name, seg_id, email, phone, hash_password(password))
            return self._redirect("/login", ("success", f"Đăng ký thành công (Mã KH: {cid})! Hãy đăng nhập bằng email {email.strip()}."))
        except db.BusinessError as exc:
            return self._redirect("/login#register", ("danger", str(exc)))

    # -----------------------------------------------------------------
    # Orders handlers
    # -----------------------------------------------------------------
    def _get_orders(self, user: dict[str, Any], qs: dict[str, list[str]]) -> None:
        def q(k: str, d: str = "") -> str:
            return (qs.get(k, [d])[0] or "").strip()

        tu_khoa = q("q")
        status = q("status")
        region_id = int(q("region_id")) if q("region_id").isdigit() else None
        category_id = int(q("category_id")) if q("category_id").isdigit() else None
        tu_ngay = q("tu_ngay") or None
        den_ngay = q("den_ngay") or None
        sort_by = q("sort_by", "OrderDate") or "OrderDate"
        sort_dir = q("sort_dir", "DESC") or "DESC"
        export_fmt = q("export").lower()
        page = int(q("page", "1")) if q("page", "1").isdigit() else 1
        page_size = int(q("page_size", "12")) if q("page_size", "12").isdigit() else 12

        cust_filter = user["customer_id"] if user["role"] == "Customer" else None
        try:
            res = db.search_orders(
                tu_khoa=tu_khoa,
                status=status or None,
                region_id=region_id,
                tu_ngay=tu_ngay,
                den_ngay=den_ngay,
                category_id=category_id,
                customer_id=cust_filter,
                sap_xep_theo=sort_by,
                thu_tu=sort_dir,
                trang=1 if export_fmt in ("csv", "xlsx") else page,
                so_dong=5000 if export_fmt in ("csv", "xlsx") else page_size,
            )
        except db.BusinessError as exc:
            return self._redirect("/orders", ("danger", str(exc)))

        if export_fmt in ("csv", "xlsx"):
            headers = ["Mã đơn", "Ngày đặt", "Ngày giao", "Trạng thái", "Mã KH", "Khách hàng", "Vận chuyển", "Khu vực", "Bang", "Thành phố", "Mã bưu chính", "Số dòng", "Tổng tiền ($)"]
            rows = [
                [
                    o["OrderID"], o["OrderDate"], o["ShipDate"] or "", o["Status"],
                    o["CustomerID"], o["CustomerName"], o["ShipModeName"],
                    o["RegionName"], o["StateName"], o["CityName"], o["PostalCode"],
                    o["SoDong"], o["TongTien"],
                ]
                for o in res["rows"]
            ]
            return self._send_export(export_fmt, "DanhSach_DonHang", "Danh sách Đơn hàng (Superstore Nhóm 5)", headers, rows)
        lookups = db.get_lookups()
        total_pages = max(1, (res["total"] + res["page_size"] - 1) // res["page_size"])
        return self._send_html(
            "orders.html",
            orders=res["rows"],
            total=res["total"],
            page=res["page"],
            page_size=res["page_size"],
            total_pages=total_pages,
            lookups=lookups,
            filters={
                "q": tu_khoa,
                "status": status,
                "region_id": region_id,
                "category_id": category_id,
                "tu_ngay": tu_ngay or "",
                "den_ngay": den_ngay or "",
                "sort_by": sort_by,
                "sort_dir": sort_dir,
            },
        )

    def _post_create_order(self, user: dict[str, Any], form: dict[str, list[str]]) -> None:
        customer_id = user["customer_id"] if user["role"] == "Customer" else self._fval(form, "customer_id").strip()
        postal_code = self._fval(form, "postal_code").strip()
        try:
            ship_mode_id = int(self._fval(form, "ship_mode_id", "0") or 0)
        except ValueError:
            return self._redirect("/orders/new", ("danger", "Phương thức vận chuyển không hợp lệ!"))

        product_ids = form.get("product_id[]", [])
        quantities = form.get("quantity[]", [])
        discounts = form.get("discount[]", [])
        items = []
        for idx, pid in enumerate(product_ids):
            pid = pid.strip()
            if not pid:
                continue
            qty = quantities[idx] if idx < len(quantities) else "1"
            disc = discounts[idx] if (idx < len(discounts) and user["role"] in ("Admin", "Staff")) else "0"
            items.append({"ProductID": pid, "Quantity": qty, "Discount": disc or "0"})

        try:
            order_id, total = db.create_order(customer_id, ship_mode_id, postal_code, items)
            return self._redirect(f"/orders/{order_id}", ("success", f"Tạo đơn hàng {order_id} thành công! Tổng tiền: ${total:,.2f} (tồn kho đã tự động trừ qua Trigger)."))
        except db.BusinessError as exc:
            return self._redirect("/orders/new", ("danger", str(exc)))

    def _get_order_detail(self, user: dict[str, Any], order_id: str) -> None:
        cust_filter = user["customer_id"] if user["role"] == "Customer" else None
        try:
            inv = db.get_invoice(order_id, customer_id=cust_filter)
        except db.BusinessError as exc:
            return self._redirect("/orders", ("danger", str(exc)))
        lookups = db.get_lookups()
        return self._send_html("order_detail.html", master=inv["master"], details=inv["details"], lookups=lookups)

    def _get_invoice(self, user: dict[str, Any], order_id: str) -> None:
        cust_filter = user["customer_id"] if user["role"] == "Customer" else None
        try:
            inv = db.get_invoice(order_id, customer_id=cust_filter)
        except db.BusinessError as exc:
            return self._redirect("/orders", ("danger", str(exc)))
        return self._send_html("invoice.html", master=inv["master"], details=inv["details"])

    def _get_order_export(self, user: dict[str, Any], order_id: str, qs: dict[str, list[str]]) -> None:
        cust_filter = user["customer_id"] if user["role"] == "Customer" else None
        fmt = (qs.get("fmt", ["xlsx"])[0] or "xlsx").lower()
        try:
            inv = db.get_invoice(order_id, customer_id=cust_filter)
        except db.BusinessError as exc:
            return self._redirect("/orders", ("danger", str(exc)))
        m = inv["master"]
        headers = ["STT", "Mã đơn", "Khách hàng", "Mã SP", "Tên sản phẩm", "Số lượng", "Đơn giá ($)", "Giảm giá", "Thành tiền ($)"]
        rows = [
            [d["STT"], m["OrderID"], m["CustomerName"], d["ProductID"], d["ProductName"], d["Quantity"], d["UnitPrice"], d["Discount"], d["ThanhTien"]]
            for d in inv["details"]
        ]
        return self._send_export(fmt, f"HoaDon_{order_id}", f"Hóa đơn {order_id} - {m['CustomerName']}", headers, rows)

    def _post_order_status(self, order_id: str, form: dict[str, list[str]]) -> None:
        new_status = self._fval(form, "status").strip()
        ship_date = self._fval(form, "ship_date").strip() or None
        try:
            db.update_order_status(order_id, new_status, ship_date)
            msg = f"Đã cập nhật trạng thái đơn {order_id} sang {new_status}."
            if new_status == "Cancelled":
                msg += " Tồn kho sản phẩm đã được Trigger hoàn lại!"
            return self._redirect(f"/orders/{order_id}", ("success", msg))
        except db.BusinessError as exc:
            return self._redirect(f"/orders/{order_id}", ("danger", str(exc)))

    def _post_order_detail_add(self, order_id: str, form: dict[str, list[str]]) -> None:
        pid = self._fval(form, "product_id").strip()
        try:
            qty = int(self._fval(form, "quantity", "1") or 1)
            disc = float(self._fval(form, "discount", "0") or 0)
            db.add_order_detail(order_id, pid, qty, disc)
            return self._redirect(f"/orders/{order_id}", ("success", f"Đã thêm sản phẩm {pid} vào đơn {order_id}."))
        except (ValueError, db.BusinessError) as exc:
            return self._redirect(f"/orders/{order_id}", ("danger", str(exc)))

    def _post_order_detail_update(self, order_id: str, line_id: int, form: dict[str, list[str]]) -> None:
        try:
            qty = int(self._fval(form, "quantity", "1") or 1)
            disc = float(self._fval(form, "discount", "0") or 0)
            db.update_order_detail(line_id, order_id, qty, disc)
            return self._redirect(f"/orders/{order_id}", ("success", "Đã cập nhật số lượng/giảm giá và tự động điều chỉnh tồn kho qua Trigger."))
        except (ValueError, db.BusinessError) as exc:
            return self._redirect(f"/orders/{order_id}", ("danger", str(exc)))

    def _post_order_detail_delete(self, order_id: str, line_id: int) -> None:
        try:
            db.delete_order_detail(line_id, order_id)
            return self._redirect(f"/orders/{order_id}", ("success", "Đã xóa dòng chi tiết và hoàn lại tồn kho qua Trigger."))
        except db.BusinessError as exc:
            return self._redirect(f"/orders/{order_id}", ("danger", str(exc)))

    def _post_order_delete(self, order_id: str) -> None:
        try:
            db.delete_order(order_id)
            return self._redirect("/orders", ("success", f"Đã xóa đơn hàng {order_id} và hoàn lại tồn kho."))
        except db.BusinessError as exc:
            return self._redirect(f"/orders/{order_id}", ("danger", str(exc)))

    # -----------------------------------------------------------------
    # Products CRUD
    # -----------------------------------------------------------------
    def _get_products(self, user: dict[str, Any], qs: dict[str, list[str]]) -> None:
        def q(k: str, d: str = "") -> str:
            return (qs.get(k, [d])[0] or "").strip()

        kw = q("q")
        cat_id = int(q("category_id")) if q("category_id").isdigit() else None
        stock_status = q("stock_status") or None
        sort_by = q("sort_by", "ProductName") or "ProductName"
        sort_dir = q("sort_dir", "ASC") or "ASC"
        export_fmt = q("export").lower()
        page = int(q("page", "1")) if q("page", "1").isdigit() else 1
        edit_id = q("edit")

        res = db.list_products(
            kw,
            cat_id,
            stock_status,
            sort_by,
            sort_dir,
            1 if export_fmt in ("csv", "xlsx") else page,
            5000 if export_fmt in ("csv", "xlsx") else 15,
        )
        if export_fmt in ("csv", "xlsx"):
            headers = ["Mã SP", "Tên sản phẩm", "Danh mục", "Phân loại con", "Nhà cung cấp", "Giá bán ($)", "Giá vốn ($)", "Tồn kho", "Trạng thái tồn", "Đã bán", "Tổng doanh thu ($)"]
            rows = [
                [
                    p["ProductID"], p["ProductName"], p["CategoryName"], p["SubCategoryName"],
                    p["SupplierName"], p["UnitPrice"], p["UnitCost"], p["UnitsInStock"],
                    p["TrangThaiTon"], p["DaBan"], p["TongDoanhThu"],
                ]
                for p in res["rows"]
            ]
            return self._send_export(export_fmt, "DanhSach_SanPham_TonKho", "Sản phẩm & Tồn kho (vw_SanPhamVaTonKho)", headers, rows)
        lookups = db.get_lookups()
        edit_item = None
        if edit_id:
            edit_item = next((p for p in res["rows"] if p["ProductID"] == edit_id), None)
            if not edit_item:
                all_p = db.list_products(keyword=edit_id, page=1, page_size=5)
                edit_item = next((p for p in all_p["rows"] if p["ProductID"] == edit_id), None)

        total_pages = max(1, (res["total"] + res["page_size"] - 1) // res["page_size"])
        return self._send_html(
            "products.html",
            products=res["rows"],
            total=res["total"],
            page=res["page"],
            total_pages=total_pages,
            lookups=lookups,
            edit_item=edit_item,
            filters={
                "q": kw,
                "category_id": cat_id,
                "stock_status": stock_status or "",
                "sort_by": sort_by,
                "sort_dir": sort_dir,
            },
        )

    def _post_product_create(self, form: dict[str, list[str]]) -> None:
        try:
            db.create_product(
                {
                    "ProductID": self._fval(form, "product_id"),
                    "ProductName": self._fval(form, "product_name"),
                    "SubCategoryID": self._fval(form, "subcategory_id"),
                    "SupplierID": self._fval(form, "supplier_id"),
                    "UnitPrice": self._fval(form, "unit_price"),
                    "UnitCost": self._fval(form, "unit_cost"),
                    "UnitsInStock": self._fval(form, "units_in_stock"),
                }
            )
            return self._redirect("/products", ("success", f"Đã thêm sản phẩm mới {self._fval(form, 'product_id').strip().upper()}."))
        except db.BusinessError as exc:
            return self._redirect("/products", ("danger", str(exc)))

    def _post_product_update(self, product_id: str, form: dict[str, list[str]]) -> None:
        try:
            db.update_product(
                product_id,
                {
                    "ProductName": self._fval(form, "product_name"),
                    "SubCategoryID": self._fval(form, "subcategory_id"),
                    "SupplierID": self._fval(form, "supplier_id"),
                    "UnitPrice": self._fval(form, "unit_price"),
                    "UnitCost": self._fval(form, "unit_cost"),
                    "UnitsInStock": self._fval(form, "units_in_stock"),
                },
            )
            return self._redirect("/products", ("success", f"Đã cập nhật sản phẩm {product_id}."))
        except db.BusinessError as exc:
            return self._redirect(f"/products?edit={urllib.parse.quote(product_id)}", ("danger", str(exc)))

    def _post_product_delete(self, product_id: str) -> None:
        try:
            db.delete_product(product_id)
            return self._redirect("/products", ("success", f"Đã xóa sản phẩm {product_id}."))
        except db.BusinessError as exc:
            return self._redirect("/products", ("danger", str(exc)))

    # -----------------------------------------------------------------
    # Customers CRUD
    # -----------------------------------------------------------------
    def _get_customers(self, qs: dict[str, list[str]]) -> None:
        kw = (qs.get("q", [""])[0] or "").strip()
        seg_s = (qs.get("segment_id", [""])[0] or "").strip()
        seg_id = int(seg_s) if seg_s.isdigit() else None
        export_fmt = (qs.get("export", [""])[0] or "").strip().lower()
        page = int(qs.get("page", ["1"])[0]) if (qs.get("page", ["1"])[0]).isdigit() else 1
        edit_id = (qs.get("edit", [""])[0] or "").strip()

        res = db.list_customers(
            kw,
            seg_id,
            1 if export_fmt in ("csv", "xlsx") else page,
            5000 if export_fmt in ("csv", "xlsx") else 15,
        )
        if export_fmt in ("csv", "xlsx"):
            headers = ["Mã KH", "Tên khách hàng", "Phân khúc", "Email", "Điện thoại", "Số đơn hợp lệ", "Tổng chi tiêu ($)"]
            rows = [
                [c["CustomerID"], c["CustomerName"], c["SegmentName"], c["Email"], c["Phone"] or "", c["SoDon"], c["TongChiTieu"]]
                for c in res["rows"]
            ]
            return self._send_export(export_fmt, "DanhSach_KhachHang", "Danh sách Khách hàng (Customers)", headers, rows)
        lookups = db.get_lookups()
        edit_item = None
        if edit_id:
            all_c = db.list_customers(keyword=edit_id, page=1, page_size=10)
            edit_item = next((c for c in all_c["rows"] if c["CustomerID"] == edit_id), None)

        total_pages = max(1, (res["total"] + res["page_size"] - 1) // res["page_size"])
        return self._send_html(
            "customers.html",
            customers=res["rows"],
            total=res["total"],
            page=res["page"],
            total_pages=total_pages,
            lookups=lookups,
            edit_item=edit_item,
            filters={"q": kw, "segment_id": seg_id},
        )

    def _post_customer_create(self, form: dict[str, list[str]]) -> None:
        try:
            cid = db.create_customer(
                {
                    "CustomerName": self._fval(form, "customer_name"),
                    "SegmentID": self._fval(form, "segment_id"),
                    "Email": self._fval(form, "email"),
                    "Phone": self._fval(form, "phone"),
                }
            )
            return self._redirect("/customers", ("success", f"Đã thêm khách hàng {cid}."))
        except db.BusinessError as exc:
            return self._redirect("/customers", ("danger", str(exc)))

    def _post_customer_update(self, customer_id: str, form: dict[str, list[str]]) -> None:
        try:
            db.update_customer(
                customer_id,
                {
                    "CustomerName": self._fval(form, "customer_name"),
                    "SegmentID": self._fval(form, "segment_id"),
                    "Email": self._fval(form, "email"),
                    "Phone": self._fval(form, "phone"),
                },
            )
            return self._redirect("/customers", ("success", f"Đã cập nhật khách hàng {customer_id}."))
        except db.BusinessError as exc:
            return self._redirect(f"/customers?edit={urllib.parse.quote(customer_id)}", ("danger", str(exc)))

    def _post_customer_delete(self, customer_id: str) -> None:
        try:
            db.delete_customer(customer_id)
            return self._redirect("/customers", ("success", f"Đã xóa khách hàng {customer_id}."))
        except db.BusinessError as exc:
            return self._redirect("/customers", ("danger", str(exc)))

    # -----------------------------------------------------------------
    # Suppliers CRUD
    # -----------------------------------------------------------------
    def _get_suppliers(self, qs: dict[str, list[str]]) -> None:
        suppliers = db.list_suppliers()
        export_fmt = (qs.get("export", [""])[0] or "").strip().lower()
        if export_fmt in ("csv", "xlsx"):
            headers = ["Mã NCC", "Tên nhà cung cấp", "Email", "Điện thoại", "Số mặt hàng", "Tổng tồn kho"]
            rows = [
                [s["SupplierID"], s["SupplierName"], s["Email"], s["Phone"] or "", s["SoSanPham"], s["TongTonKho"]]
                for s in suppliers
            ]
            return self._send_export(export_fmt, "DanhSach_NhaCungCap", "Danh sách Nhà cung cấp (Suppliers)", headers, rows)
        edit_s = (qs.get("edit", [""])[0] or "").strip()
        edit_item = next((s for s in suppliers if str(s["SupplierID"]) == edit_s), None) if edit_s else None
        return self._send_html("suppliers.html", suppliers=suppliers, edit_item=edit_item)

    def _post_supplier_create(self, form: dict[str, list[str]]) -> None:
        try:
            db.create_supplier(
                {
                    "SupplierName": self._fval(form, "supplier_name"),
                    "Email": self._fval(form, "email"),
                    "Phone": self._fval(form, "phone"),
                }
            )
            return self._redirect("/suppliers", ("success", "Đã thêm nhà cung cấp mới."))
        except db.BusinessError as exc:
            return self._redirect("/suppliers", ("danger", str(exc)))

    def _post_supplier_update(self, supplier_id: int, form: dict[str, list[str]]) -> None:
        try:
            db.update_supplier(
                supplier_id,
                {
                    "SupplierName": self._fval(form, "supplier_name"),
                    "Email": self._fval(form, "email"),
                    "Phone": self._fval(form, "phone"),
                },
            )
            return self._redirect("/suppliers", ("success", "Đã cập nhật nhà cung cấp."))
        except db.BusinessError as exc:
            return self._redirect(f"/suppliers?edit={supplier_id}", ("danger", str(exc)))

    def _post_supplier_delete(self, supplier_id: int) -> None:
        try:
            db.delete_supplier(supplier_id)
            return self._redirect("/suppliers", ("success", "Đã xóa nhà cung cấp."))
        except db.BusinessError as exc:
            return self._redirect("/suppliers", ("danger", str(exc)))

    # -----------------------------------------------------------------
    # SQL Queries Explorer (04_queries.sql)
    # -----------------------------------------------------------------
    def _get_queries(self, qs: dict[str, list[str]]) -> None:
        selected_id = (qs.get("id", ["Q1"])[0] or "Q1").upper()
        fmt = (qs.get("export", [""])[0] or "").lower()
        try:
            result = db.run_catalog_query(selected_id)
        except db.BusinessError:
            selected_id = "Q1"
            result = db.run_catalog_query("Q1")

        if fmt == "csv":
            return self._send_bytes(export_csv(result["columns"], result["rows"]), "text/csv; charset=utf-8", f"{selected_id}.csv")
        if fmt == "xlsx":
            return self._send_bytes(
                export_xlsx(f"{selected_id} - {result['query']['title']}", result["columns"], result["rows"]),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"{selected_id}.xlsx",
            )

        return self._send_html("queries.html", catalog=QUERIES_CATALOG, selected_id=selected_id, result=result)

    # -----------------------------------------------------------------
    # Reports & Export (section 3.4)
    # -----------------------------------------------------------------
    def _parse_report_filters(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        def q(k: str, d: str = "") -> str:
            return (qs.get(k, [d])[0] or "").strip()

        return {
            "tu_ngay": q("tu_ngay") or None,
            "den_ngay": q("den_ngay") or None,
            "kieu_ky": (q("kieu_ky", "QUARTER") or "QUARTER").upper(),
            "category_id": int(q("category_id")) if q("category_id").isdigit() else None,
            "segment_id": int(q("segment_id")) if q("segment_id").isdigit() else None,
            "top": int(q("top", "10")) if q("top", "10").isdigit() else 10,
            "sap_xep_theo": q("sap_xep_theo", "DOANHTHU") or "DOANHTHU",
        }

    def _get_reports(self, qs: dict[str, list[str]]) -> None:
        f = self._parse_report_filters(qs)
        try:
            period_rows = db.report_revenue_by_period(f["tu_ngay"], f["den_ngay"], f["kieu_ky"], f["category_id"])
            top_products = db.report_top_products(f["tu_ngay"], f["den_ngay"], f["top"], f["category_id"], f["sap_xep_theo"])
            top_customers = db.report_top_customers(f["tu_ngay"], f["den_ngay"], f["top"], f["segment_id"])
            region_rows = db.report_region_breakdown(f["tu_ngay"], f["den_ngay"])
        except db.BusinessError as exc:
            return self._redirect("/reports", ("danger", str(exc)))
        lookups = db.get_lookups()
        return self._send_html(
            "reports.html",
            filters={
                "tu_ngay": f["tu_ngay"] or "",
                "den_ngay": f["den_ngay"] or "",
                "kieu_ky": f["kieu_ky"],
                "category_id": f["category_id"],
                "segment_id": f["segment_id"],
                "top": f["top"],
                "sap_xep_theo": f["sap_xep_theo"],
            },
            period_rows=period_rows,
            top_products=top_products,
            top_customers=top_customers,
            region_rows=region_rows,
            lookups=lookups,
        )

    def _get_reports_export(self, qs: dict[str, list[str]]) -> None:
        f = self._parse_report_filters(qs)
        kind = (qs.get("kind", ["period"])[0] or "period").lower()
        fmt = (qs.get("fmt", ["xlsx"])[0] or "xlsx").lower()
        try:
            if kind == "top_products":
                data = db.report_top_products(f["tu_ngay"], f["den_ngay"], f["top"], f["category_id"], f["sap_xep_theo"])
                title = f"Top {f['top']} Sản phẩm Bán chạy"
                headers = ["Mã SP", "Tên sản phẩm", "Danh mục", "Số lượng", "Doanh thu ($)", "Lợi nhuận ($)"]
                rows = [[r["ProductID"], r["ProductName"], r["CategoryName"], r["TongSoLuong"], r["TongDoanhThu"], r["TongLoiNhuan"]] for r in data]
            elif kind == "top_customers":
                data = db.report_top_customers(f["tu_ngay"], f["den_ngay"], f["top"], f["segment_id"])
                title = f"Top {f['top']} Khách hàng"
                headers = ["Mã KH", "Tên khách hàng", "Phân khúc", "Số đơn hàng", "Doanh thu ($)", "Lợi nhuận ($)"]
                rows = [[r["CustomerID"], r["CustomerName"], r["SegmentName"], r["SoDonHang"], r["TongDoanhThu"], r["TongLoiNhuan"]] for r in data]
            elif kind == "regions":
                data = db.report_region_breakdown(f["tu_ngay"], f["den_ngay"])
                title = "Doanh thu theo Khu vực (Regions)"
                headers = ["Khu vực", "Số đơn hàng", "Doanh thu ($)", "Lợi nhuận ($)"]
                rows = [[r["RegionName"], r["SoDonHang"], r["TongDoanhThu"], r["TongLoiNhuan"]] for r in data]
            else:
                data = db.report_revenue_by_period(f["tu_ngay"], f["den_ngay"], f["kieu_ky"], f["category_id"])
                title = f"Báo cáo Doanh thu theo Kỳ ({f['kieu_ky']})"
                headers = ["Kỳ báo cáo", "Số đơn hàng", "Tổng số lượng", "Tổng doanh thu ($)", "Tổng lợi nhuận ($)"]
                rows = [[r["KyBaoCao"], r["SoDonHang"], r["TongSoLuong"], r["TongDoanhThu"], r["TongLoiNhuan"]] for r in data]
        except db.BusinessError as exc:
            return self._redirect("/reports", ("danger", str(exc)))

        return self._send_export(fmt, f"BaoCao_{kind}", title, headers, rows)

    # -----------------------------------------------------------------
    # Automated Test Suite (06_kiem_thu.sql) & Cloud Backup Download
    # -----------------------------------------------------------------
    def _get_tests(self, qs: dict[str, list[str]]) -> None:
        fmt = (qs.get("export", [""])[0] or "").strip().lower()
        suite = db.run_automated_tests()
        if fmt in ("csv", "xlsx"):
            headers = ["STT", "Mã Test", "Kết quả", "Nội dung kiểm thử", "Mong đợi", "Thực tế"]
            rows = [[r["stt"], r["code"], "PASS" if r["passed"] else "FAIL", r["title"], r["expected"], r["actual"]] for r in suite["rows"]]
            return self._send_export(fmt, "KetQua_KiemThu_06", "Kết quả Kiểm thử Tự động (06_kiem_thu.sql)", headers, rows)

        sql_path = db.SQL_DIR / "06_kiem_thu.sql"
        test_sql = sql_path.read_text(encoding="utf-8") if sql_path.exists() else ""
        return self._send_html("tests.html", suite=suite, test_sql=test_sql)

    def _get_backup_download(self, qs: dict[str, list[str]]) -> None:
        raw_name = (qs.get("filename", [""])[0] or "").strip()
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "", raw_name)
        target = db.BACKUP_DIR / safe_name
        if not safe_name or not target.exists():
            return self._redirect("/backup", ("danger", "Không tìm thấy file sao lưu để tải xuống!"))
        return self._send_bytes(target.read_bytes(), "application/octet-stream", safe_name)
