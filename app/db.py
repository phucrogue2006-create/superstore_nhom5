"""Dual-backend database layer (SQLite instant demo + SQL Server via pyodbc).

Mirrors 01_schema.sql, 02_seed_data.sql, 03_programmability.sql, 04_queries.sql,
and 05_backup_restore.sql faithfully.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

from app.auth import hash_password
from app.config import (
    BACKUP_DIR,
    DATA_DIR,
    DB_BACKEND,
    MSSQL_DATABASE,
    MSSQL_DRIVER,
    MSSQL_PASSWORD,
    MSSQL_SERVER,
    MSSQL_TRUSTED,
    MSSQL_USER,
    SQL_DIR,
    SQLITE_PATH,
)
from app.queries_catalog import QUERIES_CATALOG


class BusinessError(Exception):
    """Raised when a business rule, validation, or DB trigger check fails."""


SQLITE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS Regions (
    RegionID   INTEGER PRIMARY KEY AUTOINCREMENT,
    RegionName TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS States (
    StateID   INTEGER PRIMARY KEY AUTOINCREMENT,
    StateName TEXT NOT NULL UNIQUE,
    RegionID  INTEGER NOT NULL REFERENCES Regions(RegionID)
);

CREATE TABLE IF NOT EXISTS Cities (
    CityID   INTEGER PRIMARY KEY AUTOINCREMENT,
    CityName TEXT NOT NULL,
    StateID  INTEGER NOT NULL REFERENCES States(StateID),
    UNIQUE (CityName, StateID)
);

CREATE TABLE IF NOT EXISTS PostalCodes (
    PostalCode TEXT PRIMARY KEY CHECK (length(PostalCode) = 5 AND PostalCode GLOB '[0-9][0-9][0-9][0-9][0-9]'),
    CityID     INTEGER NOT NULL REFERENCES Cities(CityID)
);

CREATE TABLE IF NOT EXISTS Segments (
    SegmentID   INTEGER PRIMARY KEY AUTOINCREMENT,
    SegmentName TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS ShipModes (
    ShipModeID   INTEGER PRIMARY KEY AUTOINCREMENT,
    ShipModeName TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS Categories (
    CategoryID   INTEGER PRIMARY KEY AUTOINCREMENT,
    CategoryName TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS SubCategories (
    SubCategoryID   INTEGER PRIMARY KEY AUTOINCREMENT,
    CategoryID      INTEGER NOT NULL REFERENCES Categories(CategoryID),
    SubCategoryName TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS Suppliers (
    SupplierID   INTEGER PRIMARY KEY AUTOINCREMENT,
    SupplierName TEXT NOT NULL UNIQUE,
    Email        TEXT NOT NULL UNIQUE CHECK (Email LIKE '_%@_%._%'),
    Phone        TEXT NULL CHECK (Phone IS NULL OR Phone NOT GLOB '*[^0-9 +()-]*')
);

CREATE TABLE IF NOT EXISTS Products (
    ProductID     TEXT PRIMARY KEY,
    ProductName   TEXT NOT NULL,
    SubCategoryID INTEGER NOT NULL REFERENCES SubCategories(SubCategoryID),
    SupplierID    INTEGER NOT NULL REFERENCES Suppliers(SupplierID),
    UnitPrice     REAL NOT NULL CHECK (UnitPrice > 0),
    UnitCost      REAL NOT NULL CHECK (UnitCost > 0),
    UnitsInStock  INTEGER NOT NULL DEFAULT 0 CHECK (UnitsInStock >= 0),
    CHECK (UnitCost <= UnitPrice)
);

CREATE TABLE IF NOT EXISTS Customers (
    CustomerID   TEXT PRIMARY KEY,
    CustomerName TEXT NOT NULL,
    SegmentID    INTEGER NOT NULL REFERENCES Segments(SegmentID),
    Email        TEXT NOT NULL UNIQUE CHECK (Email LIKE '_%@_%._%'),
    Phone        TEXT NULL CHECK (Phone IS NULL OR Phone NOT GLOB '*[^0-9 +()-]*')
);

CREATE TABLE IF NOT EXISTS Orders (
    OrderID    TEXT PRIMARY KEY,
    CustomerID TEXT NOT NULL REFERENCES Customers(CustomerID),
    OrderDate  TEXT NOT NULL DEFAULT (date('now','localtime')),
    ShipDate   TEXT NULL,
    ShipModeID INTEGER NOT NULL REFERENCES ShipModes(ShipModeID),
    PostalCode TEXT NOT NULL REFERENCES PostalCodes(PostalCode),
    Status     TEXT NOT NULL DEFAULT 'Pending' CHECK (Status IN ('Pending','Shipped','Delivered','Cancelled')),
    CHECK (ShipDate IS NULL OR ShipDate >= OrderDate),
    CHECK (
        (Status = 'Pending' AND ShipDate IS NULL)
        OR (Status IN ('Shipped','Delivered') AND ShipDate IS NOT NULL)
        OR Status = 'Cancelled'
    )
);

CREATE TABLE IF NOT EXISTS OrderDetails (
    LineID         INTEGER PRIMARY KEY AUTOINCREMENT,
    OrderID        TEXT NOT NULL REFERENCES Orders(OrderID),
    ProductID      TEXT NOT NULL REFERENCES Products(ProductID),
    Quantity       INTEGER NOT NULL CHECK (Quantity > 0),
    UnitPrice      REAL NOT NULL CHECK (UnitPrice > 0),
    UnitCostAtSale REAL NOT NULL CHECK (UnitCostAtSale > 0),
    Discount       REAL NOT NULL DEFAULT 0 CHECK (Discount >= 0 AND Discount <= 1),
    Sales          REAL GENERATED ALWAYS AS (ROUND(Quantity * UnitPrice * (1.0 - Discount), 2)) STORED,
    Profit         REAL GENERATED ALWAYS AS (ROUND(Quantity * UnitPrice * (1.0 - Discount) - Quantity * UnitCostAtSale, 2)) STORED,
    UNIQUE (OrderID, ProductID)
);

CREATE TABLE IF NOT EXISTS Users (
    UserID       INTEGER PRIMARY KEY AUTOINCREMENT,
    Username     TEXT NOT NULL UNIQUE,
    PasswordHash TEXT NOT NULL,
    FullName     TEXT NULL,
    Role         TEXT NOT NULL DEFAULT 'Customer' CHECK (Role IN ('Admin','Staff','Customer')),
    CustomerID   TEXT NULL REFERENCES Customers(CustomerID),
    IsActive     INTEGER NOT NULL DEFAULT 1,
    CreatedAt    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    CHECK (
        (Role = 'Customer' AND CustomerID IS NOT NULL AND FullName IS NULL)
        OR (Role IN ('Admin','Staff') AND CustomerID IS NULL AND FullName IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS UX_Users_CustomerID ON Users(CustomerID) WHERE CustomerID IS NOT NULL;

CREATE TABLE IF NOT EXISTS AppSequences (
    SeqName TEXT PRIMARY KEY,
    NextVal INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS IX_Orders_Customer   ON Orders(CustomerID);
CREATE INDEX IF NOT EXISTS IX_Orders_OrderDate  ON Orders(OrderDate);
CREATE INDEX IF NOT EXISTS IX_Orders_Status     ON Orders(Status);
CREATE INDEX IF NOT EXISTS IX_Orders_PostalCode ON Orders(PostalCode);
CREATE INDEX IF NOT EXISTS IX_OD_Product        ON OrderDetails(ProductID);
CREATE INDEX IF NOT EXISTS IX_Products_SubCat   ON Products(SubCategoryID);
CREATE INDEX IF NOT EXISTS IX_Products_Supplier ON Products(SupplierID);
CREATE INDEX IF NOT EXISTS IX_Cities_State      ON Cities(StateID);
CREATE INDEX IF NOT EXISTS IX_PostalCodes_City  ON PostalCodes(CityID);
"""

SQLITE_VIEWS_SQL = """
CREATE VIEW IF NOT EXISTS vw_DonHang AS
SELECT
    o.OrderID,
    o.OrderDate,
    o.ShipDate,
    o.Status,
    o.CustomerID,
    c.CustomerName,
    sm.ShipModeID,
    sm.ShipModeName,
    o.PostalCode,
    ci.CityName,
    st.StateName,
    r.RegionID,
    r.RegionName,
    COALESCE(t.SoDong, 0) AS SoDong,
    ROUND(COALESCE(t.TongTien, 0), 2) AS TongTien
FROM Orders o
INNER JOIN Customers   c  ON o.CustomerID  = c.CustomerID
INNER JOIN ShipModes   sm ON o.ShipModeID  = sm.ShipModeID
INNER JOIN PostalCodes pc ON o.PostalCode  = pc.PostalCode
INNER JOIN Cities      ci ON pc.CityID     = ci.CityID
INNER JOIN States      st ON ci.StateID    = st.StateID
INNER JOIN Regions     r  ON st.RegionID   = r.RegionID
LEFT JOIN (
    SELECT OrderID, COUNT(*) AS SoDong, SUM(Sales) AS TongTien
    FROM OrderDetails
    GROUP BY OrderID
) t ON t.OrderID = o.OrderID;

CREATE VIEW IF NOT EXISTS vw_DoanhThuTheoThang AS
SELECT
    CAST(strftime('%Y', o.OrderDate) AS INTEGER) AS Nam,
    CAST(strftime('%m', o.OrderDate) AS INTEGER) AS Thang,
    COUNT(DISTINCT o.OrderID) AS SoDonHang,
    SUM(od.Quantity) AS TongSanPhamBan,
    ROUND(SUM(od.Sales), 2)  AS TongDoanhThu,
    ROUND(SUM(od.Profit), 2) AS TongLoiNhuan
FROM Orders o
INNER JOIN OrderDetails od ON o.OrderID = od.OrderID
WHERE o.Status <> 'Cancelled'
GROUP BY strftime('%Y', o.OrderDate), strftime('%m', o.OrderDate);

CREATE VIEW IF NOT EXISTS vw_DoanhThuTheoDanhMuc AS
SELECT
    r.RegionName,
    c.CategoryName,
    sc.SubCategoryName,
    COUNT(DISTINCT o.OrderID) AS SoDonHang,
    SUM(od.Quantity) AS TongSoLuong,
    ROUND(SUM(od.Sales), 2)  AS TongDoanhThu,
    ROUND(SUM(od.Profit), 2) AS TongLoiNhuan
FROM OrderDetails od
INNER JOIN Orders        o  ON od.OrderID      = o.OrderID
INNER JOIN PostalCodes   pc ON o.PostalCode    = pc.PostalCode
INNER JOIN Cities        ci ON pc.CityID       = ci.CityID
INNER JOIN States        st ON ci.StateID      = st.StateID
INNER JOIN Regions       r  ON st.RegionID     = r.RegionID
INNER JOIN Products      p  ON od.ProductID    = p.ProductID
INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
INNER JOIN Categories    c  ON sc.CategoryID   = c.CategoryID
WHERE o.Status <> 'Cancelled'
GROUP BY r.RegionName, c.CategoryName, sc.SubCategoryName;

CREATE VIEW IF NOT EXISTS vw_SanPhamVaTonKho AS
SELECT
    p.ProductID,
    p.ProductName,
    c.CategoryID,
    c.CategoryName,
    sc.SubCategoryName,
    s.SupplierName,
    p.UnitPrice,
    p.UnitCost,
    p.UnitsInStock,
    CASE
        WHEN p.UnitsInStock = 0  THEN 'Hết hàng'
        WHEN p.UnitsInStock < 50 THEN 'Sắp hết'
        ELSE 'Còn hàng'
    END AS TrangThaiTon,
    COALESCE(b.DaBan, 0) AS DaBan,
    ROUND(COALESCE(b.DoanhThu, 0), 2) AS TongDoanhThu
FROM Products p
INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
INNER JOIN Categories    c  ON sc.CategoryID   = c.CategoryID
INNER JOIN Suppliers     s  ON p.SupplierID    = s.SupplierID
LEFT JOIN (
    SELECT od.ProductID, SUM(od.Quantity) AS DaBan, SUM(od.Sales) AS DoanhThu
    FROM OrderDetails od
    INNER JOIN Orders o ON od.OrderID = o.OrderID
    WHERE o.Status <> 'Cancelled'
    GROUP BY od.ProductID
) b ON b.ProductID = p.ProductID;
"""

