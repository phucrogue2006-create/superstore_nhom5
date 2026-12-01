/* =====================================================================
   03_programmability.sql : View, Function, Trigger, Stored Procedure
   Chay SAU 02_seed_data.sql.

   DINH NGHIA CHI SO DUNG CHUNG (KPI) CHO MOI VIEW / BAO CAO:
   - Doanh thu (TongDoanhThu) = SUM(OrderDetails.Sales) = SL x Don gia luc ban x (1 - Giam gia),
     CHI tinh don co Status <> 'Cancelled' (gom Pending, Shipped, Delivered). Don vi: USD.
   - Loi nhuan (TongLoiNhuan) = SUM(OrderDetails.Profit) = Doanh thu - SL x Gia von luc ban,
     cung bo loc tren.
   - Day la "gia tri don hang", chua phai doanh thu ke toan (chua xet thue, hoan tien).
   ===================================================================== */
USE Superstore_Nhom5;
GO

/* ============================================================
   1. VIEWS
   ============================================================ */

-- View 1: Don hang (header) kem dia chi day du va tong tien.
--   Tong tien duoc gop theo OrderID TRUOC khi JOIN de tranh nhan ban (fan-out).
CREATE OR ALTER VIEW vw_DonHang AS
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
    ISNULL(t.SoDong, 0)   AS SoDong,
    ISNULL(t.TongTien, 0) AS TongTien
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
GO

-- View 2: Doanh thu & loi nhuan theo Nam - Thang (khong tinh don huy)
CREATE OR ALTER VIEW vw_DoanhThuTheoThang AS
SELECT
    YEAR(o.OrderDate)  AS Nam,
    MONTH(o.OrderDate) AS Thang,
    COUNT(DISTINCT o.OrderID) AS SoDonHang,
    SUM(od.Quantity) AS TongSanPhamBan,
    CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS TongDoanhThu,
    CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS TongLoiNhuan
FROM Orders o
INNER JOIN OrderDetails od ON o.OrderID = od.OrderID
WHERE o.Status <> 'Cancelled'
GROUP BY YEAR(o.OrderDate), MONTH(o.OrderDate);
GO

-- View 3: Doanh thu theo Khu vuc & Danh muc (khong tinh don huy)
CREATE OR ALTER VIEW vw_DoanhThuTheoDanhMuc AS
SELECT
    r.RegionName,
    c.CategoryName,
    sc.SubCategoryName,
    COUNT(DISTINCT o.OrderID) AS SoDonHang,
    SUM(od.Quantity) AS TongSoLuong,
    CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS TongDoanhThu,
    CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS TongLoiNhuan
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
GO

-- View 4: San pham, nha cung cap, ton kho & so luong da ban (khong tinh don huy)
--   TrangThaiTon: 'Hết hàng' (= 0), 'Sắp hết' (< 50), 'Còn hàng' (>= 50)
--   Gop so luong ban theo ProductID truoc, roi LEFT JOIN de giu ca san pham chua ban.
CREATE OR ALTER VIEW vw_SanPhamVaTonKho AS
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
        WHEN p.UnitsInStock = 0  THEN N'Hết hàng'
        WHEN p.UnitsInStock < 50 THEN N'Sắp hết'
        ELSE N'Còn hàng'
    END AS TrangThaiTon,
    ISNULL(b.DaBan, 0) AS DaBan,
    CAST(ISNULL(b.DoanhThu, 0) AS DECIMAL(18,2)) AS TongDoanhThu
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
GO


/* ============================================================
   2. FUNCTION: tong gia tri mot don hang
   ============================================================ */
CREATE OR ALTER FUNCTION fn_TinhTongTienDonHang (@OrderID VARCHAR(20))
RETURNS DECIMAL(18,2)
AS
BEGIN
    DECLARE @TongTien DECIMAL(18,2);
    SELECT @TongTien = ISNULL(SUM(Sales), 0)
    FROM OrderDetails
    WHERE OrderID = @OrderID;
    RETURN @TongTien;
END;
GO


/* ============================================================
   3. TRIGGERS: ton kho + quy tac trang thai don
   Quy uoc:
   - Chi don dang 'Pending' moi duoc them / sua / xoa dong chi tiet.
   - Moi trigger gop so luong theo ProductID truoc khi cap nhat (1 lenh co the nhieu dong).
   - Loi nghiep vu dung THROW; XACT_ABORT ON lam giao dich bi huy toan bo.
   ============================================================ */

