/* =====================================================================
   01_schema.sql : tao lai database Superstore_Nhom5 tu dau (phien ban dat 3NF)
   CANH BAO: chay file nay se XOA database cu va moi du lieu trong do.
   Thu tu chay: 01_schema -> 02_seed_data -> 03_programmability -> 04_queries
   ===================================================================== */
USE master;
GO
IF DB_ID(N'Superstore_Nhom5') IS NOT NULL
BEGIN
    ALTER DATABASE Superstore_Nhom5 SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE Superstore_Nhom5;
END
GO
CREATE DATABASE Superstore_Nhom5;
GO
USE Superstore_Nhom5;
GO


/* ---------- Nhom danh muc dia ly ----------
   Chuoi phu thuoc: PostalCode -> City -> State -> Region.
   Moi muc tach thanh 1 bang de Orders chi can luu PostalCode (dat 3NF). */
CREATE TABLE Regions (
    RegionID    INT IDENTITY(1,1) CONSTRAINT PK_Regions PRIMARY KEY,
    RegionName  NVARCHAR(20) NOT NULL CONSTRAINT UQ_Regions_Name UNIQUE
);

CREATE TABLE States (
    StateID     INT IDENTITY(1,1) CONSTRAINT PK_States PRIMARY KEY,
    StateName   NVARCHAR(50) NOT NULL CONSTRAINT UQ_States_Name UNIQUE,
    RegionID    INT NOT NULL CONSTRAINT FK_States_Regions REFERENCES Regions(RegionID)
);

/* Cung mot ten thanh pho co the nam o nhieu bang (vd: Springfield, Columbus)
   nen tinh duy nhat la cap (CityName, StateID), khong phai rieng CityName. */
CREATE TABLE Cities (
    CityID      INT IDENTITY(1,1) CONSTRAINT PK_Cities PRIMARY KEY,
    CityName    NVARCHAR(50) NOT NULL,
    StateID     INT NOT NULL CONSTRAINT FK_Cities_States REFERENCES States(StateID),
    CONSTRAINT UQ_Cities_Name_State UNIQUE (CityName, StateID)
);

CREATE TABLE PostalCodes (
    PostalCode  CHAR(5) NOT NULL CONSTRAINT PK_PostalCodes PRIMARY KEY
                CONSTRAINT CK_PostalCodes_Format CHECK (PostalCode LIKE '[0-9][0-9][0-9][0-9][0-9]'),
    CityID      INT NOT NULL CONSTRAINT FK_PostalCodes_Cities REFERENCES Cities(CityID)
);

/* ---------- Nhom danh muc khac (lookup) ---------- */
CREATE TABLE Segments (
    SegmentID   INT IDENTITY(1,1) CONSTRAINT PK_Segments PRIMARY KEY,
    SegmentName NVARCHAR(30) NOT NULL CONSTRAINT UQ_Segments_Name UNIQUE
);

CREATE TABLE ShipModes (
    ShipModeID   INT IDENTITY(1,1) CONSTRAINT PK_ShipModes PRIMARY KEY,
    ShipModeName NVARCHAR(30) NOT NULL CONSTRAINT UQ_ShipModes_Name UNIQUE
);

CREATE TABLE Categories (
    CategoryID   INT IDENTITY(1,1) CONSTRAINT PK_Categories PRIMARY KEY,
    CategoryName NVARCHAR(50) NOT NULL CONSTRAINT UQ_Categories_Name UNIQUE
);

CREATE TABLE SubCategories (
    SubCategoryID   INT IDENTITY(1,1) CONSTRAINT PK_SubCategories PRIMARY KEY,
    CategoryID      INT NOT NULL CONSTRAINT FK_SubCat_Categories REFERENCES Categories(CategoryID),
    SubCategoryName NVARCHAR(50) NOT NULL CONSTRAINT UQ_SubCat_Name UNIQUE
);

CREATE TABLE Suppliers (
    SupplierID   INT IDENTITY(1,1) CONSTRAINT PK_Suppliers PRIMARY KEY,
    SupplierName NVARCHAR(100) NOT NULL CONSTRAINT UQ_Suppliers_Name UNIQUE,
    Email        NVARCHAR(100) NOT NULL CONSTRAINT UQ_Suppliers_Email UNIQUE
                 CONSTRAINT CK_Suppliers_Email CHECK (Email LIKE '_%@_%._%'),
    Phone        VARCHAR(20)   NULL
                 CONSTRAINT CK_Suppliers_Phone CHECK (Phone IS NULL OR Phone NOT LIKE '%[^0-9 +()-]%')
);

