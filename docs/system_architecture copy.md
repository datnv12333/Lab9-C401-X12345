# System Architecture — Lab Day 09

**Nhóm:** ___________  
**Ngày:** 2026-04-14  
**Version:** 1.0

---

## 1. Tổng quan kiến trúc

> Mô tả ngắn hệ thống của nhóm: chọn pattern gì, gồm những thành phần nào.

**Pattern đã chọn:** Supervisor-Worker  
**Lý do chọn pattern này (thay vì single agent):**

- Tách bạch trách nhiệm: supervisor chỉ route, worker chuyên retrieval/policy/synthesis → dễ debug và dễ test độc lập.
- Tăng quan sát (observability): có `route_reason`, `workers_called`, `worker_io_logs`, `history` để truy vết tại sao ra kết quả.
- Dễ mở rộng capability: thêm worker/tool mới mà không phải “nhồi” toàn bộ logic vào một prompt duy nhất.
- Kiểm soát rủi ro: supervisor gắn cờ `risk_high`/`needs_tool`, synthesis có `confidence` để kích hoạt HITL.

---

## 2. Sơ đồ Pipeline

> Vẽ sơ đồ pipeline dưới dạng text, Mermaid diagram, hoặc ASCII art.
> Yêu cầu tối thiểu: thể hiện rõ luồng từ input → supervisor → workers → output.

**Ví dụ (ASCII art):**
```
User Request
     │
     ▼
┌──────────────┐
│  Supervisor  │  ← route_reason, risk_high, needs_tool
└──────┬───────┘
       │
   [route_decision]
       │
  ┌────┴────────────────────┐
  │                         │
  ▼                         ▼
Retrieval Worker     Policy Tool Worker
  (evidence)           (policy check + MCP)
  │                         │
  └─────────┬───────────────┘
            │
            ▼
      Synthesis Worker
        (answer + cite)
            │
            ▼
         Output
```

**Sơ đồ thực tế của nhóm:**

```
User Request (task)
     │
     ▼
┌──────────────────────────┐
│         Supervisor        │
│  - supervisor_mode        │
│  - supervisor_route       │
│  - route_reason           │
│  - risk_high / needs_tool │
└────────────┬─────────────┘
             │
     [route_decision]
             │
   ┌─────────┼───────────────────────────────┐
   │         │                               │
   ▼         ▼                               ▼
Retrieval  Policy/Tool                   Human Review
Worker    Worker                         (placeholder)
 - search KB   - analyze_policy            - auto-approve
 - chunks/src  - call MCP tools            - reroute → retrieval
   │           - policy_result/mcp_used
   └───────────────┬───────────────────────┘
                   │
                   ▼
            Synthesis Worker
        - grounded answer + cite
        - confidence, abstain
                   │
                   ▼
                Output
```

---

## 3. Vai trò từng thành phần

### Supervisor (`graph.py`)

| Thuộc tính | Mô tả |
|-----------|-------|
| **Nhiệm vụ** | Phân loại ý định và điều phối pipeline: chọn worker, gắn cờ rủi ro/HITL, quyết định có cần tool call không. |
| **Input** | `task` (và `history` để hỗ trợ route khi dùng LLM supervisor). |
| **Output** | supervisor_route, route_reason, risk_high, needs_tool |
| **Routing logic** | Ưu tiên LLM supervisor (OpenAI) nếu có API key; nếu lỗi/thiếu key thì fallback sang keyword routing. Chuẩn hoá output route/collections và gắn `supervisor_used_fallback`. |
| **HITL condition** | `risk_high=True` (ví dụ keyword “khẩn cấp/err-*”) hoặc synthesis đặt `hitl_triggered=True` khi `confidence < 0.4`. Node `human_review` hiện là placeholder auto-approve trong lab. |

### Retrieval Worker (`workers/retrieval.py`)

| Thuộc tính | Mô tả |
|-----------|-------|
| **Nhiệm vụ** | Truy vấn ChromaDB/KB theo semantic search để lấy bằng chứng: trả về `retrieved_chunks` và `retrieved_sources`. |
| **Embedding model** | Configurable theo env: `EMBEDDING_PROVIDER=auto` (ưu tiên HF Transformers / Sentence-Transformers / OpenAI). Mặc định ST `all-MiniLM-L6-v2`; OpenAI embedding mặc định `text-embedding-3-small`. |
| **Top-k** | Lấy từ `retrieval_top_k` trong state (mặc định 3). |
| **Stateless?** | Gần như Yes (không giữ state domain giữa các run); có cache embedder trong process để tối ưu tốc độ. |

### Policy Tool Worker (`workers/policy_tool.py`)

| Thuộc tính | Mô tả |
|-----------|-------|
| **Nhiệm vụ** | Phân tích policy/ngoại lệ dựa trên context; khi `needs_tool=True` thì gọi MCP tools để bổ sung dữ liệu (KB/ticket/permission). |
| **MCP tools gọi** | `search_kb`, `get_ticket_info` (và server cũng có `check_access_permission`, `create_ticket`). Các tool call được ghi vào `mcp_tools_used`. |
| **Exception cases xử lý** | Rule-based: Flash Sale, sản phẩm kỹ thuật số (license/subscription), đã kích hoạt/đã dùng, và ghi chú scope theo thời gian (đơn hàng trước 01/02/2026 → v3 không có docs). Có nhánh xử lý lỗi tool call (`MCP_CALL_FAILED`). |

### Synthesis Worker (`workers/synthesis.py`)

