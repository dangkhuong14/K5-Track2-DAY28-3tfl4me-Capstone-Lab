# Quyết định kiến trúc CP0

- Nhóm solo **3tfl4me**: Mai Đăng Khương, MSSV **2A202603627**, phụ trách toàn bộ vai trò.
- Môi trường Windows 11, Docker Desktop và WSL2 Ubuntu; dùng runc được gia cố thay cho gVisor runsc.
- MinIO dùng fork ghim pgsty/minio:RELEASE.2026-08-04T00-00-00Z theo kế hoạch vì image minio/minio đã bị gỡ khỏi Docker Hub.
- CPU AVX2, không có AVX-512: CP1.3 thử vllm-embedding, dự phòng TEI cpu-1.8.
- Laptop 16 GiB: đặt .wslconfig 12 GiB, giới hạn bộ nhớ ClickHouse/Langfuse và dùng Compose profiles. CP0 chỉ cảnh báo nếu Docker có dưới 11 GiB.
- WSL drvfs /mnt/d: ép LF bằng .gitattributes; chmod 600 có thể không tác dụng, quyền truy cập còn phụ thuộc Windows. Dùng named volumes cho các kho dữ liệu có trạng thái.
- Idempotency dựa trên JWT sub: phân vùng khóa theo chủ thể đã xác thực (sub + khóa yêu cầu), tránh xung đột giữa người dùng; chi tiết lưu trữ và vòng đời ở checkpoint tương ứng.

## CP1.3 — Kết quả spike ngày 16/12/2026

- Thử `vllm/vllm-openai-cpu:v0.35.0` trên i7-9750H AVX2 với model mount chỉ đọc, mạng `models` internal, `HF_HUB_OFFLINE=1`, `VLLM_CPU_KVCACHE_SPACE=1`, giới hạn 5 GiB và tham số `--model /models/paraphrase-multilingual-MiniLM-L12-v2 --runner pooling --served-model-name embed --max-model-len 512`. Container thoát mã 1 trước khi phục vụ HTTP. Lỗi chính xác: `User-specified max_model_len (512) is greater than the derived max_model_len (max_position_embeddings=128 or model_max_length=None in model's config.json)`. Không quan sát thấy SIGILL; kết quả này không chứng minh image yêu cầu AVX-512.
- Chọn dự phòng đã duyệt `ghcr.io/huggingface/text-embeddings-inference:cpu-1.8`, giữ tên service `vllm-embedding`, giới hạn 5 GiB, chỉ mạng `models`, offline và mount `./models:/models:ro`. TEI dùng Candle CPU sau khi báo thiếu ONNX; không cần tải thêm ONNX. HTTP server Ready sau khoảng 90 giây, healthcheck curl thành công. Giới hạn đầu vào thực tế của mô hình là 128 token.
- Gọi từ container tạm trên mạng `vin-day28_models`: `POST http://vllm-embedding:8000/v1/embeddings` với `model=embed` trả HTTP 200, `data[0].embedding` có 384 phần tử.
- Profiles của embedding là `data`, `agents`, `observability` vì pipeline tài liệu cũng gọi embed qua LiteLLM. Khi triển khai LiteLLM ở CP1.4 phải dùng cùng ba profile và kết nối mạng `models`.
- Danh sách file được đối chiếu HF API, gồm cả `config_sentence_transformers.json` và `unigram.json`. `make models` lần hai không tải lại; thư mục models được gitignore.