-- Trigger 1: Them dong chi tiet -> kiem tra don Pending, kiem tra & tru ton kho
CREATE OR ALTER TRIGGER trg_TruTonKho_KhiDatHang
ON OrderDetails
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF EXISTS (SELECT 1 FROM inserted i
               INNER JOIN Orders o ON o.OrderID = i.OrderID
               WHERE o.Status <> 'Pending')
        THROW 50100, N'Chỉ được thêm sản phẩm vào đơn hàng đang chờ xử lý (Pending)!', 1;

    DECLARE @Can TABLE (ProductID VARCHAR(20) PRIMARY KEY, SoLuong INT NOT NULL);
    INSERT INTO @Can (ProductID, SoLuong)
    SELECT ProductID, SUM(Quantity) FROM inserted GROUP BY ProductID;

    IF EXISTS (SELECT 1 FROM Products p
               INNER JOIN @Can c ON p.ProductID = c.ProductID
               WHERE p.UnitsInStock < c.SoLuong)
        THROW 50101, N'Lỗi tồn kho: Số lượng đặt vượt quá số lượng còn trong kho!', 1;

    UPDATE p
    SET p.UnitsInStock = p.UnitsInStock - c.SoLuong
    FROM Products p
    INNER JOIN @Can c ON p.ProductID = c.ProductID;
END;
GO

-- Trigger 2: Xoa dong chi tiet -> chi cho phep khi don Pending, hoan lai ton kho
CREATE OR ALTER TRIGGER trg_HoanTonKho_KhiXoaChiTiet
ON OrderDetails
AFTER DELETE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF EXISTS (SELECT 1 FROM deleted d
               INNER JOIN Orders o ON o.OrderID = d.OrderID
               WHERE o.Status <> 'Pending')
        THROW 50104, N'Không được xóa chi tiết của đơn đã giao/đang giao/đã hủy. Hãy dùng chức năng hủy đơn!', 1;

    UPDATE p
    SET p.UnitsInStock = p.UnitsInStock + d.SoLuong
    FROM Products p
    INNER JOIN (SELECT ProductID, SUM(Quantity) AS SoLuong
                FROM deleted GROUP BY ProductID) d
            ON p.ProductID = d.ProductID;
END;
GO

-- Trigger 3: Sua dong chi tiet -> chi khi don Pending; dieu chinh ton kho theo chenh lech
CREATE OR ALTER TRIGGER trg_DieuChinhTonKho_KhiSuaChiTiet
ON OrderDetails
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF UPDATE(OrderID)
        THROW 50105, N'Không được chuyển dòng chi tiết sang đơn hàng khác!', 1;

    IF EXISTS (SELECT 1 FROM inserted i
               INNER JOIN Orders o ON o.OrderID = i.OrderID
               WHERE o.Status <> 'Pending')
        THROW 50106, N'Chỉ được sửa chi tiết của đơn hàng đang chờ xử lý (Pending)!', 1;

    IF NOT (UPDATE(Quantity) OR UPDATE(ProductID)) RETURN;

    -- Chenh lech: so cu (deleted) cong lai, so moi (inserted) tru di
    DECLARE @ChenhLech TABLE (ProductID VARCHAR(20) PRIMARY KEY, Delta INT NOT NULL);
    INSERT INTO @ChenhLech (ProductID, Delta)
    SELECT ProductID, SUM(Delta)
    FROM (
        SELECT ProductID,  Quantity AS Delta FROM deleted
        UNION ALL
        SELECT ProductID, -Quantity AS Delta FROM inserted
    ) x
    GROUP BY ProductID
    HAVING SUM(Delta) <> 0;

    IF EXISTS (SELECT 1 FROM Products p
               INNER JOIN @ChenhLech c ON p.ProductID = c.ProductID
               WHERE p.UnitsInStock + c.Delta < 0)
        THROW 50102, N'Lỗi tồn kho: Số lượng sau khi sửa vượt quá số lượng còn trong kho!', 1;

    UPDATE p
    SET p.UnitsInStock = p.UnitsInStock + c.Delta
    FROM Products p
    INNER JOIN @ChenhLech c ON p.ProductID = c.ProductID;
END;
GO

-- Trigger 4: Doi trang thai don -> kiem tra chuyen trang thai hop le; huy don thi hoan ton kho
--   Hop le: Pending -> Shipped | Cancelled ; Shipped -> Delivered | Cancelled.
--   Delivered va Cancelled la trang thai cuoi, khong doi duoc nua.
CREATE OR ALTER TRIGGER trg_KiemSoatTrangThaiDon
ON Orders
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF NOT UPDATE(Status) RETURN;

    IF EXISTS (
        SELECT 1
        FROM inserted i
        INNER JOIN deleted d ON i.OrderID = d.OrderID
        WHERE i.Status <> d.Status
          AND NOT (   (d.Status = 'Pending' AND i.Status IN ('Shipped', 'Cancelled'))
                   OR (d.Status = 'Shipped' AND i.Status IN ('Delivered', 'Cancelled')))
    )
        THROW 50103, N'Chuyển trạng thái không hợp lệ! (Pending → Shipped/Cancelled; Shipped → Delivered/Cancelled)', 1;

    -- Don vua chuyen sang Cancelled: cong lai ton kho cac san pham trong don
    UPDATE p
    SET p.UnitsInStock = p.UnitsInStock + x.SoLuong
    FROM Products p
    INNER JOIN (
        SELECT od.ProductID, SUM(od.Quantity) AS SoLuong
        FROM inserted i
        INNER JOIN deleted d       ON i.OrderID = d.OrderID
        INNER JOIN OrderDetails od ON od.OrderID = i.OrderID
        WHERE d.Status <> 'Cancelled' AND i.Status = 'Cancelled'
        GROUP BY od.ProductID
    ) x ON p.ProductID = x.ProductID;
