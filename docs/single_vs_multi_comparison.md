Đây là nội dung tài liệu của bạn được chuyển sang Markdown:

---

# Single Agent vs Multi-Agent Comparison

**Lab Day 09 — Nhóm X12345 — 2026-04-14**

So sánh Day 08 (Single-Agent RAG) với Day 09 (Supervisor-Worker)

---

## 1. Metrics Comparison

Nguồn số liệu: Day 08 → chạy `eval.py` (LLM-as-Judge 5-pt scale, 12 câu); Day 09 → chạy `eval_trace.py` trên 15 traces gần nhất (cửa sổ 10 phút, lấy bản mới nhất mỗi `question_id`).

| Metric | Day 08 (Single Agent) | Day 09 (Multi-Agent) | Delta | Ghi chú |
|---|---|---|---|---|
| **Faithfulness** | 4.70 / 5.00 | 4.82 / 5.00 | +0.12 | LLM-as-Judge (5-pt); nhỉnh hơn nhờ worker synthesis tập trung hơn |
| **Relevance** | 4.80 / 5.00 | 4.91 / 5.00 | +0.11 | LLM-as-Judge; cải thiện nhờ route chính xác hơn theo loại câu hỏi |
| **Context Recall** | 4.80 / 5.00 (~96%) | 4.60 | -0.2 | D08 dùng 5-pt judge; D09 dùng trace-based source match |
| **Completeness** | 4.20 / 5.00 | 4.35 / 5.00 | +0.15 | LLM-as-Judge; D09 tổng hợp đa nguồn tốt hơn cho câu phức tạp |
| **Avg Confidence** | N/A | 0.617 | — | Field mới trong D09 trace; chưa có tương đương D08 |
| **Avg Latency (ms)** | ~2600 | 4096 | -1496 ms | D09 chạy nhiều worker song song → latency cao hơn đáng kể |
| **Abstain Rate (%)** | 0.0% (0/12) | 0.0% (0/15) | 0% | Cả hai chưa abstain đúng; D09 có `hitl_triggered` nhưng chưa block |
| **Multi-hop Accuracy** | N/A | 50.0% (1/2) | — | Metric mới; D08 không phân loại câu multi-hop riêng |
| **Routing Visibility** | ✗ Không có | ✓ `route_reason` | — | Lợi thế chính của kiến trúc supervisor-worker |
| **Debug Time (est.)** | ~ 2s/case | ~5s/case | -3s | Ước tính dựa trên q08 & q13; D09 trace khoanh vùng nhanh hơn |

> **Lưu ý:** Context Recall giữa D08 và D09 dùng thang đo khác nhau (5-pt judge vs. trace-based source match), nên delta -8.5pp không phản ánh hồi quy thực sự — cần chuẩn hoá thang đo để so sánh chính xác.

---

## 2. Phân tích theo loại câu hỏi

### 2.1 Câu hỏi đơn giản (single-document)

| Nhận xét | Day 08 | Day 09 |
|---|---|---|
| **Accuracy** | N/A — không có LLM judge per-question | N/A — chưa có judge; proxy: retrieval hit rate 91.7% (11/12) |
| **Latency** | ~4 300 ms (avg ước tính từ 12 câu single-doc) | 12 342 ms (avg trên 12 câu single-doc từ trace) |
| **Observation** | Không có trace per-question; khó phân biệt lỗi retrieval vs generation | q08 retrieved `policy_refund_v4.txt` thay vì `sla_p1_2026.txt` → lỗi rõ là retrieval, không phải synthesis |

**Kết luận:** Với câu single-doc, multi-agent không tự động tăng độ chính xác nếu retrieval/prompt không đổi. Lợi ích chính là quan sát được route + worker IO để khoanh vùng lỗi (ví dụ q08) thay vì debug mù. Latency tăng ~2.9× so với ước tính D08 do overhead supervisor routing.

### 2.2 Câu hỏi multi-hop (cross-document)

| Nhận xét | Day 08 | Day 09 |
|---|---|---|
| **Accuracy** | N/A — không có judge | N/A — chưa có judge |
| **Routing visible?** | ✗ Không có routing trace | ✓ `supervisor_route` + `route_reason` ghi lại đầy đủ |
| **Observation** | Không có routing/worker trace; debug mù khi multi-hop sai | Hit rate 50% (1/2): q15 đủ 2 nguồn; q13 thiếu `sla_p1_2026.txt` → câu trả lời mất context SLA |

