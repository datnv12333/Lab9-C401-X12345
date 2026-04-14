# Báo Cáo Nhóm — Lab Day 09: Multi-Agent Orchestration

**Tên nhóm:** X12345  
**Thành viên:** Nguyễn Văn Đạt
| Tên | Vai trò | Email |
|-----|---------|-------|
| dat | Supervisor Owner | datnv12333@gmail.com |
| dat | Worker Owner | datnv12333@gmail.com |
| dat | MCP Owner | datnv12333@gmail.com |
| dat | Trace & Docs Owner | datnv12333@gmail.com |

**Ngày nộp:** 2026-04-14  
**Repo:** `day09/repo`  
**Độ dài khuyến nghị:** 600–1000 từ

---

## 1. Kiến trúc nhóm đã xây dựng (150–200 từ)

> Mô tả ngắn gọn hệ thống nhóm: bao nhiêu workers, routing logic hoạt động thế nào,
> MCP tools nào được tích hợp. Dùng kết quả từ `docs/system_architecture.md`.

**Hệ thống tổng quan:**

Nhóm X12345 (solo) triển khai pipeline **Supervisor–Worker** trong `graph.py`: `Supervisor` route → `retrieval_worker`/`policy_tool_worker` (có `human_review` placeholder) → `synthesis_worker`. Mỗi câu sinh 1 trace JSON trong `artifacts/traces/` để debug theo bước.

**Routing logic cốt lõi:**
> Mô tả logic supervisor dùng để quyết định route (keyword matching, LLM classifier, rule-based, v.v.)

Supervisor ưu tiên LLM routing khi có key; nếu không có thì fallback keyword. Rule chính: refund/policy/access/emergency → `policy_tool_worker`; P1/escalation/SLA → `retrieval_worker`; `ERR-*` → `human_review`.

**MCP tools đã tích hợp:**
> Liệt kê tools đã implement và 1 ví dụ trace có gọi MCP tool.


- `search_kb`, `get_ticket_info`, `check_access_permission` (mock MCP trong `mcp_server.py`)

Ví dụ trace có MCP: `q15` gọi `get_ticket_info(P1-LATEST)` trong `artifacts/traces/run_20260414_143604_003569.json`.

---

## 2. Quyết định kỹ thuật quan trọng nhất (200–250 từ)

> Chọn **1 quyết định thiết kế** mà nhóm thảo luận và đánh đổi nhiều nhất.
> Phải có: (a) vấn đề gặp phải, (b) các phương án cân nhắc, (c) lý do chọn phương án đã chọn.

**Quyết định:** Thiết kế supervisor theo hướng **LLM-first nhưng bắt buộc có keyword fallback + normalize output theo contract**.

**Bối cảnh vấn đề:**

Nếu LLM route lỗi (thiếu key/format sai) thì pipeline dừng ngay; còn keyword-only thì ổn định nhưng kém linh hoạt và khó chuẩn hoá output.

**Các phương án đã cân nhắc:** Keyword-only vs Hybrid (LLM + fallback + normalize).

**Phương án đã chọn và lý do:**

Chọn **hybrid**: nếu có key thì dùng LLM để route tốt hơn, còn không thì fallback keyword để pipeline vẫn chạy. Normalize giúp đảm bảo route/flags đúng contract để worker downstream không bị vỡ.

**Bằng chứng từ trace/code:**
> Dẫn chứng cụ thể (VD: route_reason trong trace, đoạn code, v.v.)

```
# Code (graph.py): dùng OpenAI nếu có key, lỗi thì fallback keyword
if bool(os.getenv("OPENAI_API_KEY")):
    ... _call_openai_supervisor(...) ...
else:
    decision = _keyword_supervisor_decision(task)

# Trace (q15): có MCP call
"mcp_tools_used": [{"tool": "get_ticket_info", "input": {"ticket_id": "P1-LATEST"}, ...}]
```

---

## 3. Kết quả grading questions (150–200 từ)