END;
GO


/* ============================================================
   4. STORED PROCEDURES - Tai khoan
   ============================================================ */

-- SP: Dang ky khach hang moi tren web (tao Customers + Users trong 1 giao dich)
--   Web bam mat khau (PBKDF2) truoc khi goi, SQL chi nhan PasswordHash.
CREATE OR ALTER PROCEDURE sp_DangKyKhachHang
    @CustomerName NVARCHAR(100),
    @SegmentID    INT,
    @Email        NVARCHAR(100),
    @Phone        VARCHAR(20) = NULL,
    @PasswordHash VARCHAR(255),
    @CustomerID   VARCHAR(10) OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        SET @CustomerName = LTRIM(RTRIM(@CustomerName));
        SET @Email        = LTRIM(RTRIM(@Email));

        IF @CustomerName IS NULL OR @CustomerName = N''
            THROW 50040, N'Họ tên không được để trống!', 1;
        IF @Email IS NULL OR @Email NOT LIKE N'_%@_%._%'
            THROW 50041, N'Email không hợp lệ!', 1;
        IF NOT EXISTS (SELECT 1 FROM Segments WHERE SegmentID = @SegmentID)
            THROW 50042, N'Phân khúc khách hàng không tồn tại!', 1;
        IF @Phone IS NOT NULL AND @Phone LIKE '%[^0-9 +()-]%'
            THROW 50045, N'Số điện thoại chỉ được chứa số, khoảng trắng và các ký tự + ( ) -', 1;
        IF @PasswordHash IS NULL OR @PasswordHash = ''
            THROW 50043, N'Thiếu mật khẩu!', 1;
        IF EXISTS (SELECT 1 FROM Customers WHERE Email = @Email)
           OR EXISTS (SELECT 1 FROM Users WHERE Username = @Email)
            THROW 50044, N'Email này đã được đăng ký!', 1;

        BEGIN TRANSACTION;

        DECLARE @So INT;
        SET @So = NEXT VALUE FOR dbo.seq_CustomerNo;
        SET @CustomerID = CONCAT('KH-', @So);

        INSERT INTO Customers (CustomerID, CustomerName, SegmentID, Email, Phone)
        VALUES (@CustomerID, @CustomerName, @SegmentID, @Email, NULLIF(LTRIM(RTRIM(@Phone)), ''));

        INSERT INTO Users (Username, PasswordHash, FullName, Role, CustomerID)
        VALUES (@Email, @PasswordHash, NULL, 'Customer', @CustomerID);   -- dang nhap bang email

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- SP: Lay thong tin dang nhap theo Username. Web tu kiem tra mat khau voi PasswordHash.
CREATE OR ALTER PROCEDURE sp_LayTaiKhoanDangNhap
    @Username NVARCHAR(100)
AS
BEGIN
    SET NOCOUNT ON;
    SELECT
        u.UserID,
        u.Username,
        u.PasswordHash,
        u.Role,
        u.IsActive,
        u.CustomerID,
        COALESCE(u.FullName, c.CustomerName) AS TenHienThi
    FROM Users u
    LEFT JOIN Customers c ON u.CustomerID = c.CustomerID
    WHERE u.Username = @Username;
END;
GO


/* ============================================================
   5. STORED PROCEDURES - Nghiep vu don hang
   ============================================================ */