/* ---------- Nhom nghiep vu ---------- */
CREATE TABLE Products (
    ProductID     VARCHAR(20)   NOT NULL CONSTRAINT PK_Products PRIMARY KEY,
    ProductName   NVARCHAR(200) NOT NULL,
    SubCategoryID INT NOT NULL CONSTRAINT FK_Products_SubCat REFERENCES SubCategories(SubCategoryID),
    SupplierID    INT NOT NULL CONSTRAINT FK_Products_Suppliers REFERENCES Suppliers(SupplierID),
    UnitPrice     DECIMAL(10,2) NOT NULL CONSTRAINT CK_Products_Price CHECK (UnitPrice > 0),   -- gia ban hien tai
    UnitCost      DECIMAL(10,2) NOT NULL CONSTRAINT CK_Products_Cost  CHECK (UnitCost > 0),    -- gia von hien tai
    UnitsInStock  INT NOT NULL CONSTRAINT DF_Products_Stock DEFAULT 0
                  CONSTRAINT CK_Products_Stock CHECK (UnitsInStock >= 0),
    CONSTRAINT CK_Products_CostPrice CHECK (UnitCost <= UnitPrice)                            -- khong niem yet ban lo
);

CREATE TABLE Customers (
    CustomerID   VARCHAR(10)   NOT NULL CONSTRAINT PK_Customers PRIMARY KEY,
    CustomerName NVARCHAR(100) NOT NULL,
    SegmentID    INT NOT NULL CONSTRAINT FK_Customers_Segments REFERENCES Segments(SegmentID),
    Email        NVARCHAR(100) NOT NULL CONSTRAINT UQ_Customers_Email UNIQUE
                 CONSTRAINT CK_Customers_Email CHECK (Email LIKE '_%@_%._%'),
    Phone        VARCHAR(20) NULL
                 CONSTRAINT CK_Customers_Phone CHECK (Phone IS NULL OR Phone NOT LIKE '%[^0-9 +()-]%')
);

/* Orders chi luu PostalCode; City/State/Region tra qua PostalCodes -> Cities -> States -> Regions.
   Trang thai: Pending -> Shipped -> Delivered; Pending/Shipped -> Cancelled (trigger kiem soat chuyen trang thai). */
CREATE TABLE Orders (
    OrderID     VARCHAR(20)  NOT NULL CONSTRAINT PK_Orders PRIMARY KEY,
    CustomerID  VARCHAR(10)  NOT NULL CONSTRAINT FK_Orders_Customers REFERENCES Customers(CustomerID),
    OrderDate   DATE NOT NULL CONSTRAINT DF_Orders_Date DEFAULT (CAST(GETDATE() AS DATE)),
    ShipDate    DATE NULL,
    ShipModeID  INT  NOT NULL CONSTRAINT FK_Orders_ShipModes REFERENCES ShipModes(ShipModeID),
    PostalCode  CHAR(5) NOT NULL CONSTRAINT FK_Orders_PostalCodes REFERENCES PostalCodes(PostalCode),
    Status      VARCHAR(15) NOT NULL CONSTRAINT DF_Orders_Status DEFAULT 'Pending'
                CONSTRAINT CK_Orders_Status CHECK (Status IN ('Pending','Shipped','Delivered','Cancelled')),
    CONSTRAINT CK_Orders_Dates CHECK (ShipDate IS NULL OR ShipDate >= OrderDate),
    /* Rang buoc lien cot: chua giao thi chua co ngay giao; da giao/dang giao thi phai co ngay giao */
    CONSTRAINT CK_Orders_StatusShipDate CHECK (
           (Status = 'Pending'                AND ShipDate IS NULL)
        OR (Status IN ('Shipped','Delivered') AND ShipDate IS NOT NULL)
        OR  Status = 'Cancelled')
);

/* Bang trung gian: quan he N-N giua Orders va Products.
   - UnitPrice, UnitCostAtSale: gia ban / gia von TAI THOI DIEM BAN (du lieu lich su, khong phu thuoc ProductID).
   - Sales, Profit: cot tinh toan do DBMS quan ly (khong the sua tay -> khong gay di thuong).
   - Khong dung ON DELETE CASCADE: khong cho xoa don co lich su; huy don bang Status = 'Cancelled'. */
