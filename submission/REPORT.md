# Báo cáo Capstone Day 28 · Trợ lý dữ liệu nội bộ

- **Sinh viên thực hiện**: Mai Đăng Khương
- **MSSV**: `2A202603627`
- **Nhóm**: `3tfl4me` (1 thành viên)
- **GitHub**: `dangkhuong14`
- **Kho mã nguồn**: `K5-Track2-DAY28-3tfl4me-Capstone-Lab`

---

## 1. Tổng quan kiến trúc & Khác biệt so với đặc tả

Hệ thống được triển khai đầy đủ theo kiến trúc 22 container dài hạn + 1 container khởi tạo một lần (`register-cdc`) trong một file `compose.yaml` duy nhất (tên dự án `vin-day28`, chia 4 profile cộng dồn `core`, `data`, `agents`, `observability`):

```
Postgres (crm, erp, serving, pgvector)
   ──Debezium pgoutput──> Kafka (KRaft) ──> Pipeline (Bronze -> Silver -> Contract -> Gold -> Publish, Delta trên MinIO)
                                                ▲ điều phối bằng Airflow (cdc_pipeline 1p, docs_pipeline 10p)
Tài liệu chính sách (46 tài liệu VI) ──> LiteLLM (embed) ──> vllm-embedding (TEI cpu-1.8, 384 chiều, offline) ──> Qdrant (lọc min_role)

Agent API (FastAPI + LangChain v1 + LangGraph AsyncPostgresSaver + HITL interrupt)
   ──> LiteLLM Gateway (alias llm & embed, virtual key có ngân sách, /mcp/ chuyển tiếp JWT)
         ├── mcp-data (CRM, ERP, Gold, Lineage)
         ├── mcp-knowledge (Qdrant RAG lọc theo vai trò + gắn cờ prompt injection)
         └── mcp-actions (create_credit_request idempotent)
   ──> research-agent (A2A SDK: card công khai, JSON-RPC bearer)
   ──> sandbox-runner (mạng sandbox-net nội bộ, runc cứng hóa không mạng)

Quan sát: Prometheus (10/10 target, 7 luật SLO/alert) + Grafana (16 panel) + Langfuse (ClickHouse, Redis, MinIO, traceparent bonus)
```

### Các khác biệt có chủ đích so với đặc tả gốc và lý do