-- SP: TAO DON HANG MASTER-DETAIL (nut "Dat hang" tren web)
--   @ChiTietJson: mang JSON, vd: N'[{"ProductID":"FUR-BO-10000112","Quantity":2},
--                                  {"ProductID":"OFF-PA-10000176","Quantity":1,"Discount":0.1}]'
--   Discount la tuy chon (mac dinh 0) - chi trang Admin/Staff moi nen cho nhap.
--   Gia ban va gia von lay tu Products tai thoi diem dat. Trigger tru ton kho.
CREATE OR ALTER PROCEDURE sp_TaoDonHang
    @CustomerID  VARCHAR(10),
    @ShipModeID  INT,
    @PostalCode  CHAR(5),
    @ChiTietJson NVARCHAR(MAX),
    @OrderID     VARCHAR(20) OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        IF NOT EXISTS (SELECT 1 FROM Customers WHERE CustomerID = @CustomerID)
            THROW 50030, N'Khách hàng không tồn tại!', 1;
        IF NOT EXISTS (SELECT 1 FROM ShipModes WHERE ShipModeID = @ShipModeID)
            THROW 50031, N'Phương thức vận chuyển không hợp lệ!', 1;
        IF NOT EXISTS (SELECT 1 FROM PostalCodes WHERE PostalCode = @PostalCode)
            THROW 50032, N'Mã bưu chính không tồn tại!', 1;
        IF @ChiTietJson IS NULL OR ISJSON(@ChiTietJson) <> 1
            THROW 50033, N'Danh sách sản phẩm không hợp lệ!', 1;

        DECLARE @Dong TABLE (ProductID VARCHAR(20) NULL, Quantity INT NULL, Discount DECIMAL(5,2) NULL);
        INSERT INTO @Dong (ProductID, Quantity, Discount)
        SELECT ProductID, Quantity, ISNULL(Discount, 0)
        FROM OPENJSON(@ChiTietJson)
             WITH (ProductID VARCHAR(20)  '$.ProductID',
                   Quantity  INT          '$.Quantity',
                   Discount  DECIMAL(5,2) '$.Discount');

        IF NOT EXISTS (SELECT 1 FROM @Dong)
            THROW 50034, N'Đơn hàng phải có ít nhất 1 sản phẩm!', 1;
        IF EXISTS (SELECT 1 FROM @Dong WHERE ProductID IS NULL OR Quantity IS NULL OR Quantity <= 0)
            THROW 50035, N'Mỗi dòng phải có mã sản phẩm và số lượng lớn hơn 0!', 1;
        IF EXISTS (SELECT 1 FROM @Dong WHERE Discount < 0 OR Discount > 1)
            THROW 50036, N'Giảm giá phải nằm trong khoảng từ 0 đến 1!', 1;
        IF EXISTS (SELECT ProductID FROM @Dong GROUP BY ProductID HAVING COUNT(*) > 1)
            THROW 50037, N'Mỗi sản phẩm chỉ được xuất hiện một lần trong đơn!', 1;

        BEGIN TRANSACTION;

        -- Khoa cac dong san pham lien quan den het giao dich (chong ban vuot ton kho khi dat dong thoi)
        DECLARE @Gia TABLE (ProductID VARCHAR(20) PRIMARY KEY, UnitPrice DECIMAL(10,2), UnitCost DECIMAL(10,2), Ton INT);
        INSERT INTO @Gia (ProductID, UnitPrice, UnitCost, Ton)
        SELECT p.ProductID, p.UnitPrice, p.UnitCost, p.UnitsInStock
        FROM Products p WITH (UPDLOCK, HOLDLOCK)
        WHERE p.ProductID IN (SELECT ProductID FROM @Dong);

        IF EXISTS (SELECT 1 FROM @Dong d WHERE NOT EXISTS (SELECT 1 FROM @Gia g WHERE g.ProductID = d.ProductID))
            THROW 50038, N'Có sản phẩm không tồn tại!', 1;
        IF EXISTS (SELECT 1 FROM @Dong d INNER JOIN @Gia g ON g.ProductID = d.ProductID WHERE g.Ton < d.Quantity)
            THROW 50039, N'Có sản phẩm không đủ hàng trong kho!', 1;

        DECLARE @So INT;
        SET @So = NEXT VALUE FOR dbo.seq_WebOrderNo;
        SET @OrderID = CONCAT('WEB-', YEAR(GETDATE()), '-', @So);

        INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status)
        VALUES (@OrderID, @CustomerID, CAST(GETDATE() AS DATE), NULL, @ShipModeID, @PostalCode, 'Pending');

        INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount)
        SELECT @OrderID, d.ProductID, d.Quantity, g.UnitPrice, g.UnitCost, d.Discount
        FROM @Dong d
        INNER JOIN @Gia g ON g.ProductID = d.ProductID;     -- trigger 1 tru ton kho

        COMMIT TRANSACTION;

        SELECT @OrderID AS OrderID, dbo.fn_TinhTongTienDonHang(@OrderID) AS TongTien;
    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- SP: Them 1 san pham vao don dang Pending (trang Admin sua don)
