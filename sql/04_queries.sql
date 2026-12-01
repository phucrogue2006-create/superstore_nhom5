/* =====================================================================
   04_queries.sql : 12 cau truy van minh hoa cac ky thuat SQL (muc 3.3 de bai)
   Chay SAU 03_programmability.sql. Tat ca la SELECT (chi doc), khong sua du lieu.

   Bang doi chieu ky thuat:
   | Ky thuat de yeu cau                         | Cau                    |
   |---------------------------------------------|------------------------|
   | JOIN >= 3 bang                              | Q1, Q2, Q9, Q11        |
   | GROUP BY + HAVING                           | Q2, Q3                 |
   | Truy van long (subquery)                    | Q4, Q5, Q6             |
   | Ham tong hop SUM, COUNT, AVG, MAX, MIN      | Q7 (du ca 5), Q8, Q10  |
   | JOIN tim ban ghi "khong hoat dong"          | Q11, Q12               |
   Quy uoc doanh thu: chi tinh don Status <> 'Cancelled' (xem dau file 03).
   ===================================================================== */
USE Superstore_Nhom5;
GO

/* Q1. JOIN 6 bang: 20 dong ban hang gan nhat kem khach hang, san pham, danh muc, khu vuc */
SELECT TOP (20)
    o.OrderID, o.OrderDate, o.Status,
    c.CustomerName,
    p.ProductName, cat.CategoryName,
    od.Quantity, od.UnitPrice, od.Discount, od.Sales,
    st.StateName
FROM Orders o
INNER JOIN Customers     c   ON o.CustomerID    = c.CustomerID
INNER JOIN OrderDetails  od  ON od.OrderID      = o.OrderID
INNER JOIN Products      p   ON od.ProductID    = p.ProductID
INNER JOIN SubCategories sc  ON p.SubCategoryID = sc.SubCategoryID
INNER JOIN Categories    cat ON sc.CategoryID   = cat.CategoryID
INNER JOIN PostalCodes   pc  ON o.PostalCode    = pc.PostalCode
INNER JOIN Cities        ci  ON pc.CityID       = ci.CityID
INNER JOIN States        st  ON ci.StateID      = st.StateID
ORDER BY o.OrderDate DESC, o.OrderID, od.LineID;
GO

/* Q2. GROUP BY + HAVING + JOIN 3 bang: khach hang trung thanh
       (>= 8 don khong bi huy), kem tong doanh thu. */
SELECT
    c.CustomerID, c.CustomerName, sg.SegmentName,
    COUNT(DISTINCT o.OrderID) AS SoDon,
    CAST(SUM(od.Sales) AS DECIMAL(18,2)) AS TongDoanhThu
FROM Customers c
INNER JOIN Segments     sg ON c.SegmentID  = sg.SegmentID
INNER JOIN Orders       o  ON o.CustomerID = c.CustomerID
INNER JOIN OrderDetails od ON od.OrderID   = o.OrderID
WHERE o.Status <> 'Cancelled'                 -- WHERE loc tung dong TRUOC khi nhom
GROUP BY c.CustomerID, c.CustomerName, sg.SegmentName
HAVING COUNT(DISTINCT o.OrderID) >= 8         -- HAVING loc tung nhom SAU khi nhom
ORDER BY SoDon DESC, TongDoanhThu DESC;
GO

/* Q3. GROUP BY + HAVING: phan loai con dang LO (tong loi nhuan am) trong nam 2025 */
SELECT
    sc.SubCategoryName,
    CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS DoanhThu,
    CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS LoiNhuan
FROM OrderDetails od
INNER JOIN Orders        o  ON od.OrderID      = o.OrderID
INNER JOIN Products      p  ON od.ProductID    = p.ProductID
INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
WHERE o.Status <> 'Cancelled'
  AND o.OrderDate >= '2025-01-01' AND o.OrderDate < '2026-01-01'   -- khoang nua mo [dau ky, dau ky sau)
GROUP BY sc.SubCategoryName
HAVING SUM(od.Profit) < 0
ORDER BY LoiNhuan;
GO

/* Q4. Subquery tuong quan: san pham co gia niem yet CAO HON gia trung binh cua phan loai con cua no */
SELECT p.ProductID, p.ProductName, p.UnitPrice,
       (SELECT CAST(AVG(p2.UnitPrice) AS DECIMAL(10,2))
        FROM Products p2 WHERE p2.SubCategoryID = p.SubCategoryID) AS GiaTBPhanLoai
FROM Products p
WHERE p.UnitPrice > (SELECT AVG(p2.UnitPrice)
                     FROM Products p2
                     WHERE p2.SubCategoryID = p.SubCategoryID)
ORDER BY p.SubCategoryID, p.UnitPrice DESC;
GO

/* Q5. Subquery IN: khach hang DA TUNG mua it nhat 1 san pham thuoc danh muc 'Technology' */
SELECT c.CustomerID, c.CustomerName, c.Email
FROM Customers c
WHERE c.CustomerID IN (
    SELECT o.CustomerID
    FROM Orders o
    INNER JOIN OrderDetails  od ON od.OrderID      = o.OrderID
    INNER JOIN Products      p  ON od.ProductID    = p.ProductID
    INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
    INNER JOIN Categories    ca ON sc.CategoryID   = ca.CategoryID
    WHERE ca.CategoryName = N'Technology' AND o.Status <> 'Cancelled')
ORDER BY c.CustomerName;
GO

/* Q6. Subquery trong FROM (bang dan xuat): don hang co gia tri LON HON gia tri don trung binh.
       Gop tien theo don TRUOC, roi moi so sanh -> tranh dem lap (fan-out). */
