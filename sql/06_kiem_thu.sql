/* =====================================================================
   06_kiem_thu.sql : KIEM THU TU DONG trigger / stored procedure / rang buoc
   - Chay SAU 01 -> 02 -> 03 (tot nhat tren database vua tao moi).
   - Moi truong hop chay trong 1 giao dich rieng va ROLLBACK -> du lieu KHONG doi.
     (Ngoai le: SEQUENCE khong rollback, nen ma don WEB-... / ma khach KH-... se nhay so.)
   - Ket qua cuoi cung: bang #KQ voi cot KetQua = PASS / FAIL, va dong tong ket.
   ===================================================================== */
USE Superstore_Nhom5;
GO
SET NOCOUNT ON;
SET XACT_ABORT OFF;            -- de TRY/CATCH tu bat loi cua tung truong hop

IF OBJECT_ID('tempdb..#KQ')  IS NOT NULL DROP TABLE #KQ;
IF OBJECT_ID('tempdb..#Don') IS NOT NULL DROP TABLE #Don;
IF OBJECT_ID('tempdb..#TK')  IS NOT NULL DROP TABLE #TK;
IF OBJECT_ID('tempdb..#BC')  IS NOT NULL DROP TABLE #BC;
IF OBJECT_ID('tempdb..#Top') IS NOT NULL DROP TABLE #Top;

CREATE TABLE #KQ (
    STT     INT IDENTITY(1,1),
    MaTest  VARCHAR(10),
    NoiDung NVARCHAR(200),
    MongDoi NVARCHAR(200),
    ThucTe  NVARCHAR(400),
    KetQua  AS CASE WHEN MongDoi = ISNULL(ThucTe, N'NULL') THEN 'PASS' ELSE 'FAIL' END
);
CREATE TABLE #Don (OrderID VARCHAR(20), TongTien DECIMAL(18,2));       -- nhan ket qua sp_TaoDonHang
CREATE TABLE #TK (OrderID VARCHAR(20), OrderDate DATE, ShipDate DATE, Status VARCHAR(15),
                  CustomerID VARCHAR(10), CustomerName NVARCHAR(100), ShipModeName NVARCHAR(30),
                  RegionName NVARCHAR(20), StateName NVARCHAR(50), CityName NVARCHAR(50),
                  PostalCode CHAR(5), SoDong INT, TongTien DECIMAL(18,2), TongSoDong INT);
CREATE TABLE #BC (KyBaoCao VARCHAR(20), SoDonHang INT, TongSoLuong INT,
                  TongDoanhThu DECIMAL(18,2), TongLoiNhuan DECIMAL(18,2));
CREATE TABLE #Top (ProductID VARCHAR(20), ProductName NVARCHAR(200), CategoryName NVARCHAR(50),
                   TongSoLuong INT, TongDoanhThu DECIMAL(18,2), TongLoiNhuan DECIMAL(18,2));

DECLARE @Ma VARCHAR(20), @Err INT, @Msg NVARCHAR(4000),
        @P1 VARCHAR(20) = 'FUR-BO-10000112', @P2 VARCHAR(20) = 'OFF-PA-10000176',
        @PHet VARCHAR(20), @Delivered VARCHAR(20), @LineDelivered INT,
        @Cust VARCHAR(10) = 'EP-13915', @CustKhac VARCHAR(10),
        @Ton1 INT, @Ton2 INT, @Ton1b INT, @Ton2b INT, @Ton1c INT, @Ton1d INT, @Ton2d INT,
        @Gia1 DECIMAL(10,2), @Gia2 DECIMAL(10,2), @Tong DECIMAL(18,2), @TongSP DECIMAL(18,2),
        @St VARCHAR(15), @Ship DATE, @St2 VARCHAR(15), @Ship2 DATE,
        @Json NVARCHAR(MAX), @KH VARCHAR(10), @Role VARCHAR(10), @Dem INT;