CREATE OR ALTER PROCEDURE sp_ThemChiTietDonHang
    @OrderID   VARCHAR(20),
    @ProductID VARCHAR(20),
    @Quantity  INT,
    @Discount  DECIMAL(5,2) = 0
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        IF @Quantity IS NULL OR @Quantity <= 0
            THROW 50001, N'Số lượng phải lớn hơn 0!', 1;
        IF @Discount IS NULL OR @Discount < 0 OR @Discount > 1
            THROW 50002, N'Giảm giá phải nằm trong khoảng từ 0 đến 1!', 1;

        BEGIN TRANSACTION;

        DECLARE @Status VARCHAR(15);
        SELECT @Status = Status FROM Orders WITH (UPDLOCK) WHERE OrderID = @OrderID;
        IF @Status IS NULL
            THROW 50006, N'Không tìm thấy đơn hàng!', 1;
        IF @Status <> 'Pending'
            THROW 50007, N'Chỉ được thêm sản phẩm vào đơn đang chờ xử lý (Pending)!', 1;

        DECLARE @UnitPrice DECIMAL(10,2), @UnitCost DECIMAL(10,2), @TonKho INT;
        SELECT @UnitPrice = UnitPrice, @UnitCost = UnitCost, @TonKho = UnitsInStock
        FROM Products WITH (UPDLOCK, HOLDLOCK)
        WHERE ProductID = @ProductID;

        IF @UnitPrice IS NULL
            THROW 50003, N'Không tìm thấy sản phẩm!', 1;
        IF @TonKho < @Quantity
            THROW 50004, N'Số lượng tồn kho không đủ để xuất hàng!', 1;
        IF EXISTS (SELECT 1 FROM OrderDetails WHERE OrderID = @OrderID AND ProductID = @ProductID)
            THROW 50005, N'Sản phẩm đã có trong đơn hàng. Hãy sửa số lượng thay vì thêm mới!', 1;

        INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale, Discount)
        VALUES (@OrderID, @ProductID, @Quantity, @UnitPrice, @UnitCost, @Discount);

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- SP: Cap nhat trang thai don (Admin/Staff). Chuyen sang Shipped thi tu ghi ngay giao.
--   (Gan ngay giao ca khi chon Delivered de rang buoc CHECK khong bao loi tho;
--    neu don dang Pending ma chon Delivered, trigger se tra ve thong bao 50103 de hieu.)
--   Trigger trg_KiemSoatTrangThaiDon kiem tra chuyen trang thai va hoan kho khi huy.
CREATE OR ALTER PROCEDURE sp_CapNhatTrangThaiDon
    @OrderID   VARCHAR(20),
    @Status    VARCHAR(15),
    @NgayGiao  DATE = NULL           -- tuy chon; mac dinh la hom nay
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @Status IS NULL OR @Status NOT IN ('Pending', 'Shipped', 'Delivered', 'Cancelled')
        THROW 50050, N'Trạng thái không hợp lệ!', 1;

    DECLARE @TrangThaiCu VARCHAR(15);
    SELECT @TrangThaiCu = Status FROM Orders WHERE OrderID = @OrderID;
    IF @TrangThaiCu IS NULL
        THROW 50051, N'Không tìm thấy đơn hàng!', 1;
    IF @TrangThaiCu = @Status
        RETURN;                                  -- khong doi gi

    -- Kiem tra chuyen trang thai NGAY TRONG SP: rang buoc CHECK (CK_Orders_StatusShipDate) duoc
    -- kiem tra TRUOC trigger AFTER, nen vd Delivered -> Pending se bi loi CHECK 547 kho hieu
    -- truoc khi trigger kip bao loi. Trigger van giu lai de chan cac lenh UPDATE truc tiep.
    IF NOT (   (@TrangThaiCu = 'Pending' AND @Status IN ('Shipped', 'Cancelled'))
            OR (@TrangThaiCu = 'Shipped' AND @Status IN ('Delivered', 'Cancelled')))
        THROW 50103, N'Chuyển trạng thái không hợp lệ! (Pending → Shipped/Cancelled; Shipped → Delivered/Cancelled)', 1;

    UPDATE Orders
    SET Status   = @Status,
        ShipDate = CASE WHEN @Status IN ('Shipped', 'Delivered') AND ShipDate IS NULL
                        THEN ISNULL(@NgayGiao, CAST(GETDATE() AS DATE))
                        ELSE ShipDate END
    WHERE OrderID = @OrderID;
END;
GO

-- SP: Xoa don hang - CHI cho don Pending (vd: tao nham). Don khac phai dung "Huy don".
CREATE OR ALTER PROCEDURE sp_XoaDonHang
    @OrderID VARCHAR(20)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        BEGIN TRANSACTION;

        DECLARE @Status VARCHAR(15);
        SELECT @Status = Status FROM Orders WITH (UPDLOCK) WHERE OrderID = @OrderID;
        IF @Status IS NULL
            THROW 50052, N'Không tìm thấy đơn hàng!', 1;
        IF @Status <> 'Pending'
            THROW 50053, N'Chỉ được xóa đơn đang chờ xử lý. Đơn khác hãy chuyển sang trạng thái Cancelled!', 1;

        DELETE FROM OrderDetails WHERE OrderID = @OrderID;   -- trigger 2 hoan ton kho
        DELETE FROM Orders       WHERE OrderID = @OrderID;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- SP: Tim kiem & loc don hang da tieu chi, co SAP XEP va PHAN TRANG
