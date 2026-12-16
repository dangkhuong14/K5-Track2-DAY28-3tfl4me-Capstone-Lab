# Capstone Day 28 · Trợ lý dữ liệu nội bộ — Nhóm `3tfl4me`

Nền tảng **Trợ lý dữ liệu nội bộ** chạy trọn bộ bằng Docker Compose (`vin-day28`, **22 container chạy dài hạn + 1 container one-shot `register-cdc`**): Postgres (CRM/ERP) → Debezium CDC → Kafka → Delta Lakehouse (Bronze/Silver/Contract/Gold/Publish trên MinIO, điều phối bằng Airflow) + Qdrant (lọc theo vai trò) → LiteLLM Gateway (`/v1/*`, `/mcp/`) → 3 MCP server + A2A Research Agent + Sandbox Python cứng hóa → Agent API (LangChain/LangGraph + Postgres checkpointer + duyệt người HITL) → Prometheus + Grafana + Langfuse.

![Tổng quan kiến trúc](assets/diagrams/overview.png)

---

## Hướng dẫn chạy từ máy trống (≤ 10 lệnh)

> **Yêu cầu máy**: Docker + Docker Compose `>= 2.24`, **RAM cấp cho Docker tối thiểu `12 GiB`** (trên Windows/WSL2 đặt `memory=12GB` trong `C:\Users\<user>\.wslconfig` rồi `wsl --shutdown`), `make`, `bash`, `curl`, `openssl`, `python3` (chỉ dùng thư viện chuẩn, không cần `pip install` trên host). Trên Windows, chạy mọi lệnh `make` trong **WSL Ubuntu**.

```bash
# 1. Clone repo công khai
git clone https://github.com/dangkhuong14/K5-Track2-DAY28-3tfl4me-Capstone-Lab.git && cd K5-Track2-DAY28-3tfl4me-Capstone-Lab

# 2. Tạo file .llm.env với API key của bạn (KHÔNG commit file này)
cat <<'EOF' > .llm.env
OPENAI_API_KEY=sk-...
LLM_MODEL=openai/gpt-4o-mini
EOF

# 3. Kiểm tra môi trường (Docker, RAM >= 11 GiB, .llm.env)
make preflight

# 4. Dựng toàn bộ 22 container từ máy trống (tự sinh .env, tải model embedding, build, chờ healthy, bootstrap virtual keys & DAGs)
make up

# 5. Xem trạng thái container
make status

# 6. Chạy bộ kiểm thử chấp nhận 10 case (ghi kết quả vào evidence/make-test-run*.txt)
make test

# 7. Chạy kịch bản demo end-to-end (đổi CRM -> Gold tăng version -> hỏi Agent -> tạo & duyệt yêu cầu -> trace Langfuse)
make demo

# 8. Quét bí mật trong repo, evidence/ và docker compose logs
make scan
```

Lệnh bổ sung: `make verify CP=0..7` (chạy kiểm tra từng chặng), `make chaos` (thử tải 16 luồng + chaos restart LiteLLM/Pipeline), `make datacheck` (kiểm tính xác định bộ sinh dữ liệu), `make stop` (dừng giữ volume), `make clean` (xóa sạch container & volume).

---

## Định dạng `.llm.env` được hỗ trợ

`scripts/render-litellm-config.py` đọc `.llm.env` lúc khởi động LiteLLM (không ghi khóa ra file cấu hình tĩnh) và hỗ trợ linh hoạt:

- **Dùng biến chung**: `LLM_API_KEY=...` kết hợp `LLM_MODEL=<provider>/<model>` (ví dụ `openai/gpt-4o-mini`, `openrouter/anthropic/claude-3.5-haiku`, `anthropic/claude-3-5-haiku-latest`, `gemini/gemini-2.5-flash`).
- **Hoặc chỉ đặt biến nhà cung cấp**: `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY`, hoặc `MISTRAL_API_KEY` (tự chọn model mặc định nếu không khai báo `LLM_MODEL`).
- **Tùy chọn**: `LLM_API_BASE`, `LLM_INPUT_COST_PER_TOKEN`, `LLM_OUTPUT_COST_PER_TOKEN`.

---

## Compose Profiles

Tất cả các profile cộng dồn (`core` được gắn kèm vào các profile cao hơn nên `depends_on` luôn tự giải quyết):

| Profile | Dịch vụ chính |
|---|---|
| `core` | `postgres`, `kafka`, `minio`, `qdrant` |
| `data` | + `connect`, `register-cdc`, `pipeline`, `airflow-webserver`, `airflow-scheduler`, `vllm-embedding`, `litellm` |
| `agents` | + `mcp-data`, `mcp-knowledge`, `mcp-actions`, `research-agent`, `sandbox-runner`, `agent-api` |
| `observability` | + `prometheus`, `grafana`, `clickhouse`, `redis`, `langfuse-web`, `langfuse-worker` |

Mặc định `make up` bật đủ `PROFILES=core,data,agents,observability`. Có thể chạy tập con bằng `make up PROFILES=core,data`.

---

## Bảng cổng (`127.0.0.1` only)