| Thuộc tính | Mô tả |
|-----------|-------|
| **LLM model** | Ưu tiên OpenAI `gpt-4o-mini`; fallback Gemini `gemini-1.5-flash`; nếu không gọi được model thì dùng extractive fallback. |
| **Temperature** | 0.1 (low temperature để hạn chế hallucination). |
| **Grounding strategy** | Strict “answer-only-from-context”: xây context từ `retrieved_chunks` + `policy_result`, bắt buộc cite nguồn theo inline `[file]`, ưu tiên liệt kê ngoại lệ trước câu trả lời. |
| **Abstain condition** | Nếu không có `retrieved_chunks` → trả về thông báo “Không đủ thông tin trong tài liệu nội bộ…” và `confidence=0.1`. |

### MCP Server (`mcp_server.py`)

| Tool | Input | Output |
|------|-------|--------|
| search_kb | query, top_k | chunks, sources |
| get_ticket_info | ticket_id | ticket details |
| check_access_permission | access_level, requester_role | can_grant, approvers |
| create_ticket | priority, title, description | ticket_id, status |

---

## 4. Shared State Schema

> Liệt kê các fields trong AgentState và ý nghĩa của từng field.

| Field | Type | Mô tả | Ai đọc/ghi |
|-------|------|-------|-----------|
| task | str | Câu hỏi đầu vào | supervisor đọc |
| supervisor_route | str | Worker được chọn bởi supervisor | supervisor ghi, graph đọc |
| route_reason | str | Lý do route (kèm risk note nếu có) | supervisor ghi |
| risk_high | bool | Cờ rủi ro cao (gợi ý HITL) | supervisor ghi, graph đọc |
| needs_tool | bool | Có cần gọi tool qua MCP không | supervisor ghi, policy_tool đọc |
| hitl_triggered | bool | Đã kích hoạt HITL (pause human review) | synthesis/supervisor ghi, graph đọc |
| hitl_retry_done | bool | Đã retry sau HITL hay chưa | graph ghi |
| retrieval_top_k | Optional[int] | Số lượng chunk cần lấy | supervisor/graph ghi, retrieval đọc |
| retrieval_collections | list | Gợi ý collections cho retrieval/search_kb | supervisor ghi, retrieval/policy_tool đọc |
| retrieved_chunks | list | Evidence từ retrieval/search_kb | retrieval/policy_tool ghi, synthesis đọc |
| retrieved_sources | list | Danh sách nguồn evidence | retrieval ghi, synthesis đọc |
| policy_result | dict | Kết quả phân tích policy + exceptions | policy_tool ghi, synthesis đọc |
| mcp_tools_used | list | Danh sách tool calls đã chạy | policy_tool ghi |
| worker_io_logs | list | Log I/O theo contract của worker | các worker ghi |
| final_answer | str | Câu trả lời cuối | synthesis ghi |
| sources | list | Danh sách nguồn đã cite | synthesis ghi |
| confidence | float | Mức tin cậy (0.0–1.0) | synthesis ghi |
| history | list | Trace dạng text của các bước | graph/workers ghi |
| workers_called | list | Workers đã chạy theo thứ tự | graph/workers ghi |
| latency_ms | Optional[int] | Tổng thời gian xử lý | graph ghi |
| run_id | str | ID của run | graph khởi tạo |
| supervisor_mode | str | Mode supervisor (openai/keyword) | supervisor ghi |
| supervisor_model | str | Model supervisor đã dùng | supervisor ghi |
| supervisor_raw_response | str | Raw response từ LLM supervisor | supervisor ghi |
| supervisor_used_fallback | bool | Có dùng fallback keyword không | supervisor ghi |

---

## 5. Lý do chọn Supervisor-Worker so với Single Agent (Day 08)

| Tiêu chí | Single Agent (Day 08) | Supervisor-Worker (Day 09) |
|----------|----------------------|--------------------------|
| Debug khi sai | Khó — không rõ lỗi ở đâu | Dễ hơn — test từng worker độc lập |
| Thêm capability mới | Phải sửa toàn prompt | Thêm worker/MCP tool riêng |
| Routing visibility | Không có | Có route_reason trong trace |
| Kiểm soát rủi ro | Không rõ điểm chặn | Có `risk_high`, `hitl_triggered`, `human_review` |
| Độ ổn định khi thiếu key | Dễ fail toàn hệ thống | Có fallback keyword + extractive fallback |
| Quan sát & audit | Khó tái hiện | Có `worker_io_logs`, `mcp_tools_used`, `history` |

**Nhóm điền thêm quan sát từ thực tế lab:**

- Fallback keyword giúp hệ thống vẫn chạy được khi chưa cấu hình API keys.
- Worker contract + `worker_io_logs` giúp nhìn rõ input/output từng bước thay vì “một cục” prompt.
- Việc tách `needs_tool` giúp tránh tool call không cần thiết và dễ đo lường usage qua trace.

---

## 6. Giới hạn và điểm cần cải tiến

> Nhóm mô tả những điểm hạn chế của kiến trúc hiện tại.

1. `human_review` hiện là placeholder auto-approve → chưa có HITL thật (approval flow/timeout/escalation).
2. `policy_tool_worker.analyze_policy` đang rule-based, coverage hạn chế → cần mở rộng rules/LLM-based + test cases.
3. MCP client đang gọi in-process mock (`dispatch_tool`) → nên chuyển sang MCP server thật + retry/backoff + auth.