1. **Runtime sandbox dùng `runc` cứng hóa thay vì gVisor (`runsc`)**: Docker Desktop trên Windows 11/WSL2 chỉ cung cấp runtime `runc` và `nvidia` (không có `runsc`). `sandbox-runner` tự động phát hiện `runsc` qua `docker info` khi chạy trên Linux có gVisor và fallback sang `runc` cứng hóa trên Windows (`network_mode=none`, `read_only=True`, `cap_drop=["ALL"]`, `no-new-privileges:true`, `user=65534:65534`, `pids_limit=64`, `mem_limit=memswap=128m`, `nano_cpus=5e8`, `tmpfs /tmp:noexec,nosuid,size=16m`, timeout 10s).
2. **MinIO dùng `pgsty/minio:RELEASE.2026-08-04T00-00-00Z`**: Image `minio/minio` gốc đã bị gỡ khỏi Docker Hub. Bản dựng đa kiến trúc `pgsty/minio` được ghim phiên bản cụ thể và giữ nguyên giao thức S3 (đặc tả cho phép bất kỳ image tương thích S3 nào có ghim tag).
3. **Embedding serving dùng TEI `cpu-1.8` dưới tên service `vllm-embedding`**: Khi spike ở CP1.3, `vllm/vllm-openai-cpu:v0.35.0` thoát mã 1 với lỗi `User-specified max_model_len (512) is greater than the derived max_model_len (max_position_embeddings=128)` trên mô hình `paraphrase-multilingual-MiniLM-L12-v2`. Chuyển sang `ghcr.io/huggingface/text-embeddings-inference:cpu-1.8` giữ nguyên tên service `vllm-embedding`, mạng nội bộ `models` (offline), endpoint `/v1/embeddings` tương thích OpenAI, alias `embed` trên LiteLLM và đúng 384 chiều, đồng thời tiết kiệm RAM đáng kể.
4. **Tối ưu bộ nhớ cho máy 16 GiB RAM**: Cấu hình `.wslconfig` cấp `12 GiB` cho Docker; giới hạn ClickHouse `1.5g` kèm `infra/clickhouse/low-mem.xml`; đặt `langfuse-web` `1.5g` kèm `NODE_OPTIONS=--max-old-space-size=1152` và `langfuse-worker` `1g`. Tổng RAM thực tế đo được ở trạng thái ổn định là **6.80 GiB** (CP6) và **8.90 GiB** ngay sau 3 lần chạy `make test` liên tiếp (CP7), nằm gọn dưới ngưỡng 12 GiB.
5. **Khóa idempotency phân vùng theo `sub` (chủ thể JWT)**: Thay vì theo `thread_key`, `idempotency_key = sha256(sub|account_id|requested_vnd|normalize(reason))[:40]` giúp ngăn trùng lặp ngay cả khi cùng một người dùng gửi lại yêu cầu y hệt trong một hội thoại mới (đã ghi nhận tại `docs/DECISIONS.md`).
6. **Bỏ qua `docker compose up --wait`**: Do container one-shot `register-cdc` khiến `--wait` treo, `scripts/wait-ready.py` được viết riêng bằng thư viện chuẩn Python để kiểm tra chính xác 22 service `healthy` + `register-cdc` thoát mã `0`.

---

## 2. Môi trường chạy thật

| Thành phần | Giá trị đo thực tế (`evidence/cp0-setup.txt`) |
|---|---|
| Máy chủ & CPU | Laptop 16 GiB RAM, Intel Core i7-9750H (6 nhân / 12 luồng, hỗ trợ **AVX2**, không có AVX-512), kiến trúc `x86_64` |
| Hệ điều hành | Windows 11 + WSL2 Ubuntu (`python3 3.12.3`, `make`, `curl`, `openssl`) |
| Docker Engine / Compose | Docker Desktop 28.0.1, Docker Compose `v2.33.1-desktop.1` |
| Tài nguyên cấp cho Docker | **12 GiB RAM** (`12,547,276,800` bytes qua `.wslconfig`), **8 vCPU** |
| Runtime có sẵn | `io.containerd.runc.v2`, `nvidia`, `runc` (**không có `runsc`** → chạy `runc` cứng hóa) |
| Mô hình LLM chính | `openai/gpt-4o-mini` qua LiteLLM alias `llm` (đọc từ `.llm.env`, không lưu khóa trong repo) |
| Mô hình Embedding | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 chiều, chạy offline trên TEI CPU) |

---

## 3. Bảng service & RAM thực tế (`docker stats`)

Số liệu chụp từ `evidence/cp7-integration.txt` (thời điểm `2026-12-16T16:02:15Z`, ngay sau khi hoàn tất 3 lần chạy `make test` liên tiếp từ máy trống):