> Sau khi chạy pipeline với grading_questions.json (public lúc 17:00):
> - Nhóm đạt bao nhiêu điểm raw?
> - Câu nào pipeline xử lý tốt nhất?
> - Câu nào pipeline fail hoặc gặp khó khăn?

**Tổng điểm raw ước tính:** ~0 / 96 (run hiện tại abstain 10/10)

**Câu pipeline xử lý tốt nhất:**
- ID: `gq07` — Câu hỏi “mức phạt tài chính” không có trong docs, pipeline abstain đúng (record `gq07` trong `artifacts/grading_run.jsonl`).

**Câu pipeline fail hoặc partial:**
- ID: `gq01` — Fail vì `sources=[]` nên abstain; root cause là retrieval/index chưa sẵn, `confidence=0.1` (record `gq01` trong `artifacts/grading_run.jsonl`).

**Câu gq07 (abstain):** Nhóm xử lý thế nào?

Pipeline chỉ trả lời khi có evidence; nếu `sources=[]` thì abstain và set `confidence=0.1`.

**Câu gq09 (multi-hop khó nhất):** Trace ghi được 2 workers không? Kết quả thế nào?

Có. `gq09` đi qua `retrieval_worker` + `policy_tool_worker` + `synthesis_worker` nhưng vẫn abstain vì `sources=[]`, nên không ghép được SLA + access (record `gq09` trong `artifacts/grading_run.jsonl`).

---

## 4. So sánh Day 08 vs Day 09 — Điều nhóm quan sát được (150–200 từ)

> Dựa vào `docs/single_vs_multi_comparison.md` — trích kết quả thực tế.

**Metric thay đổi rõ nhất (có số liệu):**

Day 09 khác biệt rõ nhất ở **observability**: có `route_reason`/`workers_called`. Batch 15 traces: `context recall=87.5% (14/16)`, `avg_confidence=0.617`, `avg_latency=13096ms`, multi-hop hit rate `50% (1/2)` (theo `docs/single_vs_multi_comparison.md`).

**Điều nhóm bất ngờ nhất khi chuyển từ single sang multi-agent:**

Multi-agent không tự động tăng “độ đúng” nếu retrieval không đổi; lợi ích chính là khoanh vùng lỗi nhanh (vd `q13` thiếu `sla_p1_2026.txt`).

**Trường hợp multi-agent KHÔNG giúp ích hoặc làm chậm hệ thống:**

Với câu đơn giản, multi-agent chủ yếu tăng latency; nếu indexing chưa xong thì dễ abstain hàng loạt.

---

## 5. Phân công và đánh giá nhóm (100–150 từ)

> Đánh giá trung thực về quá trình làm việc nhóm.

**Phân công thực tế:**

| Thành viên | Phần đã làm | Sprint |
|------------|-------------|--------|
| Nguyễn Văn Đạt | `graph.py` (supervisor + orchestrator), workers, MCP mock server, trace/eval/docs | 1–4 |

**Điều nhóm làm tốt:**

Làm một mình giúp thống nhất kiến trúc và triển khai nhanh end-to-end.

**Điều nhóm làm chưa tốt hoặc gặp vấn đề về phối hợp:**

Thiếu review chéo và indexing/retrieval chưa ổn định.

**Nếu làm lại, nhóm sẽ thay đổi gì trong cách tổ chức?**

Thêm smoke test “index OK” trước khi chạy grading.

---

## 6. Nếu có thêm 1 ngày, nhóm sẽ làm gì? (50–100 từ)

> 1–2 cải tiến cụ thể với lý do có bằng chứng từ trace/scorecard.

1) Ổn định indexing để collections luôn có data trước grading (hiện `sources=[]` trong `artifacts/grading_run.jsonl`). 2) Thêm retry cho câu multi-hop: chưa kéo được `sla_p1_2026.txt` thì tự động thử lại rồi mới abstain.

---

*File này lưu tại: `reports/group_report.md`*  
*Commit sau 18:00 được phép theo SCORING.md*
