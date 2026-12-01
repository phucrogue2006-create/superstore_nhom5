"""Catalog of the 12 SQL queries from 04_queries.sql (section 3.3 of assignment).
Provides exact T-SQL text for display & cross-checking, plus SQLite-compatible
equivalent SQL when running in demo SQLite mode.
"""

QUERIES_CATALOG = [
    {
        "id": "Q1",
        "title": "20 dòng bán hàng gần nhất kèm khách hàng, sản phẩm, danh mục, khu vực",
        "techniques": ["JOIN >= 3 bảng (9 bảng)", "ORDER BY", "TOP"],
        "description": "Kết hợp dữ liệu giao dịch OrderDetails/Orders với Customers, Products, SubCategories, Categories và chuỗi địa lý PostalCodes → Cities → States.",
        "tsql": """SELECT TOP (20)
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
ORDER BY o.OrderDate DESC, o.OrderID, od.LineID;""",
        "sqlite": """SELECT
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
ORDER BY o.OrderDate DESC, o.OrderID, od.LineID
LIMIT 20;""",
    },
    {
        "id": "Q2",
        "title": "Khách hàng trung thành (>= 8 đơn không bị hủy) kèm tổng doanh thu",
        "techniques": ["JOIN >= 3 bảng (4 bảng)", "GROUP BY + HAVING", "SUM / COUNT DISTINCT"],
        "description": "WHERE lọc đơn hợp lệ trước khi gom nhóm; HAVING COUNT(DISTINCT o.OrderID) >= 8 lọc nhóm khách hàng có từ 8 đơn trở lên.",
        "tsql": """SELECT
    c.CustomerID, c.CustomerName, sg.SegmentName,
    COUNT(DISTINCT o.OrderID) AS SoDon,
    CAST(SUM(od.Sales) AS DECIMAL(18,2)) AS TongDoanhThu
FROM Customers c
INNER JOIN Segments     sg ON c.SegmentID  = sg.SegmentID
INNER JOIN Orders       o  ON o.CustomerID = c.CustomerID
INNER JOIN OrderDetails od ON od.OrderID   = o.OrderID
WHERE o.Status <> 'Cancelled'
GROUP BY c.CustomerID, c.CustomerName, sg.SegmentName
HAVING COUNT(DISTINCT o.OrderID) >= 8
ORDER BY SoDon DESC, TongDoanhThu DESC;""",
        "sqlite": """SELECT
    c.CustomerID, c.CustomerName, sg.SegmentName,
    COUNT(DISTINCT o.OrderID) AS SoDon,
    ROUND(SUM(od.Sales), 2) AS TongDoanhThu
FROM Customers c
INNER JOIN Segments     sg ON c.SegmentID  = sg.SegmentID
INNER JOIN Orders       o  ON o.CustomerID = c.CustomerID
INNER JOIN OrderDetails od ON od.OrderID   = o.OrderID
WHERE o.Status <> 'Cancelled'
GROUP BY c.CustomerID, c.CustomerName, sg.SegmentName
HAVING COUNT(DISTINCT o.OrderID) >= 8
ORDER BY SoDon DESC, TongDoanhThu DESC;""",
    },
    {
        "id": "Q3",
        "title": "Phân loại con đang lỗ (tổng lợi nhuận âm) trong năm 2025",
        "techniques": ["JOIN >= 3 bảng", "GROUP BY + HAVING", "Lọc nửa mở theo ngày"],
        "description": "Tìm các SubCategory có tổng Profit < 0 trong năm 2025 (thường do chiết khấu sâu).",
        "tsql": """SELECT
    sc.SubCategoryName,
    CAST(SUM(od.Sales)  AS DECIMAL(18,2)) AS DoanhThu,
    CAST(SUM(od.Profit) AS DECIMAL(18,2)) AS LoiNhuan
FROM OrderDetails od
INNER JOIN Orders        o  ON od.OrderID      = o.OrderID
INNER JOIN Products      p  ON od.ProductID    = p.ProductID
INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
WHERE o.Status <> 'Cancelled'
  AND o.OrderDate >= '2025-01-01' AND o.OrderDate < '2026-01-01'
GROUP BY sc.SubCategoryName
HAVING SUM(od.Profit) < 0
ORDER BY LoiNhuan;""",
        "sqlite": """SELECT
    sc.SubCategoryName,
    ROUND(SUM(od.Sales), 2)  AS DoanhThu,
    ROUND(SUM(od.Profit), 2) AS LoiNhuan
FROM OrderDetails od
INNER JOIN Orders        o  ON od.OrderID      = o.OrderID
INNER JOIN Products      p  ON od.ProductID    = p.ProductID
INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
WHERE o.Status <> 'Cancelled'
  AND o.OrderDate >= '2025-01-01' AND o.OrderDate < '2026-01-01'
GROUP BY sc.SubCategoryName
HAVING SUM(od.Profit) < 0
ORDER BY LoiNhuan;""",
    },
    {
        "id": "Q4",
        "title": "Sản phẩm có giá niêm yết cao hơn giá trung bình phân loại con của nó",
        "techniques": ["Truy vấn lồng tương quan (Correlated Subquery)"],
        "description": "So sánh UnitPrice của từng sản phẩm với AVG(UnitPrice) cùng SubCategoryID bằng subquery tương quan.",
        "tsql": """SELECT p.ProductID, p.ProductName, p.UnitPrice,
       (SELECT CAST(AVG(p2.UnitPrice) AS DECIMAL(10,2))
        FROM Products p2 WHERE p2.SubCategoryID = p.SubCategoryID) AS GiaTBPhanLoai
FROM Products p
WHERE p.UnitPrice > (SELECT AVG(p2.UnitPrice)
                     FROM Products p2
                     WHERE p2.SubCategoryID = p.SubCategoryID)
ORDER BY p.SubCategoryID, p.UnitPrice DESC;""",
        "sqlite": """SELECT p.ProductID, p.ProductName, p.UnitPrice,
       (SELECT ROUND(AVG(p2.UnitPrice), 2)
        FROM Products p2 WHERE p2.SubCategoryID = p.SubCategoryID) AS GiaTBPhanLoai
FROM Products p
WHERE p.UnitPrice > (SELECT AVG(p2.UnitPrice)
                     FROM Products p2
                     WHERE p2.SubCategoryID = p.SubCategoryID)
ORDER BY p.SubCategoryID, p.UnitPrice DESC;""",
    },
    {
        "id": "Q5",
        "title": "Khách hàng đã từng mua ít nhất 1 sản phẩm thuộc danh mục 'Technology'",
        "techniques": ["Truy vấn lồng IN (Subquery)"],
        "description": "Dùng IN với subquery JOIN từ Orders đến Categories để lọc khách hàng từng mua nhóm Technology.",
        "tsql": """SELECT c.CustomerID, c.CustomerName, c.Email
FROM Customers c
WHERE c.CustomerID IN (
    SELECT o.CustomerID
    FROM Orders o
    INNER JOIN OrderDetails  od ON od.OrderID      = o.OrderID
    INNER JOIN Products      p  ON od.ProductID    = p.ProductID
    INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
    INNER JOIN Categories    ca ON sc.CategoryID   = ca.CategoryID
    WHERE ca.CategoryName = N'Technology' AND o.Status <> 'Cancelled')
ORDER BY c.CustomerName;""",
        "sqlite": """SELECT c.CustomerID, c.CustomerName, c.Email
FROM Customers c
WHERE c.CustomerID IN (
    SELECT o.CustomerID
    FROM Orders o
    INNER JOIN OrderDetails  od ON od.OrderID      = o.OrderID
    INNER JOIN Products      p  ON od.ProductID    = p.ProductID
    INNER JOIN SubCategories sc ON p.SubCategoryID = sc.SubCategoryID
    INNER JOIN Categories    ca ON sc.CategoryID   = ca.CategoryID
    WHERE ca.CategoryName = 'Technology' AND o.Status <> 'Cancelled')
ORDER BY c.CustomerName;""",
    },
    {
        "id": "Q6",
        "title": "Đơn hàng có giá trị lớn hơn giá trị đơn trung bình",
        "techniques": ["Truy vấn lồng trong FROM (Derived Table)", "Subquery so sánh"],
        "description": "Gộp tổng tiền theo OrderID trước ở bảng dẫn xuất để tránh lỗi fan-out rồi so sánh với AVG.",
        "tsql": """SELECT t.OrderID, t.TongTien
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
ORDER BY t.TongTien DESC;""",
        "sqlite": """SELECT t.OrderID, ROUND(t.TongTien, 2) AS TongTien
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
ORDER BY t.TongTien DESC;""",
    },
    {
        "id": "Q7",
        "title": "Thống kê giá trị đơn hàng theo năm (đủ 5 hàm tổng hợp)",
        "techniques": ["SUM, COUNT, AVG, MAX, MIN", "Derived Table"],
        "description": "Tổng hợp số đơn, tổng doanh thu, giá trị đơn trung bình (AOV), đơn lớn nhất và nhỏ nhất theo từng năm.",
        "tsql": """SELECT
    YEAR(t.OrderDate)                      AS Nam,
    COUNT(*)                               AS SoDon,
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
ORDER BY Nam;""",
        "sqlite": """SELECT
    CAST(strftime('%Y', t.OrderDate) AS INTEGER) AS Nam,
    COUNT(*)                   AS SoDon,
    ROUND(SUM(t.TongTien), 2)  AS TongDoanhThu,
    ROUND(AVG(t.TongTien), 2)  AS GiaTriDonTB,
    ROUND(MAX(t.TongTien), 2)  AS DonLonNhat,
    ROUND(MIN(t.TongTien), 2)  AS DonNhoNhat
FROM (
    SELECT o.OrderID, o.OrderDate, SUM(od.Sales) AS TongTien
    FROM Orders o
    INNER JOIN OrderDetails od ON od.OrderID = o.OrderID
    WHERE o.Status <> 'Cancelled'
    GROUP BY o.OrderID, o.OrderDate
) t
GROUP BY strftime('%Y', t.OrderDate)
ORDER BY Nam;""",
    },
    {
        "id": "Q8",
        "title": "Tỷ lệ hủy đơn theo phương thức vận chuyển",
        "techniques": ["Hàm tổng hợp có điều kiện (SUM CASE)", "COUNT"],
        "description": "Tính tổng số đơn, số đơn Cancelled và tỷ lệ phần trăm hủy theo từng ShipMode.",
        "tsql": """SELECT
    sm.ShipModeName,
    COUNT(*) AS TongSoDon,
    SUM(CASE WHEN o.Status = 'Cancelled' THEN 1 ELSE 0 END) AS SoDonHuy,
    CAST(100.0 * SUM(CASE WHEN o.Status = 'Cancelled' THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS TyLeHuyPhanTram
FROM Orders o
INNER JOIN ShipModes sm ON o.ShipModeID = sm.ShipModeID
GROUP BY sm.ShipModeName
ORDER BY TyLeHuyPhanTram DESC;""",
        "sqlite": """SELECT
    sm.ShipModeName,
    COUNT(*) AS TongSoDon,
    SUM(CASE WHEN o.Status = 'Cancelled' THEN 1 ELSE 0 END) AS SoDonHuy,
    ROUND(100.0 * SUM(CASE WHEN o.Status = 'Cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) AS TyLeHuyPhanTram
FROM Orders o
INNER JOIN ShipModes sm ON o.ShipModeID = sm.ShipModeID
GROUP BY sm.ShipModeName
ORDER BY TyLeHuyPhanTram DESC;""",
    },
    {
        "id": "Q9",
        "title": "Số ngày giao hàng trung bình theo khu vực và phương thức vận chuyển",
        "techniques": ["JOIN >= 3 bảng (6 bảng)", "AVG / MAX", "DATEDIFF"],
        "description": "Tính thời gian giao trung bình (từ OrderDate đến ShipDate) cho các đơn đã Delivered.",
        "tsql": """SELECT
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
ORDER BY r.RegionName, SoNgayGiaoTB;""",
        "sqlite": """SELECT
    r.RegionName,
    sm.ShipModeName,
    COUNT(*) AS SoDon,
    ROUND(AVG(julianday(o.ShipDate) - julianday(o.OrderDate)), 2) AS SoNgayGiaoTB,
    CAST(MAX(julianday(o.ShipDate) - julianday(o.OrderDate)) AS INTEGER) AS LauNhat
FROM Orders o
INNER JOIN ShipModes   sm ON o.ShipModeID = sm.ShipModeID
INNER JOIN PostalCodes pc ON o.PostalCode = pc.PostalCode
INNER JOIN Cities      ci ON pc.CityID    = ci.CityID
INNER JOIN States      st ON ci.StateID   = st.StateID
INNER JOIN Regions     r  ON st.RegionID  = r.RegionID
WHERE o.Status = 'Delivered'
GROUP BY r.RegionName, sm.ShipModeName
ORDER BY r.RegionName, SoNgayGiaoTB;""",
    },
    {
        "id": "Q10",
        "title": "Thống kê tồn kho & giá trị vốn theo nhà cung cấp",
        "techniques": ["LEFT JOIN", "COUNT / SUM CASE", "Tính giá trị tồn kho"],
        "description": "Liệt kê số sản phẩm, số mặt hàng hết hàng (=0), sắp hết (<50) và tổng vốn tồn kho theo nhà cung cấp.",
        "tsql": """SELECT
    s.SupplierName,
    COUNT(p.ProductID) AS SoSanPham,
    SUM(CASE WHEN p.UnitsInStock = 0  THEN 1 ELSE 0 END) AS SoHetHang,
    SUM(CASE WHEN p.UnitsInStock < 50 THEN 1 ELSE 0 END) AS SoSapHetHoacHet,
    CAST(SUM(p.UnitsInStock * p.UnitCost) AS DECIMAL(18,2)) AS GiaTriTonKho
FROM Suppliers s
LEFT JOIN Products p ON p.SupplierID = s.SupplierID
GROUP BY s.SupplierName
ORDER BY GiaTriTonKho DESC;""",
        "sqlite": """SELECT
    s.SupplierName,
    COUNT(p.ProductID) AS SoSanPham,
    SUM(CASE WHEN p.UnitsInStock = 0  THEN 1 ELSE 0 END) AS SoHetHang,
    SUM(CASE WHEN p.UnitsInStock < 50 THEN 1 ELSE 0 END) AS SoSapHetHoacHet,
    ROUND(COALESCE(SUM(p.UnitsInStock * p.UnitCost), 0), 2) AS GiaTriTonKho
FROM Suppliers s
LEFT JOIN Products p ON p.SupplierID = s.SupplierID
GROUP BY s.SupplierName
ORDER BY GiaTriTonKho DESC;""",
    },
    {
        "id": "Q11",
        "title": "Khách hàng 'không hoạt động' — chưa từng đặt đơn nào",
        "techniques": ["Anti-JOIN (LEFT JOIN ... IS NULL)", "JOIN >= 3 bảng"],
        "description": "Dùng LEFT JOIN sang Orders và điều kiện o.OrderID IS NULL để tìm khách hàng chưa phát sinh đơn hàng.",
        "tsql": """SELECT c.CustomerID, c.CustomerName, sg.SegmentName, c.Email
FROM Customers c
INNER JOIN Segments sg ON c.SegmentID  = sg.SegmentID
LEFT JOIN  Orders   o  ON o.CustomerID = c.CustomerID
WHERE o.OrderID IS NULL
ORDER BY c.CustomerName;""",
        "sqlite": """SELECT c.CustomerID, c.CustomerName, sg.SegmentName, c.Email
FROM Customers c
INNER JOIN Segments sg ON c.SegmentID  = sg.SegmentID
LEFT JOIN  Orders   o  ON o.CustomerID = c.CustomerID
WHERE o.OrderID IS NULL
ORDER BY c.CustomerName;""",
    },
    {
        "id": "Q12",
        "title": "Sản phẩm 'không hoạt động' — chưa bán được trong đơn hợp lệ nào",
        "techniques": ["Anti-JOIN (LEFT JOIN ... IS NULL)", "Lọc trạng thái trong ON"],
        "description": "Đặt điều kiện loại đơn Cancelled ngay trong mệnh đề ON để giữ lại sản phẩm chưa từng bán thành công.",
        "tsql": """SELECT p.ProductID, p.ProductName, p.UnitPrice, p.UnitsInStock
FROM Products p
LEFT JOIN (OrderDetails od
           INNER JOIN Orders o ON o.OrderID = od.OrderID AND o.Status <> 'Cancelled')
       ON od.ProductID = p.ProductID
WHERE od.LineID IS NULL
ORDER BY p.UnitsInStock DESC, p.ProductID;""",
        "sqlite": """SELECT p.ProductID, p.ProductName, p.UnitPrice, p.UnitsInStock
FROM Products p
LEFT JOIN OrderDetails od ON od.ProductID = p.ProductID
LEFT JOIN Orders o ON o.OrderID = od.OrderID AND o.Status <> 'Cancelled'
GROUP BY p.ProductID, p.ProductName, p.UnitPrice, p.UnitsInStock
HAVING COUNT(o.OrderID) = 0
ORDER BY p.UnitsInStock DESC, p.ProductID;""",
    },
]