SQLITE_TRIGGERS_SQL = """
CREATE TRIGGER IF NOT EXISTS trg_TruTonKho_KhiDatHang
AFTER INSERT ON OrderDetails
BEGIN
    SELECT RAISE(ABORT, 'Chỉ được thêm sản phẩm vào đơn hàng đang chờ xử lý (Pending)!')
    WHERE EXISTS (SELECT 1 FROM Orders WHERE OrderID = NEW.OrderID AND Status <> 'Pending');

    SELECT RAISE(ABORT, 'Lỗi tồn kho: Số lượng đặt vượt quá số lượng còn trong kho!')
    WHERE EXISTS (SELECT 1 FROM Products WHERE ProductID = NEW.ProductID AND UnitsInStock < NEW.Quantity);

    UPDATE Products
    SET UnitsInStock = UnitsInStock - NEW.Quantity
    WHERE ProductID = NEW.ProductID;
END;

CREATE TRIGGER IF NOT EXISTS trg_HoanTonKho_KhiXoaChiTiet
AFTER DELETE ON OrderDetails
BEGIN
    SELECT RAISE(ABORT, 'Không được xóa chi tiết của đơn đã giao/đang giao/đã hủy. Hãy dùng chức năng hủy đơn!')
    WHERE EXISTS (SELECT 1 FROM Orders WHERE OrderID = OLD.OrderID AND Status <> 'Pending');

    UPDATE Products
    SET UnitsInStock = UnitsInStock + OLD.Quantity
    WHERE ProductID = OLD.ProductID;
END;

CREATE TRIGGER IF NOT EXISTS trg_DieuChinhTonKho_KhiSuaChiTiet
AFTER UPDATE ON OrderDetails
BEGIN
    SELECT RAISE(ABORT, 'Không được chuyển dòng chi tiết sang đơn hàng khác!')
    WHERE NEW.OrderID <> OLD.OrderID;

    SELECT RAISE(ABORT, 'Chỉ được sửa chi tiết của đơn hàng đang chờ xử lý (Pending)!')
    WHERE EXISTS (SELECT 1 FROM Orders WHERE OrderID = NEW.OrderID AND Status <> 'Pending');

    SELECT RAISE(ABORT, 'Lỗi tồn kho: Số lượng sau khi sửa vượt quá số lượng còn trong kho!')
    WHERE EXISTS (
        SELECT 1 FROM Products
        WHERE ProductID = NEW.ProductID
          AND (UnitsInStock + OLD.Quantity - NEW.Quantity) < 0
    );

    UPDATE Products
    SET UnitsInStock = UnitsInStock + OLD.Quantity
    WHERE ProductID = OLD.ProductID AND (NEW.ProductID <> OLD.ProductID OR NEW.Quantity <> OLD.Quantity);

    UPDATE Products
    SET UnitsInStock = UnitsInStock - NEW.Quantity
    WHERE ProductID = NEW.ProductID AND (NEW.ProductID <> OLD.ProductID OR NEW.Quantity <> OLD.Quantity);
END;

CREATE TRIGGER IF NOT EXISTS trg_KiemSoatTrangThaiDon
AFTER UPDATE OF Status ON Orders
BEGIN
    SELECT RAISE(ABORT, 'Chuyển trạng thái không hợp lệ! (Pending -> Shipped/Cancelled; Shipped -> Delivered/Cancelled)')
    WHERE NEW.Status <> OLD.Status
      AND NOT (
          (OLD.Status = 'Pending' AND NEW.Status IN ('Shipped', 'Cancelled'))
          OR (OLD.Status = 'Shipped' AND NEW.Status IN ('Delivered', 'Cancelled'))
      );

    UPDATE Products
    SET UnitsInStock = UnitsInStock + (
        SELECT COALESCE(SUM(od.Quantity), 0)
        FROM OrderDetails od
        WHERE od.OrderID = NEW.OrderID AND od.ProductID = Products.ProductID
    )
    WHERE OLD.Status <> 'Cancelled'
      AND NEW.Status = 'Cancelled'
      AND ProductID IN (SELECT ProductID FROM OrderDetails WHERE OrderID = NEW.OrderID);
END;
"""


def _convert_tsql_seed_to_sqlite(sql_text: str) -> str:
    """Convert 02_seed_data.sql T-SQL batches into pure SQLite script."""
    lines: list[str] = []
    for raw_line in sql_text.splitlines():
        stripped = raw_line.strip()
        upper = stripped.upper()
        if (
            upper.startswith("USE ")
            or upper == "GO"
            or upper.startswith("SET NOCOUNT")
            or upper.startswith("SET IDENTITY_INSERT")
            or upper.startswith("PRINT ")
        ):
            continue
        # Convert N'...' unicode string literals (not inside other identifiers) to '...'
        converted = re.sub(r"(?<![A-Za-z0-9_])N'", "'", raw_line)
        lines.append(converted)
    return "\n".join(lines)


def _get_sqlite_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(SQLITE_PATH), timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


def _get_mssql_conn():
    import pyodbc  # optional, only when DB_BACKEND=mssql

    from app.config import MSSQL_CONN_STR
    if MSSQL_CONN_STR:
        return pyodbc.connect(MSSQL_CONN_STR, autocommit=False)
    if MSSQL_TRUSTED in ("1", "true", "yes"):
        conn_str = (
            f"DRIVER={{{MSSQL_DRIVER}}};SERVER={MSSQL_SERVER};"
            f"DATABASE={MSSQL_DATABASE};Trusted_Connection=yes;TrustServerCertificate=yes;"
        )
    else:
        conn_str = (
            f"DRIVER={{{MSSQL_DRIVER}}};SERVER={MSSQL_SERVER};"
            f"DATABASE={MSSQL_DATABASE};UID={MSSQL_USER};PWD={MSSQL_PASSWORD};TrustServerCertificate=yes;"
        )
    return pyodbc.connect(conn_str, autocommit=False)


@contextmanager
def get_conn():
    if DB_BACKEND == "mssql":
        conn = _get_mssql_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        conn = _get_sqlite_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _rows_to_dicts(cursor, rows) -> list[dict[str, Any]]:
    if DB_BACKEND == "mssql":
        cols = [c[0] for c in cursor.description]
        return [dict(zip(cols, r)) for r in rows]
    return [dict(r) for r in rows]