--   Cot sap xep hop le: OrderDate, OrderID, CustomerName, TongTien. Thu tu: ASC / DESC.
--   @CustomerID: trang "Don hang cua toi" cua khach chi truyen ma cua chinh khach do.
--   Cot TongSoDong (giong nhau o moi dong) dung de tinh so trang tren giao dien.
CREATE OR ALTER PROCEDURE sp_TimKiemDonHang
    @TuKhoa     NVARCHAR(100) = NULL,     -- Ma don hoac ten khach hang
    @Status     VARCHAR(15)   = NULL,
    @RegionID   INT           = NULL,
    @TuNgay     DATE          = NULL,
    @DenNgay    DATE          = NULL,     -- bao gom ca ngay nay
    @CategoryID INT           = NULL,     -- don co chua hang thuoc danh muc nay
    @CustomerID VARCHAR(10)   = NULL,
    @SapXepTheo VARCHAR(20)   = 'OrderDate',
    @ThuTu      VARCHAR(4)    = 'DESC',
    @Trang      INT           = 1,
    @SoDong     INT           = 10        -- 1 den 100
AS
BEGIN
    SET NOCOUNT ON;

    IF @Trang  IS NULL OR @Trang  < 1 SET @Trang  = 1;
    IF @SoDong IS NULL OR @SoDong < 1 SET @SoDong = 10;
    IF @SoDong > 100 SET @SoDong = 100;
    IF @SapXepTheo IS NULL OR @SapXepTheo NOT IN ('OrderDate', 'OrderID', 'CustomerName', 'TongTien')
        SET @SapXepTheo = 'OrderDate';
    IF @ThuTu IS NULL OR @ThuTu NOT IN ('ASC', 'DESC') SET @ThuTu = 'DESC';
    SET @TuKhoa = NULLIF(LTRIM(RTRIM(@TuKhoa)), N'');

    SELECT
        v.OrderID, v.OrderDate, v.ShipDate, v.Status,
        v.CustomerID, v.CustomerName, v.ShipModeName,
        v.RegionName, v.StateName, v.CityName, v.PostalCode,
        v.SoDong, v.TongTien,
        COUNT(*) OVER () AS TongSoDong
    FROM vw_DonHang v
    WHERE (@TuKhoa     IS NULL OR v.OrderID LIKE '%' + @TuKhoa + '%' OR v.CustomerName LIKE N'%' + @TuKhoa + N'%')
      AND (@Status     IS NULL OR v.Status     = @Status)
      AND (@RegionID   IS NULL OR v.RegionID   = @RegionID)
      AND (@CustomerID IS NULL OR v.CustomerID = @CustomerID)
      AND (@TuNgay     IS NULL OR v.OrderDate >= @TuNgay)
      AND (@DenNgay    IS NULL OR v.OrderDate <= @DenNgay)
      AND (@CategoryID IS NULL OR EXISTS (
            SELECT 1
            FROM OrderDetails od
            INNER JOIN Products p       ON od.ProductID    = p.ProductID
            INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
            WHERE od.OrderID = v.OrderID AND sc.CategoryID = @CategoryID))
    ORDER BY
        CASE WHEN @SapXepTheo = 'OrderDate'    AND @ThuTu = 'ASC'  THEN v.OrderDate    END ASC,
        CASE WHEN @SapXepTheo = 'OrderDate'    AND @ThuTu = 'DESC' THEN v.OrderDate    END DESC,
        CASE WHEN @SapXepTheo = 'OrderID'      AND @ThuTu = 'ASC'  THEN v.OrderID      END ASC,
        CASE WHEN @SapXepTheo = 'OrderID'      AND @ThuTu = 'DESC' THEN v.OrderID      END DESC,
        CASE WHEN @SapXepTheo = 'CustomerName' AND @ThuTu = 'ASC'  THEN v.CustomerName END ASC,
        CASE WHEN @SapXepTheo = 'CustomerName' AND @ThuTu = 'DESC' THEN v.CustomerName END DESC,
        CASE WHEN @SapXepTheo = 'TongTien'     AND @ThuTu = 'ASC'  THEN v.TongTien     END ASC,
        CASE WHEN @SapXepTheo = 'TongTien'     AND @ThuTu = 'DESC' THEN v.TongTien     END DESC,
        v.OrderID ASC                         -- khoa phu de phan trang on dinh
    OFFSET (@Trang - 1) * @SoDong ROWS
    FETCH NEXT @SoDong ROWS ONLY;
END;
GO


/* ============================================================
   6. STORED PROCEDURES - Bao cao (deu loai don Cancelled, co tham so loc)
   ============================================================ */

-- Bao cao 1: Doanh thu theo ky (DAY / MONTH / QUARTER / YEAR), loc khoang ngay & danh muc
CREATE OR ALTER PROCEDURE sp_BaoCaoDoanhThuTheoKy
    @TuNgay     DATE        = NULL,
    @DenNgay    DATE        = NULL,
    @KieuKy     VARCHAR(10) = 'MONTH',
    @CategoryID INT         = NULL