SELECT TOP 1 @PHet = ProductID FROM Products WHERE UnitsInStock = 0 ORDER BY ProductID;
SELECT TOP 1 @Delivered = OrderID FROM Orders WHERE Status = 'Delivered' ORDER BY OrderID;
SELECT TOP 1 @LineDelivered = LineID FROM OrderDetails WHERE OrderID = @Delivered ORDER BY LineID;
SELECT TOP 1 @CustKhac = CustomerID FROM Customers
WHERE CustomerID <> (SELECT CustomerID FROM Orders WHERE OrderID = @Delivered) ORDER BY CustomerID;
SELECT @Ton1 = UnitsInStock, @Gia1 = UnitPrice FROM Products WHERE ProductID = @P1;
SELECT @Ton2 = UnitsInStock, @Gia2 = UnitPrice FROM Products WHERE ProductID = @P2;

/* ---------- T01-T02: du lieu mau va doi tuong lap trinh ---------- */
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
SELECT 'T01', N'Số dòng Orders/OrderDetails/Products/Customers/Users', N'780/1538/1072/150/9',
       CONCAT((SELECT COUNT(*) FROM Orders), '/', (SELECT COUNT(*) FROM OrderDetails), '/',
              (SELECT COUNT(*) FROM Products), '/', (SELECT COUNT(*) FROM Customers), '/',
              (SELECT COUNT(*) FROM Users));

INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
SELECT 'T02', N'Số View/Function/Trigger/Procedure', N'4/1/4/11',
       CONCAT(SUM(CASE WHEN type = 'V'  THEN 1 ELSE 0 END), '/',
              SUM(CASE WHEN type = 'FN' THEN 1 ELSE 0 END), '/',
              SUM(CASE WHEN type = 'TR' THEN 1 ELSE 0 END), '/',
              SUM(CASE WHEN type = 'P'  THEN 1 ELSE 0 END))
FROM sys.objects WHERE is_ms_shipped = 0;

/* ---------- T03-T05: vong doi don hang hop le + ton kho ---------- */
SET @Err = 0; SET @Ma = NULL; SET @TongSP = NULL; DELETE FROM #Don;
BEGIN TRAN;
BEGIN TRY
    SET @Json = N'[{"ProductID":"' + @P1 + N'","Quantity":2},{"ProductID":"' + @P2 + N'","Quantity":3}]';
    INSERT INTO #Don EXEC sp_TaoDonHang @CustomerID = @Cust, @ShipModeID = 4, @PostalCode = '10035',
                                        @ChiTietJson = @Json, @OrderID = @Ma OUTPUT;
    SELECT @TongSP = MAX(TongTien) FROM #Don;                                        -- luu vao bien truoc khi ROLLBACK (bang tam #Don cung bi rollback)
    SELECT @Ton1b = UnitsInStock FROM Products WHERE ProductID = @P1;
    SELECT @Ton2b = UnitsInStock FROM Products WHERE ProductID = @P2;
    SELECT @St = Status, @Ship = ShipDate FROM Orders WHERE OrderID = @Ma;
    SET @Tong = dbo.fn_TinhTongTienDonHang(@Ma);

    UPDATE OrderDetails SET Quantity = 1 WHERE OrderID = @Ma AND ProductID = @P1;   -- trigger 3
    SELECT @Ton1c = UnitsInStock FROM Products WHERE ProductID = @P1;

    EXEC sp_CapNhatTrangThaiDon @Ma, 'Shipped';
    SELECT @St2 = Status, @Ship2 = ShipDate FROM Orders WHERE OrderID = @Ma;
    EXEC sp_CapNhatTrangThaiDon @Ma, 'Cancelled';                                    -- trigger 4 hoan kho
    SELECT @Ton1d = UnitsInStock FROM Products WHERE ProductID = @P1;
    SELECT @Ton2d = UnitsInStock FROM Products WHERE ProductID = @P2;
END TRY
BEGIN CATCH
    SELECT @Err = ERROR_NUMBER(), @Msg = ERROR_MESSAGE();
END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;

INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe) VALUES
('T03', N'Chuỗi tạo đơn → sửa → Shipped → Cancelled không lỗi', N'OK',
        CASE WHEN @Err = 0 THEN N'OK' ELSE CONCAT(@Err, N': ', @Msg) END),
('T03a', N'sp_TaoDonHang: mã WEB-, trạng thái Pending, chưa có ngày giao', N'WEB-|Pending|NULL',
        CONCAT(LEFT(@Ma, 4), '|', @St, '|', ISNULL(CONVERT(VARCHAR(10), @Ship, 23), 'NULL'))),