def init_db() -> None:
    """Initialize SQLite database from schema + 02_seed_data.sql if not yet created."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if DB_BACKEND == "mssql":
        return

    need_seed = not SQLITE_PATH.exists() or SQLITE_PATH.stat().st_size == 0
    conn = _get_sqlite_conn()
    try:
        conn.executescript(SQLITE_SCHEMA_SQL)
        conn.executescript(SQLITE_VIEWS_SQL)

        if need_seed:
            seed_file = SQL_DIR / "02_seed_data.sql"
            if not seed_file.exists():
                raise RuntimeError(f"Seed file missing: {seed_file}")
            seed_sql = _convert_tsql_seed_to_sqlite(seed_file.read_text(encoding="utf-8"))
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.executescript(seed_sql)
            conn.execute("PRAGMA foreign_keys = ON;")

            conn.execute(
                "INSERT OR IGNORE INTO AppSequences(SeqName, NextVal) VALUES ('seq_WebOrderNo', 100001), ('seq_CustomerNo', 30001)"
            )

        conn.executescript(SQLITE_TRIGGERS_SQL)
        conn.commit()
    finally:
        conn.close()


def _next_seq(conn: sqlite3.Connection, seq_name: str) -> int:
    row = conn.execute("SELECT NextVal FROM AppSequences WHERE SeqName = ?", (seq_name,)).fetchone()
    if not row:
        start = 100001 if seq_name == "seq_WebOrderNo" else 30001
        conn.execute("INSERT INTO AppSequences(SeqName, NextVal) VALUES (?, ?)", (seq_name, start + 1))
        return start
    val = int(row[0])
    conn.execute("UPDATE AppSequences SET NextVal = ? WHERE SeqName = ?", (val + 1, seq_name))
    return val


def validate_date_str(val: Optional[str], field_label: str = "Ngày") -> Optional[str]:
    val = (val or "").strip()
    if not val:
        return None
    try:
        return dt.date.fromisoformat(val).isoformat()
    except ValueError as exc:
        raise BusinessError(f"{field_label} '{val}' không đúng định dạng YYYY-MM-DD!") from exc


def validate_date_range(tu_ngay: Optional[str], den_ngay: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    d1 = validate_date_str(tu_ngay, "Từ ngày")
    d2 = validate_date_str(den_ngay, "Đến ngày")
    if d1 and d2 and d1 > d2:
        raise BusinessError("Khoảng ngày không hợp lệ: 'Từ ngày' không được lớn hơn 'Đến ngày'!")
    return d1, d2


# =====================================================================
# AUTHENTICATION & REGISTRATION
# =====================================================================

_DEMO_FALLBACK_ACCOUNTS = {
    "demo_admin": {
        "UserID": 9001,
        "Username": "demo_admin",
        "PasswordHash": hash_password("Admin@123"),
        "Role": "Admin",
        "IsActive": 1,
        "CustomerID": None,
        "TenHienThi": "Nguyễn Thanh Lâm (Admin Demo)",
    },
    "demo_staff": {
        "UserID": 9002,
        "Username": "demo_staff",
        "PasswordHash": hash_password("Staff@123"),
        "Role": "Staff",
        "IsActive": 1,
        "CustomerID": None,
        "TenHienThi": "Trần Minh Quản (Staff Demo)",
    },
}


def get_login_account(username: str) -> Optional[dict[str, Any]]:
    uname = (username or "").strip()
    if uname.lower() in _DEMO_FALLBACK_ACCOUNTS:
        return dict(_DEMO_FALLBACK_ACCOUNTS[uname.lower()])
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute("EXEC sp_LayTaiKhoanDangNhap ?", (uname,))
            rows = _rows_to_dicts(cur, cur.fetchall())
            return rows[0] if rows else None
        row = conn.execute(
            """
            SELECT u.UserID, u.Username, u.PasswordHash, u.Role, u.IsActive, u.CustomerID,
                   COALESCE(u.FullName, c.CustomerName) AS TenHienThi
            FROM Users u
            LEFT JOIN Customers c ON u.CustomerID = c.CustomerID
            WHERE lower(u.Username) = lower(?)
            """,
            (uname,),
        ).fetchone()
        return dict(row) if row else None


def register_customer(name: str, segment_id: int, email: str, phone: Optional[str], password_hash: str) -> str:
    name = (name or "").strip()
    email = (email or "").strip()
    phone = (phone or "").strip() or None

    if not name:
        raise BusinessError("Họ tên không được để trống!")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise BusinessError("Email không hợp lệ!")
    if phone and not re.match(r"^[0-9 +()-]+$", phone):
        raise BusinessError("Số điện thoại chỉ được chứa số, khoảng trắng và + ( ) -")
    if not password_hash:
        raise BusinessError("Thiếu mật khẩu!")

    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute(
                """
                DECLARE @CID VARCHAR(10);
                EXEC sp_DangKyKhachHang ?, ?, ?, ?, ?, @CustomerID = @CID OUTPUT;
                SELECT @CID AS CustomerID;
                """,
                (name, segment_id, email, phone, password_hash),
            )
            return cur.fetchone()[0]

        seg = conn.execute("SELECT 1 FROM Segments WHERE SegmentID = ?", (segment_id,)).fetchone()
        if not seg:
            raise BusinessError("Phân khúc khách hàng không tồn tại!")
        dup = conn.execute(
            "SELECT 1 FROM Customers WHERE lower(Email) = lower(?) UNION ALL SELECT 1 FROM Users WHERE lower(Username) = lower(?)",
            (email, email),
        ).fetchone()
        if dup:
            raise BusinessError("Email này đã được đăng ký!")

        seq = _next_seq(conn, "seq_CustomerNo")
        cid = f"KH-{seq}"
        conn.execute(
            "INSERT INTO Customers (CustomerID, CustomerName, SegmentID, Email, Phone) VALUES (?, ?, ?, ?, ?)",
            (cid, name, segment_id, email, phone),
        )
        conn.execute(
            "INSERT INTO Users (Username, PasswordHash, FullName, Role, CustomerID) VALUES (?, ?, NULL, 'Customer', ?)",
            (email, password_hash, cid),
        )
        return cid


# =====================================================================
# LOOKUPS & DASHBOARD
# =====================================================================

def get_lookups() -> dict[str, list[dict[str, Any]]]:
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            def fetch(sql):
                cur.execute(sql)
                return _rows_to_dicts(cur, cur.fetchall())
        else:
            def fetch(sql):
                return [dict(r) for r in conn.execute(sql).fetchall()]

        return {
            "regions": fetch("SELECT RegionID, RegionName FROM Regions ORDER BY RegionName"),
            "segments": fetch("SELECT SegmentID, SegmentName FROM Segments ORDER BY SegmentID"),
            "ship_modes": fetch("SELECT ShipModeID, ShipModeName FROM ShipModes ORDER BY ShipModeID"),
            "categories": fetch("SELECT CategoryID, CategoryName FROM Categories ORDER BY CategoryID"),
            "subcategories": fetch(
                """
                SELECT sc.SubCategoryID, sc.SubCategoryName, sc.CategoryID, c.CategoryName
                FROM SubCategories sc
                INNER JOIN Categories c ON sc.CategoryID = c.CategoryID
                ORDER BY c.CategoryName, sc.SubCategoryName
                """
            ),
            "suppliers": fetch("SELECT SupplierID, SupplierName, Email, Phone FROM Suppliers ORDER BY SupplierName"),
            "postal_codes": fetch(
                """
                SELECT pc.PostalCode, ci.CityName, st.StateName, r.RegionName
                FROM PostalCodes pc
                INNER JOIN Cities ci ON pc.CityID = ci.CityID
                INNER JOIN States st ON ci.StateID = st.StateID
                INNER JOIN Regions r ON st.RegionID = r.RegionID
                ORDER BY r.RegionName, st.StateName, ci.CityName, pc.PostalCode
                """
            ),
            "customers": fetch("SELECT CustomerID, CustomerName, Email FROM Customers ORDER BY CustomerName"),
            "products": fetch(
                """
                SELECT p.ProductID, p.ProductName, p.UnitPrice, p.UnitCost, p.UnitsInStock,
                       c.CategoryName, sc.SubCategoryName
                FROM Products p
                INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
                INNER JOIN Categories c ON sc.CategoryID = c.CategoryID
                ORDER BY p.ProductName
                """
            ),
        }


def get_dashboard_summary(customer_id: Optional[str] = None) -> dict[str, Any]:
    with get_conn() as conn:
        if customer_id:
            kpi = dict(
                conn.execute(
                    """
                    SELECT
                        COUNT(DISTINCT o.OrderID) AS TotalOrders,
                        SUM(CASE WHEN o.Status = 'Pending' THEN 1 ELSE 0 END) AS PendingOrders,
                        ROUND(COALESCE(SUM(CASE WHEN o.Status <> 'Cancelled' THEN od.Sales ELSE 0 END), 0), 2) AS TotalRevenue,
                        ROUND(COALESCE(SUM(CASE WHEN o.Status <> 'Cancelled' THEN od.Profit ELSE 0 END), 0), 2) AS TotalProfit
                    FROM Orders o
                    LEFT JOIN OrderDetails od ON o.OrderID = od.OrderID
                    WHERE o.CustomerID = ?
                    """,
                    (customer_id,),
                ).fetchone()
            )
            recent = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM vw_DonHang WHERE CustomerID = ? ORDER BY OrderDate DESC, OrderID DESC LIMIT 8",
                    (customer_id,),
                ).fetchall()
            ]
            return {"kpi": kpi, "recent_orders": recent, "monthly": [], "by_category": []}

        kpi = dict(
            conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM Orders WHERE Status <> 'Cancelled') AS TotalOrders,
                    (SELECT COUNT(*) FROM Orders WHERE Status = 'Pending') AS PendingOrders,
                    (SELECT ROUND(COALESCE(SUM(od.Sales), 0), 2)
                     FROM OrderDetails od INNER JOIN Orders o ON od.OrderID = o.OrderID
                     WHERE o.Status <> 'Cancelled') AS TotalRevenue,
                    (SELECT ROUND(COALESCE(SUM(od.Profit), 0), 2)
                     FROM OrderDetails od INNER JOIN Orders o ON od.OrderID = o.OrderID
                     WHERE o.Status <> 'Cancelled') AS TotalProfit,
                    (SELECT COUNT(*) FROM Customers) AS TotalCustomers,
                    (SELECT COUNT(*) FROM Products) AS TotalProducts,
                    (SELECT COUNT(*) FROM Products WHERE UnitsInStock = 0) AS OutOfStock,
                    (SELECT COUNT(*) FROM Products WHERE UnitsInStock > 0 AND UnitsInStock < 50) AS LowStock
                """
            ).fetchone()
        )
        monthly = [
            dict(r)
            for r in conn.execute(
                "SELECT Nam, Thang, SoDonHang, TongDoanhThu, TongLoiNhuan FROM vw_DoanhThuTheoThang ORDER BY Nam, Thang"
            ).fetchall()
        ]
        by_category = [
            dict(r)
            for r in conn.execute(
                """
                SELECT CategoryName,
                       ROUND(SUM(TongDoanhThu), 2) AS TongDoanhThu,
                       ROUND(SUM(TongLoiNhuan), 2) AS TongLoiNhuan
                FROM vw_DoanhThuTheoDanhMuc
                GROUP BY CategoryName
                ORDER BY TongDoanhThu DESC
                """
            ).fetchall()
        ]
        recent = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM vw_DonHang ORDER BY OrderDate DESC, OrderID DESC LIMIT 8"
            ).fetchall()
        ]
        return {"kpi": kpi, "monthly": monthly, "by_category": by_category, "recent_orders": recent}


# =====================================================================
# ORDERS (MASTER-DETAIL + SEARCH/FILTER/SORT/PAGINATION)
# =====================================================================

