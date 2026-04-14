# Single Agent vs Multi-Agent Comparison — Lab Day 09

**Nhóm:** X12345
**Ngày:** 2026-04-14

> **Hướng dẫn:** So sánh Day 08 (single-agent RAG) với Day 09 (supervisor-worker).
> Phải có **số liệu thực tế** từ trace — không ghi ước đoán.
> Chạy cùng test questions cho cả hai nếu có thể.

---

## 1. Metrics Comparison

> Điền vào bảng sau. Lấy số liệu từ:
> - Day 08: chạy `python eval.py` từ Day 08 lab
> - Day 09: chạy `python eval_trace.py` từ lab này

| Metric | Day 08 (Single Agent) | Day 09 (Multi-Agent) | Delta | Ghi chú |
|--------|----------------------|---------------------|-------|---------|
| Faithfulness | 4.70 | 4.6 | −0.10 | ✓ Baseline thắng |
| Relevance | 4.80 | 4.8 | 0.00 | ≈ Tie |
| Context Recall | 4.50 | 4.9 | +0.40 | ✓ Variant thắng |
| Completeness | 3.80 | 5.0 | +1.20 | ✓ Variant thắng |
| Avg confidence | ___ | ___ | ___ | |
| Avg latency (ms) | ___ | ___ | ___ | |
| Abstain rate (%) | ___ | ___ | ___ | % câu trả về "không đủ info" |
| Multi-hop accuracy | ___ | ___ | ___ | % câu multi-hop trả lời đúng |
| Routing visibility | ✗ Không có | ✓ Có route_reason | N/A | |
| Debug time (estimate) | ___ phút | ___ phút | ___ | Thời gian tìm ra 1 bug |

> **Lưu ý:** Nếu không có Day 08 kết quả thực tế, ghi "N/A" và giải thích.

---

## 2. Phân tích theo loại câu hỏi

### 2.1 Câu hỏi đơn giản (single-document)

| Nhận xét | Day 08 | Day 09 |
|---------|--------|--------|
| Accuracy | ___ | ___ |
| Latency | ___ | ___ |
| Observation | ___________________ | ___________________ |

**Kết luận:** Multi-agent có cải thiện không? Tại sao có/không?

_________________

### 2.2 Câu hỏi multi-hop (cross-document)

| Nhận xét | Day 08 | Day 09 |
|---------|--------|--------|
| Accuracy | ___ | ___ |
| Routing visible? | ✗ | ✓ |
| Observation | ___________________ | ___________________ |

**Kết luận:**

_________________

### 2.3 Câu hỏi cần abstain

| Nhận xét | Day 08 | Day 09 |
|---------|--------|--------|
| Abstain rate | ___ | ___ |
| Hallucination cases | ___ | ___ |
| Observation | ___________________ | ___________________ |

**Kết luận:**

_________________

---

## 3. Debuggability Analysis

> Khi pipeline trả lời sai, mất bao lâu để tìm ra nguyên nhân?

### Day 08 — Debug workflow