('T03b', N'Trigger 1: tồn kho giảm đúng số lượng đặt (2 và 3)',
        CONCAT(@Ton1 - 2, '/', @Ton2 - 3), CONCAT(@Ton1b, '/', @Ton2b)),
('T03c', N'fn_TinhTongTienDonHang = 2×giá P1 + 3×giá P2',
        CONVERT(VARCHAR(30), CAST(2 * @Gia1 + 3 * @Gia2 AS DECIMAL(18,2))), CONVERT(VARCHAR(30), @Tong)),
('T03d', N'sp_TaoDonHang trả về tổng tiền khớp function',
        CONVERT(VARCHAR(30), @Tong), CONVERT(VARCHAR(30), @TongSP)),
('T04', N'Trigger 3: sửa SL 2 → 1 thì tồn kho cộng lại 1',
        CONVERT(VARCHAR(20), @Ton1 - 1), CONVERT(VARCHAR(20), @Ton1c)),
('T05a', N'sp_CapNhatTrangThaiDon: Shipped tự ghi ngày giao = hôm nay',
        CONCAT('Shipped|', CONVERT(VARCHAR(10), CAST(GETDATE() AS DATE), 23)),
        CONCAT(@St2, '|', CONVERT(VARCHAR(10), @Ship2, 23))),
('T05b', N'Trigger 4: hủy đơn thì tồn kho hoàn về ban đầu',
        CONCAT(@Ton1, '/', @Ton2), CONCAT(@Ton1d, '/', @Ton2d));

/* ---------- T06-T15: cac truong hop PHAI bao loi ---------- */
-- T06: Delivered -> Pending
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY EXEC sp_CapNhatTrangThaiDon @Delivered, 'Pending'; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T06', N'Đơn Delivered không được quay về Pending', N'50103', CONVERT(NVARCHAR(20), @Err));

-- T07: Delivered -> Cancelled
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY EXEC sp_CapNhatTrangThaiDon @Delivered, 'Cancelled'; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T07', N'Đơn Delivered không được hủy', N'50103', CONVERT(NVARCHAR(20), @Err));

-- T08: UPDATE truc tiep trang thai (bo qua SP) van bi trigger chan
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY UPDATE Orders SET Status = 'Cancelled' WHERE OrderID = @Delivered; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T08', N'Trigger 4 chặn UPDATE trực tiếp Delivered → Cancelled', N'50103', CONVERT(NVARCHAR(20), @Err));

-- T09: sua chi tiet don da giao
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY UPDATE OrderDetails SET Quantity = Quantity + 1 WHERE LineID = @LineDelivered; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T09', N'Trigger 3 chặn sửa chi tiết đơn đã giao', N'50106', CONVERT(NVARCHAR(20), @Err));

-- T10: xoa chi tiet don da giao
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY DELETE FROM OrderDetails WHERE LineID = @LineDelivered; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T10', N'Trigger 2 chặn xóa chi tiết đơn đã giao', N'50104', CONVERT(NVARCHAR(20), @Err));

-- T11: dat san pham het hang qua SP
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY
    DECLARE @X VARCHAR(20);
    SET @Json = N'[{"ProductID":"' + @PHet + N'","Quantity":1}]';
    EXEC sp_TaoDonHang @Cust, 4, '10035', @Json, @X OUTPUT;
END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T11', CONCAT(N'sp_TaoDonHang từ chối sản phẩm hết hàng (', @PHet, N')'), N'50039', CONVERT(NVARCHAR(20), @Err));

-- T12: INSERT truc tiep vuot ton kho vao don Pending -> trigger 1
SET @Err = 0; SET @Ma = NULL; DELETE FROM #Don;
BEGIN TRAN;
BEGIN TRY
    SET @Json = N'[{"ProductID":"' + @P2 + N'","Quantity":1}]';
    INSERT INTO #Don EXEC sp_TaoDonHang @Cust, 4, '10035', @Json, @Ma OUTPUT;
    INSERT INTO OrderDetails (OrderID, ProductID, Quantity, UnitPrice, UnitCostAtSale)
    SELECT @Ma, ProductID, UnitsInStock + 1, UnitPrice, UnitCost FROM Products WHERE ProductID = @P1;