def search_orders(
    tu_khoa: Optional[str] = None,
    status: Optional[str] = None,
    region_id: Optional[int] = None,
    tu_ngay: Optional[str] = None,
    den_ngay: Optional[str] = None,
    category_id: Optional[int] = None,
    customer_id: Optional[str] = None,
    sap_xep_theo: str = "OrderDate",
    thu_tu: str = "DESC",
    trang: int = 1,
    so_dong: int = 10,
) -> dict[str, Any]:
    trang = max(1, int(trang or 1))
    so_dong = max(1, min(10000, int(so_dong or 10)))
    tu_ngay, den_ngay = validate_date_range(tu_ngay, den_ngay)
    allowed_sort = {"OrderDate": "v.OrderDate", "OrderID": "v.OrderID", "CustomerName": "v.CustomerName", "TongTien": "v.TongTien"}
    sort_col = allowed_sort.get(sap_xep_theo, "v.OrderDate")
    sort_dir = "ASC" if (thu_tu or "").upper() == "ASC" else "DESC"
    tu_khoa = (tu_khoa or "").strip() or None

    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute(
                "EXEC sp_TimKiemDonHang ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?",
                (tu_khoa, status or None, region_id, tu_ngay or None, den_ngay or None, category_id, customer_id, sap_xep_theo, sort_dir, trang, so_dong),
            )
            rows = _rows_to_dicts(cur, cur.fetchall())
            total = int(rows[0]["TongSoDong"]) if rows else 0
            return {"rows": rows, "total": total, "page": trang, "page_size": so_dong}

        where = ["1=1"]
        params: list[Any] = []
        if tu_khoa:
            where.append("(v.OrderID LIKE ? OR v.CustomerName LIKE ?)")
            params.extend([f"%{tu_khoa}%", f"%{tu_khoa}%"])
        if status:
            where.append("v.Status = ?")
            params.append(status)
        if region_id:
            where.append("v.RegionID = ?")
            params.append(int(region_id))
        if customer_id:
            where.append("v.CustomerID = ?")
            params.append(customer_id)
        if tu_ngay:
            where.append("v.OrderDate >= ?")
            params.append(tu_ngay)
        if den_ngay:
            where.append("v.OrderDate <= ?")
            params.append(den_ngay)
        if category_id:
            where.append(
                """EXISTS (
                    SELECT 1 FROM OrderDetails od
                    INNER JOIN Products p ON od.ProductID = p.ProductID
                    INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
                    WHERE od.OrderID = v.OrderID AND sc.CategoryID = ?
                )"""
            )
            params.append(int(category_id))

        where_sql = " AND ".join(where)
        sql = f"""
            SELECT v.*, COUNT(*) OVER () AS TongSoDong
            FROM vw_DonHang v
            WHERE {where_sql}
            ORDER BY {sort_col} {sort_dir}, v.OrderID ASC
            LIMIT ? OFFSET ?
        """
        rows = [dict(r) for r in conn.execute(sql, (*params, so_dong, (trang - 1) * so_dong)).fetchall()]
        total = int(rows[0]["TongSoDong"]) if rows else 0
        return {"rows": rows, "total": total, "page": trang, "page_size": so_dong}


def create_order(customer_id: str, ship_mode_id: int, postal_code: str, items: list[dict[str, Any]]) -> tuple[str, float]:
    if not items:
        raise BusinessError("Đơn hàng phải có ít nhất 1 sản phẩm!")
    seen = set()
    clean_items = []
    for it in items:
        pid = (it.get("ProductID") or "").strip()
        try:
            qty = int(it.get("Quantity") or 0)
            disc = float(it.get("Discount") or 0.0)
        except (TypeError, ValueError) as exc:
            raise BusinessError("Số lượng hoặc giảm giá không hợp lệ!") from exc
        if not pid or qty <= 0:
            raise BusinessError("Mỗi dòng phải chọn sản phẩm và có số lượng > 0!")
        if disc < 0 or disc > 1:
            raise BusinessError("Giảm giá phải nằm trong khoảng từ 0 đến 1 (0% – 100%)!")
        if pid in seen:
            raise BusinessError(f"Sản phẩm {pid} bị lặp lại nhiều lần trong cùng một đơn!")
        seen.add(pid)
        clean_items.append({"ProductID": pid, "Quantity": qty, "Discount": round(disc, 2)})

    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute(
                """
                DECLARE @OID VARCHAR(20);
                EXEC sp_TaoDonHang ?, ?, ?, ?, @OrderID = @OID OUTPUT;
                """,
                (customer_id, int(ship_mode_id), postal_code, json.dumps(clean_items)),
            )
            row = cur.fetchone()
            return row[0], float(row[1])

        if not conn.execute("SELECT 1 FROM Customers WHERE CustomerID = ?", (customer_id,)).fetchone():
            raise BusinessError("Khách hàng không tồn tại!")
        if not conn.execute("SELECT 1 FROM ShipModes WHERE ShipModeID = ?", (int(ship_mode_id),)).fetchone():
            raise BusinessError("Phương thức vận chuyển không hợp lệ!")
        if not conn.execute("SELECT 1 FROM PostalCodes WHERE PostalCode = ?", (postal_code,)).fetchone():
            raise BusinessError("Mã bưu chính không tồn tại!")

        seq = _next_seq(conn, "seq_WebOrderNo")
        order_id = f"WEB-{dt.date.today().year}-{seq}"
        today_s = dt.date.today().isoformat()

        conn.execute(
            "INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES (?, ?, ?, NULL, ?, ?, 'Pending')",
            (order_id, customer_id, today_s, int(ship_mode_id), postal_code),
        )
        for it in clean_items:
            prod = conn.execute(
                "SELECT ProductName, UnitPrice, UnitCost, UnitsInStock FROM Products WHERE ProductID = ?",
                (it["ProductID"],),
            ).fetchone()
            if not prod:
                raise BusinessError(f"Sản phẩm {it['ProductID']} không tồn tại!")
            if prod["UnitsInStock"] < it["Quantity"]:
                raise BusinessError(f"Sản phẩm '{prod['ProductName']}' chỉ còn {prod['UnitsInStock']} trong kho!")
            try:
                conn.execute(
                    "INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES (?, ?, ?, ?, ?, ?)",
                    (order_id, it["ProductID"], it["Quantity"], prod["UnitPrice"], prod["UnitCost"], it["Discount"]),
                )
            except sqlite3.IntegrityError as exc:
                raise BusinessError(str(exc)) from exc

        total_row = conn.execute("SELECT ROUND(COALESCE(SUM(Sales), 0), 2) FROM OrderDetails WHERE OrderID = ?", (order_id,)).fetchone()
        return order_id, float(total_row[0])


