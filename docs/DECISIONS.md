# Quyết định kiến trúc CP0

- Nhóm solo **3tfl4me**: Mai Đăng Khương, MSSV **2A202603627**, phụ trách toàn bộ vai trò.
- Môi trường Windows 11, Docker Desktop và WSL2 Ubuntu; dùng runc được gia cố thay cho gVisor runsc.
- MinIO dùng fork ghim pgsty/minio:RELEASE.2026-08-04T00-00-00Z theo kế hoạch vì image minio/minio đã bị gỡ khỏi Docker Hub.
- CPU AVX2, không có AVX-512: CP1.3 thử vllm-embedding, dự phòng TEI cpu-1.8.
- Laptop 16 GiB: đặt .wslconfig 12 GiB, giới hạn bộ nhớ ClickHouse/Langfuse và dùng Compose profiles. CP0 chỉ cảnh báo nếu Docker có dưới 11 GiB.
- WSL drvfs /mnt/d: ép LF bằng .gitattributes; chmod 600 có thể không tác dụng, quyền truy cập còn phụ thuộc Windows. Dùng named volumes cho các kho dữ liệu có trạng thái.
- Idempotency dựa trên JWT sub: phân vùng khóa theo chủ thể đã xác thực (sub + khóa yêu cầu), tránh xung đột giữa người dùng; chi tiết lưu trữ và vòng đời ở checkpoint tương ứng.