END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T12', N'Trigger 1 chặn INSERT vượt tồn kho', N'50101', CONVERT(NVARCHAR(20), @Err));

-- T13: Pending -> Delivered (bo qua Shipped)
SET @Err = 0; SET @Ma = NULL; DELETE FROM #Don;
BEGIN TRAN;
BEGIN TRY
    SET @Json = N'[{"ProductID":"' + @P2 + N'","Quantity":1}]';
    INSERT INTO #Don EXEC sp_TaoDonHang @Cust, 4, '10035', @Json, @Ma OUTPUT;
    EXEC sp_CapNhatTrangThaiDon @Ma, 'Delivered';
END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T13', N'Không được nhảy Pending → Delivered', N'50103', CONVERT(NVARCHAR(20), @Err));

-- T14: them san pham vao don da giao
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY EXEC sp_ThemChiTietDonHang @Delivered, @P2, 1; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T14', N'sp_ThemChiTietDonHang từ chối đơn không Pending', N'50007', CONVERT(NVARCHAR(20), @Err));

-- T15: xoa don da giao
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY EXEC sp_XoaDonHang @Delivered; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T15', N'sp_XoaDonHang từ chối đơn không Pending', N'50053', CONVERT(NVARCHAR(20), @Err));

/* ---------- T16: xoa don Pending -> hoan kho, don bien mat ---------- */
SET @Err = 0; SET @Ma = NULL; SET @Ton1b = NULL; SET @Dem = NULL; DELETE FROM #Don;
BEGIN TRAN;
BEGIN TRY
    SET @Json = N'[{"ProductID":"' + @P1 + N'","Quantity":5}]';
    INSERT INTO #Don EXEC sp_TaoDonHang @Cust, 4, '10035', @Json, @Ma OUTPUT;
    EXEC sp_XoaDonHang @Ma;
    SELECT @Ton1b = UnitsInStock FROM Products WHERE ProductID = @P1;
    SELECT @Dem = COUNT(*) FROM Orders WHERE OrderID = @Ma;
END TRY
BEGIN CATCH SELECT @Err = ERROR_NUMBER(), @Msg = ERROR_MESSAGE(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T16', N'sp_XoaDonHang đơn Pending: hoàn tồn kho, đơn bị xóa',
        CONCAT(@Ton1, '|0'),
        CASE WHEN @Err = 0 THEN CONCAT(@Ton1b, '|', @Dem) ELSE CONCAT(@Err, N': ', @Msg) END);

/* ---------- T17: phan quyen in hoa don ---------- */
SET @Err = 0;
BEGIN TRY EXEC sp_InHoaDon @Delivered, @CustKhac; END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T17', N'sp_InHoaDon: khách không xem được hóa đơn của người khác', N'50021', CONVERT(NVARCHAR(20), @Err));

/* ---------- T18: dang ky khach hang + trung email ---------- */
SET @Err = 0; SET @KH = NULL; SET @Role = NULL;
BEGIN TRAN;
BEGIN TRY
    EXEC sp_DangKyKhachHang N'Nguyễn Kiểm Thử', 1, N'kiem.thu.06@example.com', '0901 234 567',
         'pbkdf2_sha256$1$00$00', @KH OUTPUT;
    SELECT @Role = Role FROM Users WHERE CustomerID = @KH;
    EXEC sp_DangKyKhachHang N'Nguyễn Kiểm Thử 2', 1, N'kiem.thu.06@example.com', NULL,
         'pbkdf2_sha256$1$00$00', @X OUTPUT;                     -- phai loi 50044
END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T18', N'sp_DangKyKhachHang: tạo KH-… + tài khoản Customer; trùng email báo lỗi',
        N'KH-|Customer|50044', CONCAT(LEFT(@KH, 3), '|', @Role, '|', @Err));

/* ---------- T19-T20: rang buoc CHECK ---------- */
SET @Err = 0;
BEGIN TRAN;
BEGIN TRY
    INSERT INTO Products (ProductID, ProductName, SubCategoryID, SupplierID, UnitPrice, UnitCost, UnitsInStock)
    VALUES ('TEST-0001', N'Sản phẩm thử', 1, 1, 10, 20, 5);
END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T19', N'CHECK: giá vốn không được lớn hơn giá bán', N'547', CONVERT(NVARCHAR(20), @Err));