def get_invoice(order_id: str, customer_id: Optional[str] = None) -> dict[str, Any]:
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute("EXEC sp_InHoaDon ?, ?", (order_id, customer_id))
            master_rows = _rows_to_dicts(cur, cur.fetchall())
            cur.nextset()
            detail_rows = _rows_to_dicts(cur, cur.fetchall())
            if not master_rows:
                raise BusinessError("Không tìm thấy đơn hàng!")
            return {"master": master_rows[0], "details": detail_rows}

        master = conn.execute(
            """
            SELECT v.OrderID, v.OrderDate, v.ShipDate, v.Status, v.ShipModeID, v.ShipModeName,
                   c.CustomerID, c.CustomerName, c.Email, c.Phone,
                   v.CityName, v.StateName, v.PostalCode, v.RegionName,
                   v.SoDong, v.TongTien
            FROM vw_DonHang v
            INNER JOIN Customers c ON v.CustomerID = c.CustomerID
            WHERE v.OrderID = ?
            """,
            (order_id,),
        ).fetchone()
        if not master:
            raise BusinessError("Không tìm thấy đơn hàng!")
        if customer_id and master["CustomerID"] != customer_id:
            raise BusinessError("Bạn không có quyền xem hóa đơn này!")

        details = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ROW_NUMBER() OVER (ORDER BY od.LineID) AS STT,
                       od.LineID, od.ProductID, p.ProductName, p.UnitsInStock,
                       od.Quantity, od.UnitPrice, od.UnitCostAtSale, od.Discount,
                       od.Sales AS ThanhTien, od.Profit AS LoiNhuan
                FROM OrderDetails od
                INNER JOIN Products p ON od.ProductID = p.ProductID
                WHERE od.OrderID = ?
                ORDER BY od.LineID
                """,
                (order_id,),
            ).fetchall()
        ]
        return {"master": dict(master), "details": details}


def update_order_status(order_id: str, new_status: str, ship_date: Optional[str] = None) -> None:
    if new_status not in ("Pending", "Shipped", "Delivered", "Cancelled"):
        raise BusinessError("Trạng thái không hợp lệ!")
    ship_date = validate_date_str(ship_date, "Ngày giao hàng")
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute("EXEC sp_CapNhatTrangThaiDon ?, ?, ?", (order_id, new_status, ship_date or None))
            return

        row = conn.execute("SELECT OrderDate, ShipDate, Status FROM Orders WHERE OrderID = ?", (order_id,)).fetchone()
        if not row:
            raise BusinessError("Không tìm thấy đơn hàng!")
        old_status = row["Status"]
        if old_status == new_status:
            return
        # Pre-check matching updated sp_CapNhatTrangThaiDon in 03_programmability.sql (error 50103)
        valid_transition = (
            (old_status == "Pending" and new_status in ("Shipped", "Cancelled"))
            or (old_status == "Shipped" and new_status in ("Delivered", "Cancelled"))
        )
        if not valid_transition:
            raise BusinessError("Chuyển trạng thái không hợp lệ! (Pending → Shipped/Cancelled; Shipped → Delivered/Cancelled)")

        eff_ship_date = row["ShipDate"]
        if new_status in ("Shipped", "Delivered") and not eff_ship_date:
            eff_ship_date = ship_date or max(dt.date.today().isoformat(), row["OrderDate"])
        elif ship_date and new_status in ("Shipped", "Delivered"):
            eff_ship_date = ship_date
        if eff_ship_date and eff_ship_date < row["OrderDate"]:
            raise BusinessError(f"Ngày giao hàng ({eff_ship_date}) không được nhỏ hơn ngày đặt hàng ({row['OrderDate']})!")
        try:
            conn.execute("UPDATE Orders SET Status = ?, ShipDate = ? WHERE OrderID = ?", (new_status, eff_ship_date, order_id))
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def add_order_detail(order_id: str, product_id: str, quantity: int, discount: float = 0.0) -> None:
    if quantity <= 0:
        raise BusinessError("Số lượng phải lớn hơn 0!")
    if discount < 0 or discount > 1:
        raise BusinessError("Giảm giá phải nằm trong khoảng từ 0 đến 1!")
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            conn.cursor().execute("EXEC sp_ThemChiTietDonHang ?, ?, ?, ?", (order_id, product_id, quantity, discount))
            return
        prod = conn.execute("SELECT UnitPrice, UnitCost FROM Products WHERE ProductID = ?", (product_id,)).fetchone()
        if not prod:
            raise BusinessError("Không tìm thấy sản phẩm!")
        if conn.execute("SELECT 1 FROM OrderDetails WHERE OrderID = ? AND ProductID = ?", (order_id, product_id)).fetchone():
            raise BusinessError("Sản phẩm đã có trong đơn hàng. Hãy sửa số lượng thay vì thêm mới!")
        try:
            conn.execute(
                "INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES (?, ?, ?, ?, ?, ?)",
                (order_id, product_id, int(quantity), prod["UnitPrice"], prod["UnitCost"], round(float(discount), 2)),
            )
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def update_order_detail(line_id: int, order_id: str, quantity: int, discount: float) -> None:
    if quantity <= 0:
        raise BusinessError("Số lượng phải lớn hơn 0!")
    if discount < 0 or discount > 1:
        raise BusinessError("Giảm giá phải từ 0 đến 1!")
    with get_conn() as conn:
        try:
            cur = conn.execute(
                "UPDATE OrderDetails SET Quantity = ?, Discount = ? WHERE LineID = ? AND OrderID = ?",
                (int(quantity), round(float(discount), 2), int(line_id), order_id),
            )
            if cur.rowcount == 0:
                raise BusinessError("Không tìm thấy dòng chi tiết!")
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def delete_order_detail(line_id: int, order_id: str) -> None:
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM OrderDetails WHERE OrderID = ?", (order_id,)).fetchone()[0]
        if cnt <= 1:
            raise BusinessError("Đơn hàng phải giữ lại ít nhất 1 sản phẩm. Muốn xóa cả đơn hãy dùng nút Xóa đơn!")
        try:
            cur = conn.execute("DELETE FROM OrderDetails WHERE LineID = ? AND OrderID = ?", (int(line_id), order_id))
            if cur.rowcount == 0:
                raise BusinessError("Không tìm thấy dòng chi tiết!")
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def delete_order(order_id: str) -> None:
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            conn.cursor().execute("EXEC sp_XoaDonHang ?", (order_id,))
            return
        row = conn.execute("SELECT Status FROM Orders WHERE OrderID = ?", (order_id,)).fetchone()
        if not row:
            raise BusinessError("Không tìm thấy đơn hàng!")
        if row["Status"] != "Pending":
            raise BusinessError("Chỉ được xóa đơn đang chờ xử lý (Pending). Đơn khác hãy chuyển sang trạng thái Cancelled!")
        conn.execute("DELETE FROM OrderDetails WHERE OrderID = ?", (order_id,))
        conn.execute("DELETE FROM Orders WHERE OrderID = ?", (order_id,))


# =====================================================================
# PRODUCTS CRUD
# =====================================================================

def list_products(
    keyword: Optional[str] = None,
    category_id: Optional[int] = None,
    stock_status: Optional[str] = None,
    sort_by: str = "ProductName",
    sort_dir: str = "ASC",
    page: int = 1,
    page_size: int = 15,
) -> dict[str, Any]:
    page = max(1, int(page or 1))
    page_size = max(1, min(10000, int(page_size or 15)))
    allowed = {
        "ProductID": "v.ProductID",
        "ProductName": "v.ProductName",
        "UnitPrice": "v.UnitPrice",
        "UnitsInStock": "v.UnitsInStock",
        "DaBan": "v.DaBan",
        "TongDoanhThu": "v.TongDoanhThu",
    }
    col = allowed.get(sort_by, "v.ProductName")
    direction = "DESC" if (sort_dir or "").upper() == "DESC" else "ASC"
    kw = (keyword or "").strip() or None

    with get_conn() as conn:
        where = ["1=1"]
        params: list[Any] = []
        if kw:
            where.append("(v.ProductID LIKE ? OR v.ProductName LIKE ? OR v.SubCategoryName LIKE ?)")
            params.extend([f"%{kw}%", f"%{kw}%", f"%{kw}%"])
        if category_id:
            where.append("v.CategoryID = ?")
            params.append(int(category_id))
        if stock_status == "out":
            where.append("v.UnitsInStock = 0")
        elif stock_status == "low":
            where.append("v.UnitsInStock > 0 AND v.UnitsInStock < 50")
        elif stock_status == "ok":
            where.append("v.UnitsInStock >= 50")

        where_sql = " AND ".join(where)
        sql = f"""
            SELECT v.*, p.SubCategoryID, p.SupplierID, COUNT(*) OVER () AS TongSoDong
            FROM vw_SanPhamVaTonKho v
            INNER JOIN Products p ON p.ProductID = v.ProductID
            WHERE {where_sql}
            ORDER BY {col} {direction}, v.ProductID ASC
            LIMIT ? OFFSET ?
        """
        rows = [dict(r) for r in conn.execute(sql, (*params, page_size, (page - 1) * page_size)).fetchall()]
        total = int(rows[0]["TongSoDong"]) if rows else 0
        return {"rows": rows, "total": total, "page": page, "page_size": page_size}


def _validate_product_payload(data: dict[str, Any], require_id: bool) -> dict[str, Any]:
    pid = (data.get("ProductID") or "").strip().upper()
    name = (data.get("ProductName") or "").strip()
    if require_id and not pid:
        raise BusinessError("Mã sản phẩm không được để trống!")
    if not name:
        raise BusinessError("Tên sản phẩm không được để trống!")
    try:
        subcat_id = int(data.get("SubCategoryID") or 0)
        supplier_id = int(data.get("SupplierID") or 0)
        price = float(data.get("UnitPrice") or 0)
        cost = float(data.get("UnitCost") or 0)
        stock = int(data.get("UnitsInStock") if data.get("UnitsInStock") not in (None, "") else -1)
    except (TypeError, ValueError) as exc:
        raise BusinessError("Giá bán, giá vốn, tồn kho hoặc danh mục không đúng định dạng số!") from exc

    if subcat_id <= 0 or supplier_id <= 0:
        raise BusinessError("Vui lòng chọn phân loại và nhà cung cấp!")
    if price <= 0 or cost <= 0:
        raise BusinessError("Giá bán và giá vốn phải lớn hơn 0!")
    if cost > price:
        raise BusinessError("Giá vốn không được lớn hơn giá bán niêm yết (vi phạm CK_Products_CostPrice)!")
    if stock < 0:
        raise BusinessError("Tồn kho phải >= 0!")

    return {
        "ProductID": pid,
        "ProductName": name,
        "SubCategoryID": subcat_id,
        "SupplierID": supplier_id,
        "UnitPrice": round(price, 2),
        "UnitCost": round(cost, 2),
        "UnitsInStock": stock,
    }


def create_product(data: dict[str, Any]) -> None:
    clean = _validate_product_payload(data, require_id=True)
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM Products WHERE ProductID = ?", (clean["ProductID"],)).fetchone():
            raise BusinessError(f"Mã sản phẩm '{clean['ProductID']}' đã tồn tại!")
        try:
            conn.execute(
                "INSERT INTO Products (ProductID, ProductName, SubCategoryID, SupplierID, UnitPrice, UnitCost, UnitsInStock) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    clean["ProductID"],
                    clean["ProductName"],
                    clean["SubCategoryID"],
                    clean["SupplierID"],
                    clean["UnitPrice"],
                    clean["UnitCost"],
                    clean["UnitsInStock"],
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def update_product(product_id: str, data: dict[str, Any]) -> None:
    clean = _validate_product_payload(data, require_id=False)
    with get_conn() as conn:
        try:
            cur = conn.execute(
                """
                UPDATE Products
                SET ProductName = ?, SubCategoryID = ?, SupplierID = ?, UnitPrice = ?, UnitCost = ?, UnitsInStock = ?
                WHERE ProductID = ?
                """,
                (
                    clean["ProductName"],
                    clean["SubCategoryID"],
                    clean["SupplierID"],
                    clean["UnitPrice"],
                    clean["UnitCost"],
                    clean["UnitsInStock"],
                    product_id,
                ),
            )
            if cur.rowcount == 0:
                raise BusinessError("Không tìm thấy sản phẩm cần cập nhật!")
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def delete_product(product_id: str) -> None:
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM OrderDetails WHERE ProductID = ?", (product_id,)).fetchone():
            raise BusinessError("Không thể xóa sản phẩm đã có lịch sử trong đơn hàng (ràng buộc khóa ngoại FK_OD_Products)!")
        cur = conn.execute("DELETE FROM Products WHERE ProductID = ?", (product_id,))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy sản phẩm!")


# =====================================================================
# CUSTOMERS CRUD
# =====================================================================

def list_customers(keyword: Optional[str] = None, segment_id: Optional[int] = None, page: int = 1, page_size: int = 15) -> dict[str, Any]:
    page = max(1, int(page or 1))
    page_size = max(1, min(10000, int(page_size or 15)))
    kw = (keyword or "").strip() or None
    with get_conn() as conn:
        where = ["1=1"]
        params: list[Any] = []
        if kw:
            where.append("(c.CustomerID LIKE ? OR c.CustomerName LIKE ? OR c.Email LIKE ?)")
            params.extend([f"%{kw}%", f"%{kw}%", f"%{kw}%"])
        if segment_id:
            where.append("c.SegmentID = ?")
            params.append(int(segment_id))
        where_sql = " AND ".join(where)
        sql = f"""
            SELECT c.CustomerID, c.CustomerName, c.SegmentID, sg.SegmentName, c.Email, c.Phone,
                   COUNT(DISTINCT CASE WHEN o.Status <> 'Cancelled' THEN o.OrderID END) AS SoDon,
                   ROUND(COALESCE(SUM(CASE WHEN o.Status <> 'Cancelled' THEN od.Sales ELSE 0 END), 0), 2) AS TongChiTieu,
                   COUNT(*) OVER () AS TongSoDong
            FROM Customers c
            INNER JOIN Segments sg ON c.SegmentID = sg.SegmentID
            LEFT JOIN Orders o ON o.CustomerID = c.CustomerID
            LEFT JOIN OrderDetails od ON od.OrderID = o.OrderID
            WHERE {where_sql}
            GROUP BY c.CustomerID, c.CustomerName, c.SegmentID, sg.SegmentName, c.Email, c.Phone
            ORDER BY c.CustomerName ASC
            LIMIT ? OFFSET ?
        """
        rows = [dict(r) for r in conn.execute(sql, (*params, page_size, (page - 1) * page_size)).fetchall()]
        total = int(rows[0]["TongSoDong"]) if rows else 0
        return {"rows": rows, "total": total, "page": page, "page_size": page_size}


def _validate_customer_payload(data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("CustomerName") or "").strip()
    email = (data.get("Email") or "").strip()
    phone = (data.get("Phone") or "").strip() or None
    try:
        seg_id = int(data.get("SegmentID") or 0)
    except (TypeError, ValueError) as exc:
        raise BusinessError("Phân khúc khách hàng không hợp lệ!") from exc
    if not name:
        raise BusinessError("Tên khách hàng không được để trống!")
    if seg_id <= 0:
        raise BusinessError("Vui lòng chọn phân khúc khách hàng!")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise BusinessError("Email không đúng định dạng!")
    if phone and not re.match(r"^[0-9 +()-]+$", phone):
        raise BusinessError("Số điện thoại chỉ được chứa số, khoảng trắng và + ( ) -")
    return {"CustomerName": name, "SegmentID": seg_id, "Email": email, "Phone": phone}


def create_customer(data: dict[str, Any]) -> str:
    clean = _validate_customer_payload(data)
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM Customers WHERE lower(Email) = lower(?)", (clean["Email"],)).fetchone():
            raise BusinessError("Email này đã tồn tại trong danh sách khách hàng!")
        seq = _next_seq(conn, "seq_CustomerNo")
        cid = f"KH-{seq}"
        try:
            conn.execute(
                "INSERT INTO Customers (CustomerID, CustomerName, SegmentID, Email, Phone) VALUES (?, ?, ?, ?, ?)",
                (cid, clean["CustomerName"], clean["SegmentID"], clean["Email"], clean["Phone"]),
            )
            return cid
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def update_customer(customer_id: str, data: dict[str, Any]) -> None:
    clean = _validate_customer_payload(data)
    with get_conn() as conn:
        if conn.execute(
            "SELECT 1 FROM Customers WHERE lower(Email) = lower(?) AND CustomerID <> ?",
            (clean["Email"], customer_id),
        ).fetchone():
            raise BusinessError("Email này đã thuộc về khách hàng khác!")
        try:
            cur = conn.execute(
                "UPDATE Customers SET CustomerName = ?, SegmentID = ?, Email = ?, Phone = ? WHERE CustomerID = ?",
                (clean["CustomerName"], clean["SegmentID"], clean["Email"], clean["Phone"], customer_id),
            )
            if cur.rowcount == 0:
                raise BusinessError("Không tìm thấy khách hàng!")
        except sqlite3.IntegrityError as exc:
            raise BusinessError(str(exc)) from exc


def delete_customer(customer_id: str) -> None:
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM Orders WHERE CustomerID = ?", (customer_id,)).fetchone():
            raise BusinessError("Không thể xóa khách hàng đã có đơn hàng (ràng buộc FK_Orders_Customers)!")
        if conn.execute("SELECT 1 FROM Users WHERE CustomerID = ?", (customer_id,)).fetchone():
            raise BusinessError("Không thể xóa khách hàng đang liên kết tài khoản đăng nhập!")
        cur = conn.execute("DELETE FROM Customers WHERE CustomerID = ?", (customer_id,))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy khách hàng!")


# =====================================================================
# SUPPLIERS CRUD
# =====================================================================

def list_suppliers() -> list[dict[str, Any]]:
    with get_conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.SupplierID, s.SupplierName, s.Email, s.Phone,
                       COUNT(p.ProductID) AS SoSanPham,
                       COALESCE(SUM(p.UnitsInStock), 0) AS TongTonKho
                FROM Suppliers s
                LEFT JOIN Products p ON p.SupplierID = s.SupplierID
                GROUP BY s.SupplierID, s.SupplierName, s.Email, s.Phone
                ORDER BY s.SupplierID DESC
                """
            ).fetchall()
        ]