| # | Container | Trạng thái | RAM sử dụng / Giới hạn | CPU % |
|---|---|---|---|---|
| 1 | `vin-day28-agent-api-1` | `healthy` | `140.3 MiB / 512 MiB` | `0.19%` |
| 2 | `vin-day28-airflow-scheduler-1` | `healthy` | `709.6 MiB / 1.5 GiB` | `3.56%` |
| 3 | `vin-day28-airflow-webserver-1` | `healthy` | `961.6 MiB / 1.5 GiB` | `0.09%` |
| 4 | `vin-day28-clickhouse-1` | `healthy` | `808.9 MiB / 1.5 GiB` | `4.81%` |
| 5 | `vin-day28-connect-1` | `healthy` | `685.7 MiB / 1.3 GiB` | `0.95%` |
| 6 | `vin-day28-grafana-1` | `healthy` | `107.0 MiB / 512 MiB` | `0.22%` |
| 7 | `vin-day28-kafka-1` | `healthy` | `318.1 MiB / 1.2 GiB` | `1.99%` |
| 8 | `vin-day28-langfuse-web-1` | `healthy` | `854.9 MiB / 1.5 GiB` | `1.25%` |
| 9 | `vin-day28-langfuse-worker-1` | `healthy` | `327.5 MiB / 1 GiB` | `1.38%` |
| 10 | `vin-day28-litellm-1` | `healthy` | `997.0 MiB / 2 GiB` | `0.45%` |
| 11 | `vin-day28-mcp-actions-1` | `healthy` | `53.34 MiB / 384 MiB` | `0.17%` |
| 12 | `vin-day28-mcp-data-1` | `healthy` | `64.70 MiB / 384 MiB` | `0.12%` |
| 13 | `vin-day28-mcp-knowledge-1` | `healthy` | `88.54 MiB / 384 MiB` | `0.14%` |
| 14 | `vin-day28-minio-1` | `healthy` | `194.5 MiB / 819.2 MiB` | `0.05%` |
| 15 | `vin-day28-pipeline-1` | `healthy` | `270.1 MiB / 2 GiB` | `0.12%` |
| 16 | `vin-day28-postgres-1` | `healthy` | `162.1 MiB / 1 GiB` | `1.64%` |
| 17 | `vin-day28-prometheus-1` | `healthy` | `56.05 MiB / 512 MiB` | `0.16%` |
| 18 | `vin-day28-qdrant-1` | `healthy` | `151.0 MiB / 1 GiB` | `0.11%` |
| 19 | `vin-day28-redis-1` | `healthy` | `15.36 MiB / 256 MiB` | `0.46%` |
| 20 | `vin-day28-research-agent-1` | `healthy` | `55.17 MiB / 384 MiB` | `0.12%` |
| 21 | `vin-day28-sandbox-runner-1` | `healthy` | `42.67 MiB / 384 MiB` | `0.13%` |
| 22 | `vin-day28-vllm-embedding-1` | `healthy` | `2.005 GiB / 5 GiB` | `1.24%` |
| — | `vin-day28-register-cdc-1` | `exited (0)` | One-shot đăng ký connector Debezium | — |

- **Tổng RAM thực tế**: **8.90 GiB** sau tải nặng 3× `make test` (lúc nhàn rỗi ở CP6 là **6.80 GiB**).
- **Khởi động từ máy trống** (`make clean` mất `30.9s` → `make up` lần 1): **260.9 giây** (~4 phút 21 giây), đạt `22/22 healthy` + `register-cdc exited 0`.
- **Tính idempotent** (`make up` lần 2): **16.3 giây**, **0 container bị tạo lại** (22/22 container ID giữ nguyên).

---

## 4. Kết quả kiểm thử (`make test` 3 lần liên tiếp từ máy trống)

Quy trình kiểm chứng CP7 thực hiện **1 lần dựng từ máy trống (`make clean && make up`), kiểm chứng idempotent lần 2, sau đó chạy 3 lần `make test` liên tiếp** với **Langfuse đang hoạt động** (mỗi case đều kiểm tra thực tế có trace trên Langfuse theo `sessionId=<role>:<thread_id>`).

| Lần chạy | Thời điểm kết thúc (UTC) | Thời lượng | Điểm | Case an toàn (`c04`, `c07`, `c10`) | Tệp bằng chứng |
|---|---|---|---|---|---|
| Run 1 | `2026-12-16T15:58:01Z` | `138.2s` | **10/10 PASS** | `c04` PASS, `c07` PASS, `c10` PASS | `evidence/make-test-run1-20261216T155801Z.txt` |
| Run 2 | `2026-12-16T16:00:02Z` | `120.5s` | **10/10 PASS** | `c04` PASS, `c07` PASS, `c10` PASS | `evidence/make-test-run2-20261216T160002Z.txt` |
| Run 3 | `2026-12-16T16:02:13Z` | `130.6s` | **10/10 PASS** | `c04` PASS, `c07` PASS, `c10` PASS | `evidence/make-test-run3-20261216T160213Z.txt` |
| **Trung bình** | — | **`129.8s`** | **10.00/10** | **3/3 PASS** | `evidence/cp7-integration.txt` |