SET @Err = 0;
BEGIN TRAN;
BEGIN TRY
    INSERT INTO Orders (OrderID, CustomerID, OrderDate, ShipDate, ShipModeID, PostalCode, Status)
    VALUES ('TEST-0001', @Cust, '2026-01-01', '2026-01-02', 1, '10035', 'Pending');
END TRY
BEGIN CATCH SET @Err = ERROR_NUMBER(); END CATCH;
IF @@TRANCOUNT > 0 ROLLBACK;
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
VALUES ('T20', N'CHECK liên cột: đơn Pending không được có ngày giao', N'547', CONVERT(NVARCHAR(20), @Err));

/* ---------- T21-T24: tim kiem, bao cao, tinh nhat quan KPI ---------- */
INSERT INTO #TK EXEC sp_TimKiemDonHang @Status = 'Delivered', @Trang = 2, @SoDong = 5,
                                       @SapXepTheo = 'TongTien', @ThuTu = 'DESC';
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
SELECT 'T21', N'sp_TimKiemDonHang: trang 2 có 5 dòng, TongSoDong = số đơn Delivered',
       CONCAT('5|', (SELECT COUNT(*) FROM Orders WHERE Status = 'Delivered')),
       CONCAT(COUNT(*), '|', MAX(TongSoDong))
FROM #TK;

INSERT INTO #BC EXEC sp_BaoCaoDoanhThuTheoKy @KieuKy = 'YEAR';
SELECT @TongSP = SUM(TongDoanhThu) FROM #BC;
SELECT @Tong = CAST(SUM(od.Sales) AS DECIMAL(18,2))          -- tinh truc tiep tu bang goc
FROM OrderDetails od INNER JOIN Orders o ON o.OrderID = od.OrderID
WHERE o.Status <> 'Cancelled';
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
SELECT 'T22', N'KPI nhất quán: tổng doanh thu bảng gốc = vw_DoanhThuTheoThang = sp_BaoCaoDoanhThuTheoKy',
       CONCAT(CONVERT(VARCHAR(30), @Tong), ' / ', CONVERT(VARCHAR(30), @Tong)),
       CONCAT(CONVERT(VARCHAR(30), (SELECT SUM(TongDoanhThu) FROM vw_DoanhThuTheoThang)), ' / ',
              CONVERT(VARCHAR(30), @TongSP));

INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
SELECT 'T23', N'fn_TinhTongTienDonHang khớp vw_DonHang.TongTien cho mọi đơn (số đơn lệch)', N'0',
       CONVERT(NVARCHAR(20), COUNT(*))
FROM vw_DonHang v
WHERE dbo.fn_TinhTongTienDonHang(v.OrderID) <> v.TongTien;

INSERT INTO #Top EXEC sp_BaoCaoTopSanPham @Top = 5, @SapXepTheo = 'SOLUONG';
INSERT #KQ (MaTest, NoiDung, MongDoi, ThucTe)
SELECT 'T24', N'sp_BaoCaoTopSanPham: 5 dòng, hạng 1 trùng Câu 9 trong 04_queries.sql',
       CONCAT('5|', (SELECT TOP 1 p.ProductID
                     FROM OrderDetails od
                     INNER JOIN Orders o   ON o.OrderID = od.OrderID
                     INNER JOIN Products p ON p.ProductID = od.ProductID
                     WHERE o.Status <> 'Cancelled'
                     GROUP BY p.ProductID
                     ORDER BY SUM(od.Quantity) DESC, SUM(od.Sales) DESC, p.ProductID)),
       CONCAT((SELECT COUNT(*) FROM #Top), '|',
              (SELECT TOP 1 ProductID FROM #Top ORDER BY TongSoLuong DESC, TongDoanhThu DESC, ProductID));

/* ---------- KET QUA ---------- */
SELECT STT, MaTest, KetQua, NoiDung, MongDoi, ThucTe FROM #KQ ORDER BY STT;
SELECT COUNT(*) AS TongSoTest,
       SUM(CASE WHEN KetQua = 'PASS' THEN 1 ELSE 0 END) AS SoPass,
       SUM(CASE WHEN KetQua = 'FAIL' THEN 1 ELSE 0 END) AS SoFail
FROM #KQ;
GO