AS
BEGIN
    SET NOCOUNT ON;

    IF @KieuKy IS NULL OR @KieuKy NOT IN ('DAY', 'MONTH', 'QUARTER', 'YEAR')
        THROW 50010, N'KieuKy phải là DAY, MONTH, QUARTER hoặc YEAR!', 1;

    SELECT
        k.KyBaoCao,
        COUNT(DISTINCT o.OrderID) AS SoDonHang,
        SUM(od.Quantity) AS TongSoLuong,
        CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS TongDoanhThu,
        CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS TongLoiNhuan
    FROM Orders o
    INNER JOIN OrderDetails  od ON o.OrderID       = od.OrderID
    INNER JOIN Products      p  ON od.ProductID    = p.ProductID
    INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
    CROSS APPLY (
        SELECT CASE @KieuKy
                   WHEN 'DAY'     THEN CONVERT(CHAR(10), o.OrderDate, 23)          -- yyyy-mm-dd
                   WHEN 'MONTH'   THEN CONVERT(CHAR(7),  o.OrderDate, 23)          -- yyyy-mm
                   WHEN 'QUARTER' THEN CONCAT(YEAR(o.OrderDate), '-Q', DATEPART(QUARTER, o.OrderDate))
                   ELSE CAST(YEAR(o.OrderDate) AS VARCHAR(4))
               END AS KyBaoCao
    ) k
    WHERE o.Status <> 'Cancelled'
      AND (@TuNgay     IS NULL OR o.OrderDate >= @TuNgay)
      AND (@DenNgay    IS NULL OR o.OrderDate <= @DenNgay)
      AND (@CategoryID IS NULL OR sc.CategoryID = @CategoryID)
    GROUP BY k.KyBaoCao
    ORDER BY k.KyBaoCao;
END;
GO

-- Bao cao 2: Top N san pham ban chay (theo doanh thu hoac so luong)
CREATE OR ALTER PROCEDURE sp_BaoCaoTopSanPham
    @TuNgay     DATE        = NULL,
    @DenNgay    DATE        = NULL,
    @Top        INT         = 10,
    @CategoryID INT         = NULL,
    @SapXepTheo VARCHAR(10) = 'DOANHTHU'   -- DOANHTHU | SOLUONG
AS
BEGIN
    SET NOCOUNT ON;

    IF @Top IS NULL OR @Top < 1 SET @Top = 10;
    IF @Top > 100 SET @Top = 100;

    SELECT TOP (@Top)
        p.ProductID,
        p.ProductName,
        c.CategoryName,
        SUM(od.Quantity) AS TongSoLuong,
        CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS TongDoanhThu,
        CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS TongLoiNhuan
    FROM OrderDetails od
    INNER JOIN Orders        o  ON od.OrderID      = o.OrderID
    INNER JOIN Products      p  ON od.ProductID    = p.ProductID
    INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
    INNER JOIN Categories    c  ON sc.CategoryID   = c.CategoryID
    WHERE o.Status <> 'Cancelled'
      AND (@TuNgay     IS NULL OR o.OrderDate >= @TuNgay)
      AND (@DenNgay    IS NULL OR o.OrderDate <= @DenNgay)
      AND (@CategoryID IS NULL OR c.CategoryID = @CategoryID)
    GROUP BY p.ProductID, p.ProductName, c.CategoryName
    ORDER BY CASE WHEN @SapXepTheo = 'SOLUONG' THEN SUM(od.Quantity) END DESC,
             SUM(od.Sales) DESC,
             p.ProductID ASC;                -- pha hoa de ket qua on dinh
END;
GO

-- Bao cao 3: Top N khach hang theo doanh thu
CREATE OR ALTER PROCEDURE sp_BaoCaoTopKhachHang
    @TuNgay    DATE = NULL,
    @DenNgay   DATE = NULL,
    @Top       INT  = 10,
    @SegmentID INT  = NULL
AS
BEGIN
    SET NOCOUNT ON;

    IF @Top IS NULL OR @Top < 1 SET @Top = 10;
    IF @Top > 100 SET @Top = 100;

    SELECT TOP (@Top)
        c.CustomerID,
        c.CustomerName,
        sg.SegmentName,
        COUNT(DISTINCT o.OrderID) AS SoDonHang,
        CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS TongDoanhThu,
        CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS TongLoiNhuan
    FROM Customers c
    INNER JOIN Segments     sg ON c.SegmentID  = sg.SegmentID
    INNER JOIN Orders       o  ON o.CustomerID = c.CustomerID
    INNER JOIN OrderDetails od ON od.OrderID   = o.OrderID
    WHERE o.Status <> 'Cancelled'
      AND (@TuNgay    IS NULL OR o.OrderDate >= @TuNgay)
      AND (@DenNgay   IS NULL OR o.OrderDate <= @DenNgay)
      AND (@SegmentID IS NULL OR c.SegmentID = @SegmentID)
    GROUP BY c.CustomerID, c.CustomerName, sg.SegmentName
    ORDER BY SUM(od.Sales) DESC, c.CustomerID ASC;
