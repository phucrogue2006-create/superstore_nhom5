/* =====================================================================
   05_backup_restore.sql : Sao luu & phuc hoi (diem cong cua de bai)
   - Sua @ThuMuc thanh thu muc CO THAT tren may chay SQL Server
     (tai khoan dich vu SQL Server phai co quyen ghi vao thu muc nay).
   - Buoc 3 phuc hoi ra MOT DATABASE KHAC (Superstore_Nhom5_Test) de kiem chung
     ban sao luu dung duoc ma khong dung vao database that.
   ===================================================================== */
USE master;
GO

/* Thu muc sao luu: mac dinh lay thu muc backup cua chinh instance (SQL Server 2019+),
   chay duoc ca tren Windows (C:\Program Files\...\Backup) lan Docker/Linux (/var/opt/mssql/data).
   Muon dung thu muc rieng thi gan truc tiep, vd: N'C:\SQLBackup\' hoac N'/var/opt/mssql/backup/'. */
DECLARE @ThuMuc NVARCHAR(260) = CAST(SERVERPROPERTY('InstanceDefaultBackupPath') AS NVARCHAR(260));
IF @ThuMuc IS NULL OR @ThuMuc = N''
    SET @ThuMuc = CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(260));
IF RIGHT(@ThuMuc, 1) NOT IN (N'\', N'/')
    SET @ThuMuc = @ThuMuc + CASE WHEN CHARINDEX(N'/', @ThuMuc) > 0 THEN N'/' ELSE N'\' END;
PRINT N'Thu muc sao luu: ' + @ThuMuc;
DECLARE @File   NVARCHAR(400) = @ThuMuc + N'Superstore_Nhom5_' + CONVERT(CHAR(8), GETDATE(), 112) + N'.bak';

/* 1. Sao luu toan bo database */
BACKUP DATABASE Superstore_Nhom5
TO DISK = @File
WITH INIT, CHECKSUM, NAME = N'Superstore_Nhom5 - Full Backup';

/* 2. Kiem tra file sao luu co doc duoc khong */
RESTORE VERIFYONLY FROM DISK = @File WITH CHECKSUM;

/* 3. Phuc hoi thu ra database Superstore_Nhom5_Test (dat file vao thu muc du lieu mac dinh) */
DECLARE @DataPath NVARCHAR(260) = CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(260));
DECLARE @LogPath  NVARCHAR(260) = CAST(SERVERPROPERTY('InstanceDefaultLogPath')  AS NVARCHAR(260));
DECLARE @DataFile NVARCHAR(400) = @DataPath + N'Superstore_Nhom5_Test.mdf';
DECLARE @LogFile  NVARCHAR(400) = @LogPath  + N'Superstore_Nhom5_Test_log.ldf';

IF DB_ID(N'Superstore_Nhom5_Test') IS NOT NULL
BEGIN
    ALTER DATABASE Superstore_Nhom5_Test SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE Superstore_Nhom5_Test;
END;

-- Ten logic mac dinh khi CREATE DATABASE la 'Superstore_Nhom5' va 'Superstore_Nhom5_log'
-- (kiem tra bang: RESTORE FILELISTONLY FROM DISK = @File;)
RESTORE DATABASE Superstore_Nhom5_Test
FROM DISK = @File
WITH MOVE N'Superstore_Nhom5'     TO @DataFile,
     MOVE N'Superstore_Nhom5_log' TO @LogFile,
     RECOVERY;

/* 4. Doi chieu so dong giua database that va ban phuc hoi */
SELECT 'Orders' AS Bang,
       (SELECT COUNT(*) FROM Superstore_Nhom5.dbo.Orders)      AS SoDongGoc,
       (SELECT COUNT(*) FROM Superstore_Nhom5_Test.dbo.Orders) AS SoDongPhucHoi
UNION ALL
SELECT 'OrderDetails',
       (SELECT COUNT(*) FROM Superstore_Nhom5.dbo.OrderDetails),
       (SELECT COUNT(*) FROM Superstore_Nhom5_Test.dbo.OrderDetails);
GO

/* 5. (Khi su co that) Phuc hoi de len database chinh - CHI chay khi can:
DECLARE @File NVARCHAR(400) = N'C:\SQLBackup\Superstore_Nhom5_YYYYMMDD.bak';
ALTER DATABASE Superstore_Nhom5 SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
RESTORE DATABASE Superstore_Nhom5 FROM DISK = @File WITH REPLACE, RECOVERY;
ALTER DATABASE Superstore_Nhom5 SET MULTI_USER;
*/