CREATE TABLE OrderDetails (
    LineID         INT IDENTITY(1,1) CONSTRAINT PK_OrderDetails PRIMARY KEY,
    OrderID        VARCHAR(20) NOT NULL CONSTRAINT FK_OD_Orders   REFERENCES Orders(OrderID),
    ProductID      VARCHAR(20) NOT NULL CONSTRAINT FK_OD_Products REFERENCES Products(ProductID),
    Quantity       INT NOT NULL CONSTRAINT CK_OD_Qty CHECK (Quantity > 0),
    UnitPrice      DECIMAL(10,2) NOT NULL CONSTRAINT CK_OD_Price CHECK (UnitPrice > 0),
    UnitCostAtSale DECIMAL(12,4) NOT NULL CONSTRAINT CK_OD_Cost  CHECK (UnitCostAtSale > 0),
    Discount       DECIMAL(3,2) NOT NULL CONSTRAINT DF_OD_Discount DEFAULT 0
                   CONSTRAINT CK_OD_Discount CHECK (Discount >= 0 AND Discount <= 1),
    Sales  AS CAST(Quantity * UnitPrice * (1 - Discount) AS DECIMAL(12,2)) PERSISTED,
    Profit AS CAST(Quantity * UnitPrice * (1 - Discount) - Quantity * UnitCostAtSale AS DECIMAL(12,2)) PERSISTED,
    CONSTRAINT UQ_OD_Order_Product UNIQUE (OrderID, ProductID)
);

/* ---------- Dang nhap / phan quyen (diem cong) ----------
   Role: Admin (quan tri), Staff (nhan vien), Customer (khach hang mua tren web).
   - Customer: bat buoc lien ket CustomerID; ten hien thi lay tu Customers (FullName = NULL de tranh luu trung).
   - Admin/Staff: khong lien ket khach hang, bat buoc co FullName. */
CREATE TABLE Users (
    UserID       INT IDENTITY(1,1) CONSTRAINT PK_Users PRIMARY KEY,
    Username     NVARCHAR(100) NOT NULL CONSTRAINT UQ_Users_Username UNIQUE,
    PasswordHash VARCHAR(255)  NOT NULL,                -- luu hash PBKDF2, khong luu mat khau goc
    FullName     NVARCHAR(100) NULL,
    Role         VARCHAR(10)   NOT NULL CONSTRAINT DF_Users_Role DEFAULT 'Customer'
                 CONSTRAINT CK_Users_Role CHECK (Role IN ('Admin','Staff','Customer')),
    CustomerID   VARCHAR(10)   NULL CONSTRAINT FK_Users_Customers REFERENCES Customers(CustomerID),
    IsActive     BIT NOT NULL CONSTRAINT DF_Users_IsActive DEFAULT 1,
    CreatedAt    DATETIME2(0) NOT NULL CONSTRAINT DF_Users_CreatedAt DEFAULT SYSDATETIME(),
    CONSTRAINT CK_Users_RoleCustomer CHECK (
           (Role = 'Customer'          AND CustomerID IS NOT NULL AND FullName IS NULL)
        OR (Role IN ('Admin','Staff')  AND CustomerID IS NULL     AND FullName IS NOT NULL))
);
GO

/* Moi khach hang toi da 1 tai khoan (UNIQUE chi ap dung cho dong co CustomerID) */
CREATE UNIQUE INDEX UX_Users_CustomerID ON Users(CustomerID) WHERE CustomerID IS NOT NULL;

/* ---------- Sequence sinh ma tu dong cho du lieu tao tren web ---------- */
CREATE SEQUENCE dbo.seq_WebOrderNo AS INT START WITH 100001 INCREMENT BY 1;   -- OrderID: WEB-2026-100001
CREATE SEQUENCE dbo.seq_CustomerNo AS INT START WITH 30001  INCREMENT BY 1;   -- CustomerID: KH-30001
GO

/* ---------- Index ho tro tim kiem / loc / bao cao ---------- */
CREATE INDEX IX_Orders_Customer   ON Orders(CustomerID);
CREATE INDEX IX_Orders_OrderDate  ON Orders(OrderDate);
CREATE INDEX IX_Orders_Status     ON Orders(Status);
CREATE INDEX IX_Orders_PostalCode ON Orders(PostalCode);
CREATE INDEX IX_OD_Product        ON OrderDetails(ProductID);
CREATE INDEX IX_Products_SubCat   ON Products(SubCategoryID);
CREATE INDEX IX_Products_Supplier ON Products(SupplierID);
CREATE INDEX IX_Cities_State      ON Cities(StateID);
CREATE INDEX IX_PostalCodes_City  ON PostalCodes(CityID);
GO