END;
GO

-- Bao cao 4 (Master-Detail): In hoa don. Tra ve 2 tap ket qua: (1) thong tin chung, (2) cac dong chi tiet.
--   @CustomerID: khach hang dang nhap chi duoc in hoa don cua chinh minh (Admin/Staff truyen NULL).
CREATE OR ALTER PROCEDURE sp_InHoaDon
    @OrderID    VARCHAR(20),
    @CustomerID VARCHAR(10) = NULL
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM Orders WHERE OrderID = @OrderID)
        THROW 50020, N'Không tìm thấy đơn hàng!', 1;
    IF @CustomerID IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM Orders WHERE OrderID = @OrderID AND CustomerID = @CustomerID)
        THROW 50021, N'Bạn không có quyền xem hóa đơn này!', 1;

    -- Master
    SELECT
        v.OrderID, v.OrderDate, v.ShipDate, v.Status, v.ShipModeName,
        c.CustomerID, c.CustomerName, c.Email, c.Phone,
        v.CityName, v.StateName, v.PostalCode, v.RegionName,
        v.SoDong, v.TongTien
    FROM vw_DonHang v
    INNER JOIN Customers c ON v.CustomerID = c.CustomerID
    WHERE v.OrderID = @OrderID;

    -- Detail
    SELECT
        ROW_NUMBER() OVER (ORDER BY od.LineID) AS STT,
        od.ProductID,
        p.ProductName,
        od.Quantity,
        od.UnitPrice,
        od.Discount,
        od.Sales AS ThanhTien
    FROM OrderDetails od
    INNER JOIN Products p ON od.ProductID = p.ProductID
    WHERE od.OrderID = @OrderID
    ORDER BY od.LineID;
END;
GO


/* ============================================================
   7. KIEM THU NHANH (bo comment de chay; ROLLBACK nen du lieu khong doi)
   ============================================================
BEGIN TRAN;
    -- (1) Tao don master-detail: ton kho phai giam
    SELECT ProductID, UnitsInStock FROM Products WHERE ProductID IN ('FUR-BO-10000112','OFF-PA-10000176');
    DECLARE @Ma VARCHAR(20);
    EXEC sp_TaoDonHang @CustomerID = 'EP-13915', @ShipModeID = 4, @PostalCode = '10035',
         @ChiTietJson = N'[{"ProductID":"FUR-BO-10000112","Quantity":2},{"ProductID":"OFF-PA-10000176","Quantity":3}]',
         @OrderID = @Ma OUTPUT;
    SELECT ProductID, UnitsInStock FROM Products WHERE ProductID IN ('FUR-BO-10000112','OFF-PA-10000176');

    -- (2) Sua so luong khi con Pending: ton kho dieu chinh theo chenh lech
    UPDATE OrderDetails SET Quantity = 1 WHERE OrderID = @Ma AND ProductID = 'FUR-BO-10000112';

    -- (3) Pending -> Shipped (tu ghi ShipDate) -> Cancelled: ton kho duoc hoan lai
    EXEC sp_CapNhatTrangThaiDon @Ma, 'Shipped';
    EXEC sp_CapNhatTrangThaiDon @Ma, 'Cancelled';
    SELECT ProductID, UnitsInStock FROM Products WHERE ProductID IN ('FUR-BO-10000112','OFF-PA-10000176');
ROLLBACK;

-- Cac truong hop PHAI bao loi:
-- EXEC sp_CapNhatTrangThaiDon 'CA-2023-104808', 'Pending';            -- Delivered khong quay lai (50103)
-- UPDATE OrderDetails SET Quantity = 99 WHERE LineID = 1;              -- don da giao khong sua duoc (50106)
-- DECLARE @X VARCHAR(20); EXEC sp_TaoDonHang 'EP-13915', 4, '10035',
--      N'[{"ProductID":"TEC-AC-10004001","Quantity":1}]', @X OUTPUT;     -- san pham het hang (50039)

-- EXEC sp_TimKiemDonHang @Status = 'Shipped', @Trang = 1, @SoDong = 5, @SapXepTheo = 'TongTien', @ThuTu = 'DESC';
-- EXEC sp_BaoCaoDoanhThuTheoKy @TuNgay = '2025-01-01', @DenNgay = '2025-12-31', @KieuKy = 'QUARTER';
-- EXEC sp_BaoCaoTopSanPham @Top = 5, @SapXepTheo = 'SOLUONG';
-- EXEC sp_BaoCaoTopKhachHang @Top = 10;
-- EXEC sp_InHoaDon 'CA-2023-104808';
*/