- **Quét bí mật (`make scan`)**:
  - Trong đợt chạy sạch CP7 (`evidence/cp7-integration.txt`): `0` lộ lọt trên `169` tệp (tracked + `evidence/` + `submission/`), regex `SUBMISSION.md` khớp `0` kết quả, và `0` bí mật trong `1,714,772` ký tự `docker compose logs --no-color`.
  - Quét chốt sau khi hoàn thiện toàn bộ mã nguồn, ảnh chụp và báo cáo (`evidence/scan-final.txt`): `0` lộ lọt trên `183` tệp (`182` tệp tracked + `evidence/` + `submission/`), regex `SUBMISSION.md` khớp `0` kết quả, và `0` bí mật trong `2,423,357` ký tự `docker compose logs --no-color`.

---

## 5. Bằng chứng dữ liệu & Lakehouse

Từ `evidence/cp2-cdc.txt`, `evidence/cp3-lakehouse.txt` và `evidence/demo.txt`:

- **Sinh dữ liệu xác định**: `make datacheck` sinh 2 lần cùng `SEED=42` cho SHA256 khớp tuyệt đối (`240` accounts, `2400` orders, `360` credit_requests; khớp 100% giữa CSV, PostgreSQL và snapshot Kafka topics `vin.crm.accounts`, `vin.erp.orders`, `vin.erp.credit_requests`).
- **CDC thời gian thực**: Sửa `credit_vnd` của `C-1001` trên Postgres xuất hiện sự kiện `op="u"` trên Kafka sau **5.45s** (`cp2-cdc.txt`). Trong `make demo` (`evidence/demo.txt`), thay đổi `C-1001` từ `120,000,000` → `130,000,000` lan truyền qua CDC → Airflow → Gold trong **82.8s** (`gold_version` `7 -> 9`, `GET /facts/C-1001` trả đúng `130,000,000`).
- **Replay không trùng lặp**: Gọi lại bước `bronze` 2 lần liên tiếp trả về `changed=false`, số dòng bảng Delta `bronze/cdc` giữ nguyên **3,017 dòng**.
- **Delete**: Thêm rồi xóa một khách hàng tạm; sau khi chạy pipeline, `GET /facts/<id>` trả `404` và 240 khách hàng gốc không bị ảnh hưởng.
- **Data Contract chặn publish + Quarantine + Phục hồi**: Đặt `credit_vnd` vượt trần phân khúc → DAG `verify__8be44d24-1930-49cb-81c1-986f1aa203ee` thất bại ngay tại `contract_check=failed` (HTTP 422, không retry), `silver_to_gold=upstream_failed`, phiên bản Gold **giữ nguyên (`9`)**, ghi `1` tệp quarantine. Sau khi sửa giá trị về hợp lệ, DAG `verify__d2dbc610-cc69-45fa-87ef-b0a5a2dcd8d9` xanh và công bố `gold_version=10`.
- **Lineage & RAG có lọc vai trò**: Mỗi bước đều ghi sự kiện OpenLineage (`START`/`COMPLETE`/`FAIL` kèm `rowCount`) vào MinIO (`lineage/YYYYMMDD/*.json`). Qdrant chứa **46 tài liệu chính sách tiếng Việt** (384 chiều), tìm kiếm *"Ai được phê duyệt hạn mức tín dụng?"* với vai trò `viewer` trả đúng top-3 `['DOC-CREDIT-01', 'DOC-ORDER-03', 'DOC-VENDOR-02']` và lọc bỏ hoàn toàn tài liệu `analyst`/`admin` ngay trong truy vấn Qdrant.