def create_supplier(data: dict[str, Any]) -> None:
    name = (data.get("SupplierName") or "").strip()
    email = (data.get("Email") or "").strip()
    phone = (data.get("Phone") or "").strip() or None
    if not name:
        raise BusinessError("Tên nhà cung cấp không được để trống!")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise BusinessError("Email nhà cung cấp không hợp lệ!")
    if phone and not re.match(r"^[0-9 +()-]+$", phone):
        raise BusinessError("Số điện thoại không hợp lệ!")
    with get_conn() as conn:
        try:
            conn.execute("INSERT INTO Suppliers (SupplierName, Email, Phone) VALUES (?, ?, ?)", (name, email, phone))
        except sqlite3.IntegrityError as exc:
            raise BusinessError("Tên hoặc Email nhà cung cấp đã tồn tại!") from exc


def update_supplier(supplier_id: int, data: dict[str, Any]) -> None:
    name = (data.get("SupplierName") or "").strip()
    email = (data.get("Email") or "").strip()
    phone = (data.get("Phone") or "").strip() or None
    if not name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise BusinessError("Tên và Email hợp lệ là bắt buộc!")
    if phone and not re.match(r"^[0-9 +()-]+$", phone):
        raise BusinessError("Số điện thoại không hợp lệ!")
    with get_conn() as conn:
        try:
            cur = conn.execute(
                "UPDATE Suppliers SET SupplierName = ?, Email = ?, Phone = ? WHERE SupplierID = ?",
                (name, email, phone, int(supplier_id)),
            )
            if cur.rowcount == 0:
                raise BusinessError("Không tìm thấy nhà cung cấp!")
        except sqlite3.IntegrityError as exc:
            raise BusinessError("Tên hoặc Email đã trùng với nhà cung cấp khác!") from exc


def delete_supplier(supplier_id: int) -> None:
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM Products WHERE SupplierID = ?", (int(supplier_id),)).fetchone():
            raise BusinessError("Không thể xóa nhà cung cấp đang có sản phẩm (ràng buộc FK_Products_Suppliers)!")
        cur = conn.execute("DELETE FROM Suppliers WHERE SupplierID = ?", (int(supplier_id),))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy nhà cung cấp!")


# =====================================================================
# REPORTS & SQL QUERY RUNNER
# =====================================================================

def report_revenue_by_period(
    tu_ngay: Optional[str] = None,
    den_ngay: Optional[str] = None,
    kieu_ky: str = "MONTH",
    category_id: Optional[int] = None,
) -> list[dict[str, Any]]:
    kieu_ky = (kieu_ky or "MONTH").upper()
    if kieu_ky not in ("DAY", "MONTH", "QUARTER", "YEAR"):
        raise BusinessError("Kiểu kỳ phải là DAY, MONTH, QUARTER hoặc YEAR!")
    tu_ngay, den_ngay = validate_date_range(tu_ngay, den_ngay)
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute("EXEC sp_BaoCaoDoanhThuTheoKy ?, ?, ?, ?", (tu_ngay or None, den_ngay or None, kieu_ky, category_id))
            return _rows_to_dicts(cur, cur.fetchall())

        if kieu_ky == "DAY":
            period_expr = "o.OrderDate"
        elif kieu_ky == "MONTH":
            period_expr = "substr(o.OrderDate, 1, 7)"
        elif kieu_ky == "QUARTER":
            period_expr = "strftime('%Y', o.OrderDate) || '-Q' || ((CAST(strftime('%m', o.OrderDate) AS INTEGER) - 1) / 3 + 1)"
        else:
            period_expr = "strftime('%Y', o.OrderDate)"

        where = ["o.Status <> 'Cancelled'"]
        params: list[Any] = []
        if tu_ngay:
            where.append("o.OrderDate >= ?")
            params.append(tu_ngay)
        if den_ngay:
            where.append("o.OrderDate <= ?")
            params.append(den_ngay)
        if category_id:
            where.append("sc.CategoryID = ?")
            params.append(int(category_id))

        sql = f"""
            SELECT {period_expr} AS KyBaoCao,
                   COUNT(DISTINCT o.OrderID) AS SoDonHang,
                   SUM(od.Quantity) AS TongSoLuong,
                   ROUND(SUM(od.Sales), 2)  AS TongDoanhThu,
                   ROUND(SUM(od.Profit), 2) AS TongLoiNhuan
            FROM Orders o
            INNER JOIN OrderDetails od ON o.OrderID = od.OrderID
            INNER JOIN Products p ON od.ProductID = p.ProductID
            INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
            WHERE {' AND '.join(where)}
            GROUP BY KyBaoCao
            ORDER BY KyBaoCao
        """
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def report_top_products(
    tu_ngay: Optional[str] = None,
    den_ngay: Optional[str] = None,
    top: int = 10,
    category_id: Optional[int] = None,
    sap_xep_theo: str = "DOANHTHU",
) -> list[dict[str, Any]]:
    top = max(1, min(100, int(top or 10)))
    raw_sort = (sap_xep_theo or "DOANHTHU").upper()
    sap_xep_theo = raw_sort if raw_sort in ("DOANHTHU", "SOLUONG", "LOINHUAN") else "DOANHTHU"
    tu_ngay, den_ngay = validate_date_range(tu_ngay, den_ngay)
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            mssql_sort = "SOLUONG" if sap_xep_theo == "SOLUONG" else "DOANHTHU"
            cur.execute("EXEC sp_BaoCaoTopSanPham ?, ?, ?, ?, ?", (tu_ngay or None, den_ngay or None, top, category_id, mssql_sort))
            return _rows_to_dicts(cur, cur.fetchall())

        where = ["o.Status <> 'Cancelled'"]
        params: list[Any] = []
        if tu_ngay:
            where.append("o.OrderDate >= ?")
            params.append(tu_ngay)
        if den_ngay:
            where.append("o.OrderDate <= ?")
            params.append(den_ngay)
        if category_id:
            where.append("c.CategoryID = ?")
            params.append(int(category_id))

        if sap_xep_theo == "SOLUONG":
            order_col = "TongSoLuong DESC, TongDoanhThu DESC"
        elif sap_xep_theo == "LOINHUAN":
            order_col = "TongLoiNhuan DESC, TongDoanhThu DESC"
        else:
            order_col = "TongDoanhThu DESC"
        sql = f"""
            SELECT p.ProductID, p.ProductName, c.CategoryName,
                   SUM(od.Quantity) AS TongSoLuong,
                   ROUND(SUM(od.Sales), 2)  AS TongDoanhThu,
                   ROUND(SUM(od.Profit), 2) AS TongLoiNhuan
            FROM OrderDetails od
            INNER JOIN Orders o ON od.OrderID = o.OrderID
            INNER JOIN Products p ON od.ProductID = p.ProductID
            INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
            INNER JOIN Categories c ON sc.CategoryID = c.CategoryID
            WHERE {' AND '.join(where)}
            GROUP BY p.ProductID, p.ProductName, c.CategoryName
            ORDER BY {order_col}, p.ProductID ASC
            LIMIT ?
        """
        return [dict(r) for r in conn.execute(sql, (*params, top)).fetchall()]


def report_top_customers(
    tu_ngay: Optional[str] = None,
    den_ngay: Optional[str] = None,
    top: int = 10,
    segment_id: Optional[int] = None,
) -> list[dict[str, Any]]:
    top = max(1, min(100, int(top or 10)))
    with get_conn() as conn:
        if DB_BACKEND == "mssql":
            cur = conn.cursor()
            cur.execute("EXEC sp_BaoCaoTopKhachHang ?, ?, ?, ?", (tu_ngay or None, den_ngay or None, top, segment_id))
            return _rows_to_dicts(cur, cur.fetchall())

        where = ["o.Status <> 'Cancelled'"]
        params: list[Any] = []
        if tu_ngay:
            where.append("o.OrderDate >= ?")
            params.append(tu_ngay)
        if den_ngay:
            where.append("o.OrderDate <= ?")
            params.append(den_ngay)
        if segment_id:
            where.append("c.SegmentID = ?")
            params.append(int(segment_id))

        sql = f"""
            SELECT c.CustomerID, c.CustomerName, sg.SegmentName,
                   COUNT(DISTINCT o.OrderID) AS SoDonHang,
                   ROUND(SUM(od.Sales), 2)  AS TongDoanhThu,
                   ROUND(SUM(od.Profit), 2) AS TongLoiNhuan
            FROM Customers c
            INNER JOIN Segments sg ON c.SegmentID = sg.SegmentID
            INNER JOIN Orders o ON o.CustomerID = c.CustomerID
            INNER JOIN OrderDetails od ON od.OrderID = o.OrderID
            WHERE {' AND '.join(where)}
            GROUP BY c.CustomerID, c.CustomerName, sg.SegmentName
            ORDER BY TongDoanhThu DESC, c.CustomerID ASC
            LIMIT ?
        """
        return [dict(r) for r in conn.execute(sql, (*params, top)).fetchall()]