SELECT t.OrderID, t.TongTien
FROM (
    SELECT o.OrderID, SUM(od.Sales) AS TongTien
    FROM Orders o
    INNER JOIN OrderDetails od ON od.OrderID = o.OrderID
    WHERE o.Status <> 'Cancelled'
    GROUP BY o.OrderID
) t
WHERE t.TongTien > (
    SELECT AVG(x.TongTien)
    FROM (SELECT od.OrderID, SUM(od.Sales) AS TongTien
          FROM OrderDetails od
          INNER JOIN Orders o ON o.OrderID = od.OrderID
          WHERE o.Status <> 'Cancelled'
          GROUP BY od.OrderID) x)
ORDER BY t.TongTien DESC;
GO

/* Q7. Du 5 ham tong hop SUM, COUNT, AVG, MAX, MIN: thong ke gia tri don theo nam.
       AOV (gia tri don trung binh) = tong tien / so don -> tinh tren grain DON HANG (bang dan xuat). */
SELECT
    YEAR(t.OrderDate)                    AS Nam,
    COUNT(*)                             AS SoDon,
    CAST(SUM(t.TongTien) AS DECIMAL(18,2)) AS TongDoanhThu,
    CAST(AVG(t.TongTien) AS DECIMAL(18,2)) AS GiaTriDonTB,
    CAST(MAX(t.TongTien) AS DECIMAL(18,2)) AS DonLonNhat,
    CAST(MIN(t.TongTien) AS DECIMAL(18,2)) AS DonNhoNhat
FROM (
    SELECT o.OrderID, o.OrderDate, SUM(od.Sales) AS TongTien
    FROM Orders o
    INNER JOIN OrderDetails od ON od.OrderID = o.OrderID
    WHERE o.Status <> 'Cancelled'
    GROUP BY o.OrderID, o.OrderDate
) t
GROUP BY YEAR(t.OrderDate)
ORDER BY Nam;
GO

/* Q8. Ty le huy don theo phuong thuc van chuyen.
       Tu so = so don Cancelled; Mau so = TAT CA don cua phuong thuc do (ghi ro mau so). */
SELECT
    sm.ShipModeName,
    COUNT(*) AS TongSoDon,
    SUM(CASE WHEN o.Status = 'Cancelled' THEN 1 ELSE 0 END) AS SoDonHuy,
    CAST(100.0 * SUM(CASE WHEN o.Status = 'Cancelled' THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS TyLeHuyPhanTram
FROM Orders o
INNER JOIN ShipModes sm ON o.ShipModeID = sm.ShipModeID
GROUP BY sm.ShipModeName
ORDER BY TyLeHuyPhanTram DESC;
GO

/* Q9. JOIN 5 bang + AVG: so ngay giao hang trung binh theo khu vuc va phuong thuc van chuyen
       (chi don Delivered, vi chi don nay moi co thoi gian giao hoan chinh). */
SELECT
    r.RegionName,
    sm.ShipModeName,
    COUNT(*) AS SoDon,
    CAST(AVG(1.0 * DATEDIFF(DAY, o.OrderDate, o.ShipDate)) AS DECIMAL(5,2)) AS SoNgayGiaoTB,
    MAX(DATEDIFF(DAY, o.OrderDate, o.ShipDate)) AS LauNhat
FROM Orders o
INNER JOIN ShipModes   sm ON o.ShipModeID = sm.ShipModeID
INNER JOIN PostalCodes pc ON o.PostalCode = pc.PostalCode
INNER JOIN Cities      ci ON pc.CityID    = ci.CityID
INNER JOIN States      st ON ci.StateID   = st.StateID
INNER JOIN Regions     r  ON st.RegionID  = r.RegionID
WHERE o.Status = 'Delivered'
GROUP BY r.RegionName, sm.ShipModeName
ORDER BY r.RegionName, SoNgayGiaoTB;
GO

/* Q10. Nha cung cap: so san pham, so san pham sap het/het hang, gia tri ton kho theo gia von */
SELECT
    s.SupplierName,
    COUNT(p.ProductID) AS SoSanPham,
    SUM(CASE WHEN p.UnitsInStock = 0  THEN 1 ELSE 0 END) AS SoHetHang,
    SUM(CASE WHEN p.UnitsInStock < 50 THEN 1 ELSE 0 END) AS SoSapHetHoacHet,
    CAST(SUM(p.UnitsInStock * p.UnitCost) AS DECIMAL(18,2)) AS GiaTriTonKho
FROM Suppliers s
LEFT JOIN Products p ON p.SupplierID = s.SupplierID
GROUP BY s.SupplierName
ORDER BY GiaTriTonKho DESC;
GO

/* Q11. "KHONG HOAT DONG" - LEFT JOIN ... IS NULL: khach hang CHUA TUNG dat don nao
        (anti-join; INNER JOIN se lam mat dung nhung khach nay). */
SELECT c.CustomerID, c.CustomerName, sg.SegmentName, c.Email
FROM Customers c
INNER JOIN Segments sg ON c.SegmentID  = sg.SegmentID
LEFT JOIN  Orders   o  ON o.CustomerID = c.CustomerID
WHERE o.OrderID IS NULL
ORDER BY c.CustomerName;
GO

/* Q12. "KHONG HOAT DONG": san pham CHUA BAN DUOC trong don hop le nao.
        Dieu kien loai don huy dat trong ON (khong dat o WHERE) de giu dung LEFT JOIN. */
SELECT p.ProductID, p.ProductName, p.UnitPrice, p.UnitsInStock
FROM Products p
LEFT JOIN (OrderDetails od
           INNER JOIN Orders o ON o.OrderID = od.OrderID AND o.Status <> 'Cancelled')
       ON od.ProductID = p.ProductID
WHERE od.LineID IS NULL
ORDER BY p.UnitsInStock DESC, p.ProductID;
GO