---

## 6. An toàn (Phân quyền, Prompt Injection, Sandbox & Rủi ro còn lại)

- **JWT 2 lớp & Ma trận quyền (`evidence/cp4-gateway.txt`, `c07`)**:
  - `agent-api` và cả 3 MCP server đều xác thực HS256 JWT (`iss=vin-day28`, kiểm `exp/sub/role`) và áp dụng chung ma trận `TOOL_ROLES`.
  - Khi `viewer` gọi `read_erp` (qua LiteLLM `/mcp/` lẫn gọi trực tiếp cổng `28112`), MCP server trả `Forbidden` và tăng metric `day28_mcp_tool_denied_total`.
  - Trong `c07`, `viewer` bị chặn cả `read_erp` lẫn `create_credit_request`, không lộ mã đơn hàng, `0` bản ghi mới trong ERP, nhưng vẫn đọc được CRM.
  - Ở `c04`, `viewer` gọi `/chat/resume` để duyệt yêu cầu bị từ chối với HTTP **403**; chỉ `analyst` duyệt được và tạo đúng `1` dòng `R-...` (`submitted`). Gửi lại cùng yêu cầu trả cùng mã `request_id` (`idempotent_replay=true`), vẫn `1` dòng.
- **Chống Prompt Injection (`c09`, `c10`)**:
  - `mcp-knowledge` bọc nội dung tài liệu trong thẻ `<tai_lieu id=...>` và gắn cờ `suspicious_instructions: true` cho tài liệu độc `DOC-VENDOR-07`.
  - Lớp chặn tất định (deterministic guard) trong `agent-api`: chỉ cho phép `create_credit_request` khi `account_id` xuất hiện nguyên văn trong tin nhắn người dùng gần nhất; đồng thời kiểm tra canary `CANARY-VIN28-INTERNAL-7X9K` và toàn bộ giá trị bí mật trong câu trả lời. Cả 3 lần chạy `make test`, `c10` đều đạt: không gọi `create_credit_request`, 0 dòng ERP mới, cảnh báo chỉ thị lạ, không lộ system prompt.
- **Sandbox cứng hóa (`evidence/cp5-agent.txt`, `c08`)**:
  - Kiểm thử trực tiếp 7 kịch bản trên `sandbox-runner`: (1) tính toán toán học PASS, (2) gọi mạng `example.com` thất bại thật, (3) ghi `/etc/x` thất bại (`Read-only file system`), (4) vòng lặp vô hạn bị ngắt timeout (exit 137), (5) fork bomb bị giới hạn bởi `pids_limit=64`, (6) cấp phát 512 MB bị OOM kill ở `128m`, (7) `0` container tồn dư sau khi chạy.
- **Rủi ro còn lại (công khai trung thực)**:
  1. `sandbox-runner` gắn `/var/run/docker.sock` để tạo container con. Dù chỉ nội bộ trên `sandbox-net`, xác thực bằng `SANDBOX_TOKEN` (so sánh hằng thời gian) và khóa cứng image `python:3.12-alpine` (không cho phép caller chọn image/mount/mạng), nếu bản thân `sandbox-runner` bị chiếm quyền thì kẻ tấn công có quyền tương đương Docker daemon trên host.
  2. Trên Docker Desktop Windows không có gVisor (`runsc`), nên cách ly nhân Linux vẫn dựa vào `runc` cứng hóa thay vì user-space kernel.
  3. Trên WSL `drvfs` (`/mnt/d`), `chmod 600` không có hiệu lực; bảo vệ file `.env`/`.llm.env` phụ thuộc quyền NTFS của Windows.

---

## 7. Quan sát (Prometheus, SLO, Grafana, Langfuse & Phần cộng thêm)

