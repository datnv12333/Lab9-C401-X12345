# Routing Decisions Log — Lab Day 09

**Nhóm:** X12345 
**Ngày:** 2026-04-14

> **Hướng dẫn:** Ghi lại ít nhất **3 quyết định routing** thực tế từ trace của nhóm.
> Không ghi giả định — phải từ trace thật (`artifacts/traces/`).
>
> Mỗi entry phải có: task đầu vào → worker được chọn → route_reason → kết quả thực tế.

---

## Routing Decision #1

**Task đầu vào:**
> “SLA xử lý ticket P1 là bao lâu?”

**Worker được chọn:** `retrieval_worker`  
**Route reason (từ trace):** `task contains SLA/P1/ticket keyword → retrieval_worker`  
**MCP tools được gọi:** `[]`  
**Workers called sequence:** `retrieval_worker → synthesis_worker`

**Kết quả thực tế:**
- final_answer (ngắn): Retrieval trả về `0 chunks`; bước synthesis trả về lỗi gọi LLM.
- confidence: `0.1`
- Correct routing? Yes

**Nhận xét:** _(Routing này đúng hay sai? Nếu sai, nguyên nhân là gì?)_

Đúng hướng vì câu hỏi cần tra cứu SLA trong KB. Thất bại nằm ở chất lượng/độ phủ dữ liệu (0 chunk) và/hoặc cấu hình LLM ở bước tổng hợp, không phải do routing.

Trace: `artifacts/traces/run_20260414_141326_922479.json`.

---

## Routing Decision #2

**Task đầu vào:**
> “Khách hàng Flash Sale yêu cầu hoàn tiền vì sản phẩm lỗi — được không?”

**Worker được chọn:** `policy_tool_worker`  
**Route reason (từ trace):** `task contains policy/access keyword → policy_tool_worker`  
**MCP tools được gọi:** `search_kb`  
**Workers called sequence:** `retrieval_worker → policy_tool_worker → synthesis_worker`

**Kết quả thực tế:**
- final_answer (ngắn): Policy check xác định `policy_applies: false` và có 1 exception “Flash Sale không được hoàn tiền …”; synthesis lỗi gọi LLM.
- confidence: `0.1`
- Correct routing? Yes

**Nhận xét:**

Đúng hướng vì đây là câu hỏi về “được/không được” theo chính sách. Dù `search_kb` không ra chunk, policy vẫn cho ra kết luận/exception phục vụ trả lời.

Trace: `artifacts/traces/run_20260414_142456_686365.json`.

---

## Routing Decision #3

**Task đầu vào:**
> “Cần cấp quyền Level 3 để khắc phục P1 khẩn cấp. Quy trình là gì?”

**Worker được chọn:** `policy_tool_worker`  
**Route reason (từ trace):** `task contains policy/access keyword → policy_tool_worker | risk_high flagged`  
**MCP tools được gọi:** `search_kb`, `get_ticket_info`  
**Workers called sequence:** `retrieval_worker → policy_tool_worker → synthesis_worker`

**Kết quả thực tế:**
- final_answer (ngắn): `get_ticket_info(ticket_id: P1-LATEST)` trả về ticket P1 (IT-9847) + metadata escalated/notifications; synthesis lỗi gọi LLM.
- confidence: `0.1`
- Correct routing? Yes

**Nhận xét:**

Đúng hướng vì câu hỏi liên quan cấp quyền truy cập (Access/Privilege) và mức rủi ro cao (P1 khẩn). Việc gọi `get_ticket_info` giúp lấy ngữ cảnh xử lý sự cố, phù hợp với policy workflow.

Trace: `artifacts/traces/run_20260414_142519_870732.json`.

---

## Routing Decision #4 (tuỳ chọn — bonus)

**Task đầu vào:**
> “Cần cấp quyền Level 3 để khắc phục P1 khẩn cấp. Quy trình là gì?”

**Worker được chọn:** `policy_tool_worker`  
**Route reason:** `task contains policy/access keyword | risk_high flagged`

**Nhận xét: Đây là trường hợp routing khó nhất trong lab. Tại sao?**

Case này vừa là “policy/access” (cần policy_tool_worker) vừa cần thông tin vận hành (SLA P1, escalation) để trả lời đầy đủ. Nếu route sai sang retrieval-only sẽ thiếu policy guardrails; nếu route chỉ policy mà không retrieval/tool, có thể thiếu bằng chứng/nguồn.

Trace: `artifacts/traces/run_20260414_100916.json`.

---

## Tổng kết

### Routing Distribution

| Worker | Số câu được route | % tổng |
|--------|------------------|--------|
| retrieval_worker | 1 | 25% |
| policy_tool_worker | 3 | 75% |
| human_review | 0 | 0% |

### Routing Accuracy

> Trong số X câu nhóm đã chạy, bao nhiêu câu supervisor route đúng?

- Câu route đúng: 4 / 4
- Câu route sai (đã sửa bằng cách nào?): 0
- Câu trigger HITL: 0

### Lesson Learned về Routing

> Quyết định kỹ thuật quan trọng nhất nhóm đưa ra về routing logic là gì?  
> (VD: dùng keyword matching vs LLM classifier, threshold confidence cho HITL, v.v.)

1. Chuẩn hoá `route_reason` theo format có thể debug: `signals (keyword/risk) + constraints (policy/tool) + next_worker`.
2. Đặt rule fallback: nếu `retrieval_worker` trả `0 chunks` thì tự động thử `policy_tool_worker` (hoặc ngược lại theo domain), thay vì kết thúc sớm.

### Route Reason Quality

> Nhìn lại các `route_reason` trong trace — chúng có đủ thông tin để debug không?  
> Nếu chưa, nhóm sẽ cải tiến format route_reason thế nào?

Nhìn chung `route_reason` hiện mô tả được “vì sao chọn worker” (keyword/risk), nhưng thiếu các thông tin để debug sâu: keyword nào match, trọng số/risk score, và điều kiện fallback. Cải tiến: thêm `matched_signals`, `risk_level`, `required_tools`, `fallback_plan` vào `route_reason` (hoặc field riêng) để trace dễ kiểm tra.