Mọi cổng chỉ bind về `127.0.0.1` (không mở ra LAN). Các service nội bộ (`postgres`, `kafka`, `vllm-embedding`, `sandbox-runner`, `clickhouse`, `redis`, `langfuse-worker`, `airflow-scheduler`) không mở cổng ra host.

| Cổng host | Dịch vụ | Mục đích |
|---|---|---|
| `127.0.0.1:28101` | `agent-api` | REST API trợ lý (`/auth/login`, `/chat`, `/chat/resume`, `/tools/call`, `/threads/{id}`, `/metrics`) |
| `127.0.0.1:28102` | `airflow-webserver` | Airflow UI & REST API (tài khoản `admin` / `$AIRFLOW_ADMIN_PASSWORD`) |
| `127.0.0.1:28103` | `minio` | S3 API (buckets `lake`, `artifacts`, `langfuse`) |
| `127.0.0.1:28104` | `minio` | MinIO Console UI |
| `127.0.0.1:28105` | `grafana` | Grafana Dashboard `day28-overview` (`admin` / `$GRAFANA_ADMIN_PASSWORD`) |
| `127.0.0.1:28106` | `prometheus` | Prometheus UI, Targets (10/10), SLO & Alert Rules |
| `127.0.0.1:28107` | `qdrant` | Qdrant REST API (yêu cầu header `api-key: $QDRANT_API_KEY`) |
| `127.0.0.1:28108` | `litellm` | LiteLLM Gateway (`/v1/chat/completions`, `/v1/embeddings`, `/mcp/`, `/metrics/`) |
| `127.0.0.1:28109` | `langfuse-web` | Langfuse UI & API (`admin@day28.local` / `$LANGFUSE_ADMIN_PASSWORD`) |
| `127.0.0.1:28111` | `research-agent` | A2A Research Agent (`/.well-known/agent-card.json` công khai, JSON-RPC cần `A2A_TOKEN`) |
| `127.0.0.1:28112` | `mcp-data` | MCP Server dữ liệu CRM/ERP/Gold/Lineage (`/mcp`, JWT) |
| `127.0.0.1:28113` | `mcp-knowledge` | MCP Server tài liệu chính sách Qdrant (`/mcp`, JWT + lọc `min_role`) |
| `127.0.0.1:28114` | `mcp-actions` | MCP Server ghi yêu cầu nâng hạn mức idempotent (`/mcp`, JWT) |
| `127.0.0.1:28115` | `connect` | Kafka Connect / Debezium REST API |
| `127.0.0.1:28116` | `pipeline` | Lakehouse Pipeline & Read API (`/facts/{id}`, `/publication`, `/lineage/events`, `/metrics`) |

---

## Thành viên & Vai trò (Nhóm `3tfl4me`)

| Họ tên | MSSV | GitHub | Nhóm | Vai trò |
|---|---|---|---|---|
| Mai Đăng Khương | `2A202603627` | `dangkhuong14` | `3tfl4me` (1 thành viên) | Toàn bộ vai trò: Platform, Data/Lakehouse, Gateway/MCP/A2A, Agent/Sandbox, Observability, Tích hợp & Báo cáo |

Chi tiết xem [TEAM.md](TEAM.md).

---

## Xử lý sự cố nhanh

- **Thiếu RAM / container thoát mã `137` hoặc `134`**: Đảm bảo Docker có `>= 12 GiB` RAM (`docker info --format '{{.MemTotal}}'`). Trên Windows, tạo `C:\Users\<user>\.wslconfig` với `[wsl2]\nmemory=12GB\nprocessors=8\nswap=8GB` rồi chạy `wsl --shutdown`.
- **Lỗi thiếu khóa LLM khi `make up`**: Kiểm tra `.llm.env` tồn tại ở thư mục gốc và có ít nhất một biến khóa hợp lệ (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `LLM_API_KEY`...).
- **Chạy từ thư mục Windows `/mnt/d` trên WSL**: `chmod 600` không có tác dụng trên `drvfs`; giữ nguyên kết thúc dòng LF (đã ép bằng `.gitattributes`).
- **Khởi động lại sạch hoàn toàn**: `make clean && make up` (thời gian đo thực tế từ máy trống khoảng ~4–5 phút).

---

## Tài liệu đặc tả gốc & Báo cáo nộp bài

- **Báo cáo nhóm**: [submission/REPORT.md](submission/REPORT.md) · **Quyết định kiến trúc**: [docs/DECISIONS.md](docs/DECISIONS.md) · **Định nghĩa dữ liệu**: [docs/DATA-DEFINITIONS.md](docs/DATA-DEFINITIONS.md)
- **Đặc tả gốc**: [guides/00-SETUP-LAPTOP.md](guides/00-SETUP-LAPTOP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SERVICES.md](docs/SERVICES.md), [docs/DATA-SPEC.md](docs/DATA-SPEC.md), [docs/API-SPEC.md](docs/API-SPEC.md), [guides/PHASES.md](guides/PHASES.md), [tests/ACCEPTANCE.md](tests/ACCEPTANCE.md), [RUBRIC.md](RUBRIC.md), [SUBMISSION.md](SUBMISSION.md), [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