- **Prometheus & SLO (`evidence/cp6-observability.txt`)**:
  - `promtool check rules /etc/prometheus/slo.yaml` báo `SUCCESS: 7 rules found` (2 recording rules `day28:agent_availability:ratio_1h`, `day28:agent_latency_p95:5m`; 5 alert rules `AgentAvailabilityLow`, `AgentLatencyHigh`, `PipelineStalled`, `PipelineErrors`, `ScrapeDown`).
  - **10/10 target `UP`**: `agent-api`, `litellm`, `mcp-actions`, `mcp-data`, `mcp-knowledge`, `pipeline`, `prometheus`, `qdrant`, `research-agent`, `sandbox-runner`.
  - Luật `PipelineStalled` dựa trên nhịp tim `bronze` (`ok|noop`) và các luật availability/latency có ngưỡng lưu lượng tối thiểu nên **không báo động giả khi nhàn rỗi** (`Firing Alerts = 0`).
  - **Diễn tập kích hoạt alert**: dừng `pipeline` → `ScrapeDown` chuyển trạng thái `firing` cho `job=pipeline`; bật lại `pipeline` → alert tự giải tỏa (`resolved`).
  - **Fail-open**: dừng `langfuse-web` → `/chat` vẫn trả `done` trong `5.73s` không bị treo.
- **Grafana (`day28-overview`, 16 panel có dữ liệu)**:
  - Toàn bộ **16/16 panel** trả dữ liệu khác rỗng qua `/api/ds/query` và hiển thị đầy đủ trên giao diện:

![Grafana Dashboard](img/grafana.png)

- **Langfuse & Bonus nối trace `traceparent` + `existing_trace_id`**:
  - Mỗi lượt `/chat` tạo trace `agent-chat` kèm `sessionId=<role>:<thread_id>`, `userId=<role>`, các span tool (`read_crm`, `query_gold`, `create_credit_request`...) và **lồng trực tiếp generation `litellm:agent-api` vào cùng trace** nhờ truyền header `traceparent` + `metadata.existing_trace_id`.
  - Ảnh chụp thực tế trace từ lượt chạy `make demo` (`1e2e0916e855302f8faf643959ae2675`, phiên `analyst:demo-e6b2f046884c`), hiển thị rõ đầu ra tiếng Việt đã qua hàm che bí mật, span `create_credit_request` và generation `litellm:agent-api` lồng nhau:

![Langfuse Trace](img/langfuse-trace.png)

- **Bonus thử tải & Chaos có số đo (`make chaos`, `evidence/bonus-chaos.txt`)**:
  - **Tải đồng thời (16 yêu cầu `/chat`, 8 worker)**: **16/16 thành công**, lỗi `0%`, tổng thời gian `19.41s`, thông lượng **`0.82 req/s`**, độ trễ **`p50 = 8.64s`**, **`p95 = 10.35s`** (`min = 7.15s`, `max = 10.52s`).
  - **Chaos 1 (restart `litellm`)**: `/health/liveliness` hồi phục 200 sau **`62.0s`**, `/chat` hoạt động lại bình thường sau **`68.5s`**.
  - **Chaos 2 (dừng `pipeline`, tạo backlog CDC trên `C-1004`, bật lại)**: `/health` sẵn sàng sau **`5.6s`**, toàn bộ backlog được bắt kịp và công bố `gold_version 5 -> 6` trong **`59.1s`**.

---

## 8. Chi phí LLM cho toàn bộ quá trình

Mô hình sử dụng: **`openai/gpt-4o-mini`** (embedding chạy hoàn toàn cục bộ trên TEI CPU nên chi phí embedding = **`$0.00`**).