def report_region_breakdown(tu_ngay: Optional[str] = None, den_ngay: Optional[str] = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        where = ["o.Status <> 'Cancelled'"]
        params: list[Any] = []
        if tu_ngay:
            where.append("o.OrderDate >= ?")
            params.append(tu_ngay)
        if den_ngay:
            where.append("o.OrderDate <= ?")
            params.append(den_ngay)
        sql = f"""
            SELECT r.RegionName,
                   COUNT(DISTINCT o.OrderID) AS SoDonHang,
                   ROUND(SUM(od.Sales), 2) AS TongDoanhThu,
                   ROUND(SUM(od.Profit), 2) AS TongLoiNhuan
            FROM Orders o
            INNER JOIN OrderDetails od ON o.OrderID = od.OrderID
            INNER JOIN PostalCodes pc ON o.PostalCode = pc.PostalCode
            INNER JOIN Cities ci ON pc.CityID = ci.CityID
            INNER JOIN States st ON ci.StateID = st.StateID
            INNER JOIN Regions r ON st.RegionID = r.RegionID
            WHERE {' AND '.join(where)}
            GROUP BY r.RegionName
            ORDER BY TongDoanhThu DESC
        """
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def run_catalog_query(query_id: str) -> dict[str, Any]:
    item = next((q for q in QUERIES_CATALOG if q["id"] == query_id), None)
    if not item:
        raise BusinessError(f"Không tìm thấy truy vấn {query_id}!")
    sql_to_run = item["tsql"] if DB_BACKEND == "mssql" else item["sqlite"]
    t0 = time.perf_counter()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(sql_to_run)
        cols = [c[0] for c in cur.description] if cur.description else []
        rows = [list(r) for r in cur.fetchall()]
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {"query": item, "columns": cols, "rows": rows, "elapsed_ms": elapsed_ms}


# =====================================================================
# BACKUP & RESTORE (BONUS 3.5 / 05_backup_restore.sql)
# =====================================================================

def list_backups() -> list[dict[str, Any]]:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    files = []
    for p in sorted(BACKUP_DIR.glob("Superstore_Nhom5_*.db"), reverse=True):
        stat = p.stat()
        files.append(
            {
                "name": p.name,
                "size_kb": round(stat.st_size / 1024, 1),
                "modified": dt.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    return files


def create_backup() -> dict[str, Any]:
    if DB_BACKEND == "mssql":
        raise BusinessError("Khi chạy SQL Server, vui lòng thực thi file sql/05_backup_restore.sql trực tiếp trên SQL Server Agent/SSMS.")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"Superstore_Nhom5_{ts}.db"
    src = _get_sqlite_conn()
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return verify_backup(target.name)


def verify_backup(filename: str) -> dict[str, Any]:
    safe_name = os.path.basename(filename)
    path = BACKUP_DIR / safe_name
    if not path.exists():
        raise BusinessError("File sao lưu không tồn tại!")
    chk = sqlite3.connect(str(path))
    try:
        integrity = chk.execute("PRAGMA integrity_check").fetchone()[0]
        orders_cnt = chk.execute("SELECT COUNT(*) FROM Orders").fetchone()[0]
        details_cnt = chk.execute("SELECT COUNT(*) FROM OrderDetails").fetchone()[0]
        products_cnt = chk.execute("SELECT COUNT(*) FROM Products").fetchone()[0]
    finally:
        chk.close()
    if integrity != "ok":
        raise BusinessError(f"File sao lưu bị lỗi toàn vẹn: {integrity}")
    return {
        "name": safe_name,
        "integrity": integrity,
        "orders": orders_cnt,
        "order_details": details_cnt,
        "products": products_cnt,
    }


def restore_backup(filename: str) -> dict[str, Any]:
    if DB_BACKEND == "mssql":
        raise BusinessError("Khôi phục SQL Server vui lòng chạy RESTORE DATABASE trong 05_backup_restore.sql.")
    info = verify_backup(filename)
    src_path = BACKUP_DIR / info["name"]
    src = sqlite3.connect(str(src_path))
    dst = _get_sqlite_conn()
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return info


# =====================================================================
# CLOUD SYNC STATUS & AUTOMATED TEST SUITE (06_kiem_thu.sql)
# =====================================================================

def get_system_sync_info() -> dict[str, Any]:
    """Return live database metadata so multiple connected devices see real-time sync state."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM Orders")
        orders_cnt = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM OrderDetails")
        details_cnt = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM Products")
        products_cnt = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM Customers")
        customers_cnt = cur.fetchone()[0]
        cur.execute("SELECT OrderID, OrderDate, Status FROM Orders ORDER BY OrderDate DESC, OrderID DESC")
        latest = cur.fetchone()
    db_size_kb = round(SQLITE_PATH.stat().st_size / 1024, 1) if (DB_BACKEND == "sqlite" and SQLITE_PATH.exists()) else 0.0
    return {
        "backend": DB_BACKEND.upper(),
        "orders": orders_cnt,
        "order_details": details_cnt,
        "products": products_cnt,
        "customers": customers_cnt,
        "latest_order": latest[0] if latest else "-",
        "latest_status": latest[2] if latest else "-",
        "db_size_kb": db_size_kb,
        "server_time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def run_automated_tests() -> dict[str, Any]:
    """Execute non-destructive verification tests mirroring sql/06_kiem_thu.sql (T01..T24)."""
    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []

    def add(code: str, title: str, expected: str, actual: str) -> None:
        results.append(
            {
                "stt": len(results) + 1,
                "code": code,
                "title": title,
                "expected": expected,
                "actual": actual,
                "passed": str(expected) == str(actual),
            }
        )

    if DB_BACKEND == "mssql":
        # On SQL Server, run basic metadata & KPI checks non-destructively
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT CONCAT((SELECT COUNT(*) FROM Orders),'/',(SELECT COUNT(*) FROM OrderDetails),'/',"
                "(SELECT COUNT(*) FROM Products),'/',(SELECT COUNT(*) FROM Customers),'/',(SELECT COUNT(*) FROM Users))"
            )
            add("T01", "Số dòng Orders/OrderDetails/Products/Customers/Users", "780/1538/1072/150/9", str(cur.fetchone()[0]))
        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        passed = sum(1 for r in results if r["passed"])
        return {"rows": results, "total": len(results), "passed": passed, "failed": len(results) - passed, "elapsed_ms": elapsed}

    conn = _get_sqlite_conn()
    try:
        # T01: Table counts
        c_ord = conn.execute("SELECT COUNT(*) FROM Orders").fetchone()[0]
        c_od = conn.execute("SELECT COUNT(*) FROM OrderDetails").fetchone()[0]
        c_pr = conn.execute("SELECT COUNT(*) FROM Products").fetchone()[0]
        c_cu = conn.execute("SELECT COUNT(*) FROM Customers").fetchone()[0]
        c_us = conn.execute("SELECT COUNT(*) FROM Users").fetchone()[0]
        add(
            "T01",
            "Kiểm tra cấu trúc & dữ liệu gốc (Orders/OrderDetails/Products/Customers/Users >= chuẩn)",
            "PASS (>=780/1538/1072/150/9)",
            "PASS (>=780/1538/1072/150/9)"
            if (c_ord >= 780 and c_od >= 1538 and c_pr >= 1072 and c_cu >= 150 and c_us >= 9)
            else f"{c_ord}/{c_od}/{c_pr}/{c_cu}/{c_us}",
        )

        # T02: Views & Triggers count in SQLite mirror
        v_cnt = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='view'").fetchone()[0]
        tr_cnt = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger'").fetchone()[0]
        tb_cnt = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name <> 'AppSequences'").fetchone()[0]
        add("T02", "Số Bảng chuẩn 3NF / View báo cáo / Trigger nghiệp vụ", "14/4/4", f"{tb_cnt}/{v_cnt}/{tr_cnt}")

        p1, p2 = "FUR-BO-10000112", "OFF-PA-10000176"
        r1 = conn.execute("SELECT UnitsInStock, UnitPrice, UnitCost FROM Products WHERE ProductID=?", (p1,)).fetchone()
        r2 = conn.execute("SELECT UnitsInStock, UnitPrice, UnitCost FROM Products WHERE ProductID=?", (p2,)).fetchone()
        ton1, gia1, cost1 = r1["UnitsInStock"], r1["UnitPrice"], r1["UnitCost"]
        ton2, gia2, cost2 = r2["UnitsInStock"], r2["UnitPrice"], r2["UnitCost"]
        p_het = conn.execute("SELECT ProductID, UnitPrice, UnitCost FROM Products WHERE UnitsInStock = 0 ORDER BY ProductID LIMIT 1").fetchone()
        delivered_row = conn.execute("SELECT OrderID, CustomerID FROM Orders WHERE Status='Delivered' ORDER BY OrderID LIMIT 1").fetchone()
        delivered_oid = delivered_row["OrderID"]
        line_deliv = conn.execute("SELECT LineID FROM OrderDetails WHERE OrderID=? ORDER BY LineID LIMIT 1", (delivered_oid,)).fetchone()["LineID"]
        cust_other = conn.execute("SELECT CustomerID FROM Customers WHERE CustomerID <> ? ORDER BY CustomerID LIMIT 1", (delivered_row["CustomerID"],)).fetchone()["CustomerID"]

        # T03 - T05: Full order lifecycle inside SAVEPOINT
        conn.execute("SAVEPOINT sp_t03")
        try:
            test_oid = "WEB-TEST-999001"
            today_s = dt.date.today().isoformat()
            conn.execute(
                "INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES (?, 'EP-13915', ?, NULL, 4, '10035', 'Pending')",
                (test_oid, today_s),
            )
            conn.execute(
                "INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES (?, ?, 2, ?, ?, 0), (?, ?, 3, ?, ?, 0)",
                (test_oid, p1, gia1, cost1, test_oid, p2, gia2, cost2),
            )
            ton1b = conn.execute("SELECT UnitsInStock FROM Products WHERE ProductID=?", (p1,)).fetchone()[0]
            ton2b = conn.execute("SELECT UnitsInStock FROM Products WHERE ProductID=?", (p2,)).fetchone()[0]
            ord_st = conn.execute("SELECT Status, ShipDate FROM Orders WHERE OrderID=?", (test_oid,)).fetchone()
            tong_calc = conn.execute("SELECT ROUND(COALESCE(SUM(Sales),0), 2) FROM OrderDetails WHERE OrderID=?", (test_oid,)).fetchone()[0]
            tong_view = conn.execute("SELECT ROUND(TongTien, 2) FROM vw_DonHang WHERE OrderID=?", (test_oid,)).fetchone()[0]

            conn.execute("UPDATE OrderDetails SET Quantity = 1 WHERE OrderID=? AND ProductID=?", (test_oid, p1))
            ton1c = conn.execute("SELECT UnitsInStock FROM Products WHERE ProductID=?", (p1,)).fetchone()[0]

            conn.execute("UPDATE Orders SET Status='Shipped', ShipDate=? WHERE OrderID=?", (today_s, test_oid))
            st2 = conn.execute("SELECT Status, ShipDate FROM Orders WHERE OrderID=?", (test_oid,)).fetchone()
            conn.execute("UPDATE Orders SET Status='Cancelled' WHERE OrderID=?", (test_oid,))
            ton1d = conn.execute("SELECT UnitsInStock FROM Products WHERE ProductID=?", (p1,)).fetchone()[0]
            ton2d = conn.execute("SELECT UnitsInStock FROM Products WHERE ProductID=?", (p2,)).fetchone()[0]

            add("T03", "Chuỗi tạo đơn → sửa SL → Shipped → Cancelled không lỗi", "OK", "OK")
            add("T03a", "Đơn mới tạo: mã WEB-, trạng thái Pending, ShipDate = NULL", "WEB-|Pending|NULL", f"{test_oid[:4]}|{ord_st['Status']}|{ord_st['ShipDate'] or 'NULL'}")
            add("T03b", "Trigger 1: tồn kho giảm đúng số lượng đặt (2 và 3)", f"{ton1 - 2}/{ton2 - 3}", f"{ton1b}/{ton2b}")
            add("T03c", "Tổng tiền chi tiết = 2×giá P1 + 3×giá P2 khớp vw_DonHang", f"{round(2 * gia1 + 3 * gia2, 2):.2f}", f"{tong_view:.2f}" if tong_calc == tong_view else "MISMATCH")
            add("T04", "Trigger 3: sửa SL 2 → 1 thì tồn kho cộng lại 1", str(ton1 - 1), str(ton1c))
            add("T05a", "Chuyển sang Shipped ghi nhận ngày giao = hôm nay", f"Shipped|{today_s}", f"{st2['Status']}|{st2['ShipDate']}")
            add("T05b", "Trigger 4: hủy đơn (Cancelled) hoàn tồn kho về ban đầu", f"{ton1}/{ton2}", f"{ton1d}/{ton2d}")
        except Exception as exc:
            add("T03", "Chuỗi tạo đơn → sửa SL → Shipped → Cancelled", "OK", f"ERR: {exc}")
        finally:
            conn.execute("ROLLBACK TO SAVEPOINT sp_t03")
            conn.execute("RELEASE SAVEPOINT sp_t03")

        def expect_db_error(code: str, title: str, fn) -> None:
            conn.execute("SAVEPOINT sp_err")
            blocked = False
            try:
                fn()
            except (sqlite3.IntegrityError, BusinessError):
                blocked = True
            finally:
                conn.execute("ROLLBACK TO SAVEPOINT sp_err")
                conn.execute("RELEASE SAVEPOINT sp_err")
            add(code, title, "BLOCKED", "BLOCKED" if blocked else "ALLOWED (FAIL)")

        # T06 - T15: Negative business rule & trigger tests
        expect_db_error("T06", "Đơn Delivered không được quay về Pending", lambda: conn.execute("UPDATE Orders SET Status='Pending', ShipDate=NULL WHERE OrderID=?", (delivered_oid,)))
        expect_db_error("T07", "Đơn Delivered không được chuyển sang Cancelled", lambda: conn.execute("UPDATE Orders SET Status='Cancelled' WHERE OrderID=?", (delivered_oid,)))
        expect_db_error("T09", "Trigger 3 chặn sửa chi tiết đơn đã giao (Delivered)", lambda: conn.execute("UPDATE OrderDetails SET Quantity = Quantity + 1 WHERE LineID=?", (line_deliv,)))
        expect_db_error("T10", "Trigger 2 chặn xóa chi tiết đơn đã giao (Delivered)", lambda: conn.execute("DELETE FROM OrderDetails WHERE LineID=?", (line_deliv,)))

        def _t11():
            conn.execute("INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES ('WEB-T11', 'EP-13915', '2026-11-30', NULL, 4, '10035', 'Pending')")
            conn.execute("INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES ('WEB-T11', ?, 1, ?, ?, 0)", (p_het["ProductID"], p_het["UnitPrice"], p_het["UnitCost"]))

        expect_db_error("T11", f"Chặn đặt sản phẩm hết hàng ({p_het['ProductID']})", _t11)

        def _t12():
            conn.execute("INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES ('WEB-T12', 'EP-13915', '2026-11-30', NULL, 4, '10035', 'Pending')")
            conn.execute("INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES ('WEB-T12', ?, ?, ?, ?, 0)", (p1, ton1 + 5, gia1, cost1))

        expect_db_error("T12", "Trigger 1 chặn INSERT vượt tồn kho", _t12)

        def _t13():
            conn.execute("INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES ('WEB-T13', 'EP-13915', '2026-11-30', NULL, 4, '10035', 'Pending')")
            conn.execute("UPDATE Orders SET Status='Delivered', ShipDate='2026-11-30' WHERE OrderID='WEB-T13'")

        expect_db_error("T13", "Trigger 4 chặn nhảy cóc Pending → Delivered", _t13)
        expect_db_error("T14", "Trigger 1 chặn thêm sản phẩm vào đơn đã giao", lambda: conn.execute("INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES (?, ?, 1, ?, ?, 0)", (delivered_oid, p2, gia2, cost2)))

        # T16: Delete Pending order restores stock
        conn.execute("SAVEPOINT sp_t16")
        try:
            conn.execute("INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES ('WEB-T16', 'EP-13915', '2026-11-30', NULL, 4, '10035', 'Pending')")
            conn.execute("INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount) VALUES ('WEB-T16', ?, 5, ?, ?, 0)", (p1, gia1, cost1))
            conn.execute("DELETE FROM OrderDetails WHERE OrderID='WEB-T16'")
            conn.execute("DELETE FROM Orders WHERE OrderID='WEB-T16'")
            ton_after = conn.execute("SELECT UnitsInStock FROM Products WHERE ProductID=?", (p1,)).fetchone()[0]
            rem = conn.execute("SELECT COUNT(*) FROM Orders WHERE OrderID='WEB-T16'").fetchone()[0]
            add("T16", "Xóa đơn Pending: hoàn lại tồn kho & xóa sạch đơn", f"{ton1}|0", f"{ton_after}|{rem}")
        finally:
            conn.execute("ROLLBACK TO SAVEPOINT sp_t16")
            conn.execute("RELEASE SAVEPOINT sp_t16")

        # T17: Invoice RBAC check
        blocked_inv = False
        try:
            get_invoice(delivered_oid, customer_id=cust_other)
        except BusinessError:
            blocked_inv = True
        add("T17", "Phân quyền hóa đơn: khách hàng không xem được đơn của người khác", "BLOCKED", "BLOCKED" if blocked_inv else "ALLOWED")

        # T18 - T20: CHECK & UNIQUE constraints
        expect_db_error(
            "T18",
            "UNIQUE Email: chặn đăng ký trùng email khách hàng đã tồn tại",
            lambda: conn.execute("INSERT INTO Customers (CustomerID, CustomerName, SegmentID, Email, Phone) VALUES ('KH-99999', 'Dup Test', 1, 'emily.phan.13915@example.com', NULL)"),
        )
        expect_db_error(
            "T19",
            "CHECK CK_Products_CostPrice: chặn Giá vốn > Giá bán (10 < 20)",
            lambda: conn.execute("INSERT INTO Products (ProductID, ProductName, SubCategoryID, SupplierID, UnitPrice, UnitCost, UnitsInStock) VALUES ('TEST-0001', 'SP Thu', 1, 1, 10, 20, 5)"),
        )
        expect_db_error(
            "T20",
            "CHECK CK_Orders_StatusShipDate: đơn Pending không được có ShipDate",
            lambda: conn.execute("INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status) VALUES ('TEST-0001', 'EP-13915', '2026-01-01', '2026-01-02', 1, '10035', 'Pending')"),
        )

        # T22 & T23: KPI Consistency
        raw_rev = conn.execute("SELECT ROUND(SUM(od.Sales), 2) FROM OrderDetails od INNER JOIN Orders o ON o.OrderID=od.OrderID WHERE o.Status <> 'Cancelled'").fetchone()[0]
        vw_rev = conn.execute("SELECT ROUND(SUM(TongDoanhThu), 2) FROM vw_DoanhThuTheoThang").fetchone()[0]
        add("T22", "Nhất quán KPI: Tổng doanh thu bảng gốc == vw_DoanhThuTheoThang", f"{raw_rev:.2f}", f"{vw_rev:.2f}")

        mismatch_cnt = conn.execute(
            """
            SELECT COUNT(*) FROM vw_DonHang v
            WHERE ABS(v.TongTien - COALESCE((SELECT SUM(Sales) FROM OrderDetails od WHERE od.OrderID = v.OrderID), 0)) > 0.01
            """
        ).fetchone()[0]
        add("T23", "Tổng tiền từng đơn khớp tuyệt đối với vw_DonHang.TongTien (số đơn lệch = 0)", "0", str(mismatch_cnt))

        top5 = report_top_products(top=5, sap_xep_theo="SOLUONG")
        q_top1 = conn.execute(
            """
            SELECT p.ProductID FROM OrderDetails od
            INNER JOIN Orders o ON o.OrderID = od.OrderID
            INNER JOIN Products p ON p.ProductID = od.ProductID
            WHERE o.Status <> 'Cancelled'
            GROUP BY p.ProductID
            ORDER BY SUM(od.Quantity) DESC, SUM(od.Sales) DESC, p.ProductID ASC LIMIT 1
            """
        ).fetchone()[0]
        add("T24", "sp_BaoCaoTopSanPham (@Top=5, SOLUONG) khớp truy vấn gốc", f"5|{q_top1}", f"{len(top5)}|{top5[0]['ProductID'] if top5 else ''}")
    finally:
        conn.close()

    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    passed = sum(1 for r in results if r["passed"])
    return {
        "rows": results,
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "elapsed_ms": elapsed,
    }