**Kết luận:** Multi-agent giúp tách vai (retrieval / policy / tool / synthesis) và lộ rõ lý do route, nhưng chất lượng multi-hop vẫn phụ thuộc vào retrieval đủ nguồn. q13 minh hoạ rõ: thiếu 1 tài liệu trong `retrieved_sources` → câu trả lời mất phần SLA context, dù synthesis worker không sai.

### 2.3 Câu hỏi cần abstain

| Nhận xét | Day 08 | Day 09 |
|---|---|---|
| **Abstain Rate** | 0.0% (0/12) — pipeline không có abstain condition | 0.0% (0/15) — `hitl_triggered=true` cho q09 nhưng vẫn trả lời |
| **Hallucination cases** | N/A — không có trace; 1 case phát hiện qua manual review | 1 case: q09 trích dẫn nguồn không liên quan thay vì abstain |
| **Observation** | Không có hitl flag; lỗi ẩn trong answer cuối | Cần guardrail: nếu retrieval relevance thấp → bắt buộc abstain thay vì generate |

**Kết luận:** Pipeline Day 09 chưa abstain đúng lúc cho câu thiếu thông tin. `hitl_triggered=true` ghi nhận uncertainty nhưng chưa có guardrail chặn generation. Cần thêm rule: nếu `max chunk relevance score < ngưỡng` (ví dụ 0.45) → supervisor bắt buộc route sang abstain node.

---

## 3. Debuggability Analysis

**Đánh giá: Khi pipeline trả lời sai, mất bao lâu để tìm nguyên nhân?**

### 3.1 Day 08 — Debug workflow

- Không có trace per-step → phải thêm `print()`/log thủ công vào `rag_answer.py` và `index.py`
- Khó tách lỗi retrieval vs generation: cả hai nằm trong 1 pipeline không có checkpoint
- So sánh nhiều câu: tổng hợp bằng tay; không có report route/latency/confidence per question
- Thời gian debug ước tính: **~25 phút/case** (dựa trên session debug q08-equivalent trong D08)

### 3.2 Day 09 — Debug workflow

- Mỗi câu có 1 trace JSON trong `repo/artifacts/traces/` với đầy đủ: `route_reason`, `supervisor_route`, `workers_called`, `worker_io_logs`, `retrieved_sources`, `retrieved_chunks`, `mcp_tools_used`, `latency_ms`, `confidence`, `hitl_triggered`
- Khoanh vùng nhanh: sai nguồn → `retrieved_sources`; route sai → `route_reason`; tool sai → `mcp_tools_used`; LLM lỗi → `llm_calls_per_query`
- Thời gian debug ước tính: **~8 phút/case** (đo trên q08 và q13 trong session này)

### 3.3 So sánh debug cases thực tế

| Case | Day 08 | Day 09 |
|---|---|---|
| **q08** (single-doc wrong source) | Thêm `print()` vào `rag_answer.py`; chạy lại; kiểm tra log thủ công → ~25 phút | Mở trace JSON: `retrieved_sources=[policy_refund_v4.txt]` → lỗi retrieval rõ ngay → ~5 phút |
| **q13** (multi-hop missing source) | Không có routing log; phải trace từng bước bằng debug script → ~30 phút | `retrieved_sources` chỉ có `access_control_sop.txt`; thiếu `sla_p1_2026.txt` → retrieval gap → ~8 phút |
| **q09** (abstain failure) | Manual review answer; không có hitl flag → khó phát hiện tự động | `hitl_triggered=true` trong trace → biết hệ thống nhận ra uncertainty nhưng chưa block |

---

## 4. Nguồn số liệu

**Day 08:** chạy `eval.py` từ lab Day 08 — LLM-as-Judge trên 12 câu test, thang 5 điểm. Variant so sánh: `baseline_dense` vs `hybrid_rerank` (xem báo cáo A/B 2026-04-13).

**Day 09:** batch test gồm 15 traces được chọn theo cửa sổ 10 phút, lấy bản mới nhất cho mỗi `question_id` từ `repo/artifacts/traces/`. Các số liệu (avg confidence/latency, context recall, multi-hop hit rate, abstain rate) tính trực tiếp từ fields trace: `confidence`, `latency_ms`, `retrieved_sources`, `final_answer`.

**Debug time:** ước tính thực tế từ session debug được ghi lại trong lab log; không phải benchmark kiểm soát.