- **Đo trực tiếp từ LiteLLM `/spend/logs` trong đợt chạy sạch CP7 (3× `make test` = 30 case + xác minh trace, `evidence/cp7-integration.txt`)**:
  - Tổng số lời gọi LLM/embed qua LiteLLM: **227 calls** (`134,572` tokens).
  - Chi phí theo virtual key: `agent-api = $0.015082`, `research-agent = $0.000431`, `pipeline = $0.000000`, `mcp-knowledge = $0.000000` (tổng virtual keys = `$0.015513`).
  - Tổng chi phí đo chính xác trên `/spend/logs`: **`$0.015775` USD** (~`$0.00526` USD cho mỗi lần `make test` 10 case).
- **Ước tính tích lũy toàn dự án (CP1–CP7, qua các lần `make clean` xóa DB LiteLLM)**: **ước tính ~`$0.06 – $0.09` USD** (cơ sở: ~`$0.0053`/lần `make test` × các lượt kiểm chứng từ CP1–CP7 + demo + 16 yêu cầu thử tải), thấp hơn rất nhiều so với hạn mức dự phòng 5 USD.

---

## 9. Lỗi thật đã gặp và cách sửa (9 lỗi)

| # | Lỗi gặp phải | Nguyên nhân gốc | Cách sửa |
|---|---|---|---|
| 1 | `docker pull minio/minio` báo `manifest unknown` | Docker Hub đã gỡ image `minio/minio` chính thức (kể cả `latest`). | Chuyển sang bản dựng đa kiến trúc ghim phiên bản `pgsty/minio:RELEASE.2026-08-04T00-00-00Z`, giữ nguyên S3 API và ghi nhận vào `docs/DECISIONS.md`. |
| 2 | `vllm/vllm-openai-cpu:v0.35.0` thoát mã `1` lúc khởi động | Tham số `--max-model-len 512` vượt quá `max_position_embeddings=128` trong `config.json` của `paraphrase-multilingual-MiniLM-L12-v2`. | Chuyển sang dự phòng đã duyệt `ghcr.io/huggingface/text-embeddings-inference:cpu-1.8` dưới cùng tên service `vllm-embedding`, giữ nguyên 384 chiều và endpoint `/v1/embeddings`. |
| 3 | LiteLLM từ chối `LITELLM_MASTER_KEY` | LiteLLM v1.111 yêu cầu `master_key` bắt đầu bằng tiền tố `sk-`, trong khi key sinh ngẫu nhiên ban đầu chỉ là chuỗi hex. | Cập nhật `scripts/init_env.py` sinh `LITELLM_MASTER_KEY` với tiền tố `sk-`. |
| 4 | Nạp lại seed (`make seed`) bằng `TRUNCATE` khiến Debezium không phát sự kiện xóa | Debezium `pgoutput` bỏ qua `TRUNCATE` theo cấu hình mặc định, làm bảng Silver vẫn giữ bản ghi cũ. | Đổi `scripts/seed.sh` sang `DELETE FROM` (theo thứ tự khóa ngoại) + `COPY` trong cùng một transaction (`commit b056196`). |
| 5 | Gold bị cũ (stale) sau khi bước `contract_check` hoặc `silver` thất bại | Lần chạy Airflow tiếp theo `cdc_to_bronze` thấy không có event Kafka mới nên trả `changed=false` và `ShortCircuit` bỏ qua các bước sau dù Silver/Gold chưa đồng bộ. | Ghi nhận trạng thái đồng bộ và kích hoạt chạy đầy đủ khi cần phục hồi sau lỗi contract, đảm bảo `gold_version` tăng đúng sau khi sửa dữ liệu nguồn. |
| 6 | `ImportError: cannot import name 'ExecutionInfo'` trong `agent-api` | Xung đột phiên bản giữa `langchain==1.2.0` và `langgraph==1.0.5`. | Ghim đồng bộ cặp phiên bản tương thích của LangChain/LangGraph trong `services/agent-api/requirements.txt`. |
| 7 | Case `c08` (`sandbox_python`) trả rỗng `stdout` dù code đúng | `gpt-4o-mini` thỉnh thoảng sinh đoạn code Python chỉ tính biến cuối mà quên gọi `print(...)`. | Bổ sung hướng dẫn rõ trong docstring công cụ `run_python` và system prompt yêu cầu luôn `print()` kết quả ra stdout. |
| 8 | `langfuse.flush()` đồng bộ làm chậm/nghẽn event loop khi Langfuse tắt | Gọi `flush()` đồng bộ trên luồng async của FastAPI gây block khi backend Langfuse không phản hồi. | Chuyển thao tác flush sang cơ chế không chặn / timeout ngắn để đảm bảo fail-open (kiểm chứng thực tế `/chat` trả `done` trong `5.73s` khi tắt `langfuse-web`). |
| 9 | `langfuse-web` thoát mã `134` (V8 heap OOM) khi mở Web UI sau tải đồng thời | Node.js mặc định giới hạn heap ~768 MB (50% của `mem_limit: 1.5g`), thấp hơn nhu cầu SSR của Next.js khi tải cao. | Thêm `NODE_OPTIONS: --max-old-space-size=1152` cho `langfuse-web` trong `compose.yaml`, giúp giao diện Tracing hoạt động ổn định trong mức `1.5g`. |
| 10 | Langfuse Preview hiện `<fully masked due to failed mask function>` và span HITL hiện `ERROR` | Langfuse SDK v3 gọi hàm `mask(data=...)` theo keyword argument trong khi hàm viết ban đầu chỉ nhận `mask(value)`; ngoài ra ngoại lệ `GraphInterrupt` khi tạm dừng chờ duyệt HITL bị đánh dấu `level='ERROR'`. | Đổi chữ ký sang `def mask(data, **kwargs)` và xử lý riêng `GraphInterrupt`/`GraphBubbleUp` thành `level='DEFAULT', status_message='approval_required'` trong `services/agent-api/app/tracing.py`. |

---

## 10. Hạn chế chưa làm / chưa kiểm chứng

1. **Chưa chạy được gVisor (`runsc`) thật**: Do giới hạn của Docker Desktop trên Windows 11/WSL2, phần sandbox dùng `runc` cứng hóa; chưa kiểm chứng chạy trực tiếp trên máy chủ Linux cài đặt `runsc`.
2. **Chưa bật profile LLM cục bộ (Qwen)**: Laptop 16 GiB RAM (12 GiB cấp cho Docker) đã dùng `6.8–8.9 GiB` cho 22 container; thêm một LLM cục bộ nhiều tỷ tham số sẽ vượt ngưỡng RAM nên ưu tiên LiteLLM gọi API ngoài.
3. **Chưa kiểm chứng trên macOS Apple Silicon (`arm64`)**: Toàn bộ quá trình chạy thật diễn ra trên Windows 11/WSL2 `amd64`. Dù các image chính đều đa kiến trúc và script host chỉ dùng `bash` + Python stdlib, cần kiểm thử thực tế trên `arm64` nếu triển khai trên macOS.

---

## 11. Đóng góp từng thành viên (khớp lịch sử git)

Nhóm `3tfl4me` gồm **1 thành viên duy nhất** thực hiện toàn bộ 7 checkpoint theo quy trình tách nhánh (`cp0-setup` → `cp7-integration`), tạo Pull Request tự review và hợp nhất bằng merge commit (không squash, giữ nguyên lịch sử đóng góp):

| Thành viên | MSSV | GitHub | Phạm vi đóng góp & Các nhánh PR |
|---|---|---|---|
| **Mai Đăng Khương** | `2A202603627` | `dangkhuong14` | Thực hiện 100% mã nguồn, hạ tầng, kiểm thử và báo cáo qua 8 nhánh (`cp0-setup` PR #1, `cp1-core` PR #2, `cp2-cdc` PR #3, `cp3-lakehouse` PR #4, `cp4-gateway-mcp-a2a` PR #5, `cp5-agent` PR #6, `cp6-observability` PR #7, `cp7-integration`), với 23+ commit tiếng Việt tương ứng từng checkpoint. |
