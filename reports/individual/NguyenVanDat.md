# Báo Cáo Cá Nhân — Lab Day 09: Multi-Agent Orchestration

**Họ và tên:** Nguyễn Văn Đạt
**Vai trò trong nhóm:** Tôi làm một mình (tự đảm nhiệm toàn bộ supervisor/worker/trace & docs)  
**Ngày nộp:** 2026-04-14  
**Độ dài:** ~500–800 từ

---

## 1. Tôi phụ trách phần nào? (100–150 từ)

Trong lab này tôi tự triển khai toàn bộ pipeline supervisor–worker và phần trace/eval để có thể chạy end-to-end. Trọng tâm của tôi là file `graph.py`: định nghĩa `AgentState`, node `supervisor_node()` để ra quyết định route, `route_decision()` để điều hướng, và `build_graph()` để nối supervisor → workers → synthesis thành một orchestrator chạy được. Tôi cũng hoàn thiện 3 worker tương ứng trong `workers/`: `retrieval.py` (dense retrieval + chọn collections), `policy_tool.py` (gọi MCP tool `search_kb` và rule-based policy check), và `synthesis.py` (tổng hợp câu trả lời + confidence/HITL). Cuối cùng tôi làm `eval_trace.py` để chạy batch câu hỏi và sinh trace JSON trong `artifacts/traces/`.

**Module/file tôi chịu trách nhiệm:**
- File chính: `graph.py`, `eval_trace.py`, `workers/retrieval.py`, `workers/policy_tool.py`, `workers/synthesis.py`
- Functions tôi implement: `supervisor_node()`, `_call_openai_supervisor()`, `_keyword_supervisor_decision()`, `_normalize_supervisor_decision()`, `run()` của từng worker

**Cách công việc của tôi kết nối với phần khác:**

Vì làm một mình nên các module kết nối trực tiếp qua `AgentState` (supervisor ghi `supervisor_route`, `route_reason`, `retrieval_collections`; workers đọc/ghi `retrieved_chunks`, `policy_result`, `final_answer`; trace lưu lại `history`, `worker_io_logs`).

**Bằng chứng:**

- Trace mẫu: `repo/artifacts/traces/run_20260414_171542_547459.json` có `supervisor_route=policy_tool_worker` và `route_reason` rõ ràng.

---

## 2. Tôi đã ra một quyết định kỹ thuật gì? (150–200 từ)

**Quyết định:** Tôi chọn thiết kế supervisor theo hướng “ưu tiên LLM (OpenAI) để route, nhưng bắt buộc có fallback keyword + normalize output theo contract”. Cụ thể trong `graph.py`, tôi đọc `SUPERVISOR_MODE` (mặc định `openai`) và chỉ dùng OpenAI khi có `OPENAI_API_KEY`; nếu LLM lỗi (timeout, response sai format, thiếu key) thì chuyển sang `_keyword_supervisor_decision()`.

**Các lựa chọn thay thế:** (1) Chỉ keyword routing (ổn định/offline nhưng khó mở rộng khi taxonomy câu hỏi lớn), (2) Chỉ LLM routing (linh hoạt nhưng rủi ro “đổ vỡ toàn hệ thống” khi key/format/latency có vấn đề), (3) LLM routing nhưng không normalize (dễ bị route sai hoặc phá contract vì output không chuẩn).

**Lý do tôi chọn cách này:** Tôi muốn demo được cả online (có LLM) lẫn offline (không có key) mà pipeline vẫn chạy, đồng thời trace phải có trường `supervisor_mode`, `supervisor_used_fallback` để dễ debug. `normalize` giúp đảm bảo route chỉ nằm trong tập hợp hợp lệ và tự sửa các field thiếu/không đúng.

**Bằng chứng từ trace/code:** Trong trace `run_20260414_171542_547459.json` thể hiện thực tế máy tôi đang chạy theo fallback: `"supervisor_mode": "keyword"` và `"supervisor_used_fallback": true`, nhưng vẫn route đúng sang `policy_tool_worker` và hoàn thành pipeline.

---

## 3. Tôi đã sửa một lỗi gì? (150–200 từ)

**Lỗi:** LLM supervisor đôi khi không trả về “JSON thuần” mà kèm giải thích/markdown, khiến `json.loads()` fail và làm hỏng bước route ngay từ đầu.

**Symptom (pipeline làm gì sai?):** Khi supervisor dùng OpenAI, hệ thống có thể crash ở bước parse routing decision, kéo theo không tạo được trace và `eval_trace.py` không chạy batch được.

**Root cause:** Output của LLM không đảm bảo đúng contract “Return ONLY a valid JSON object”. Nếu LLM trả về thêm text (ví dụ kèm ```json fences hoặc lời giải thích), parse sẽ lỗi.

**Cách sửa:** Tôi thêm 2 lớp bảo vệ trong `graph.py`: (1) `_extract_first_json_object()` để “cắt” phần JSON đầu tiên từ raw text trước khi parse, (2) `_normalize_supervisor_decision()` để ép `route/needs_tool/risk_high/retrieval_collections` về dạng hợp lệ. Cuối cùng tôi bọc `_call_openai_supervisor()` trong `try/except` và fallback sang keyword nếu có bất kỳ exception nào.

**Bằng chứng trước/sau:**

```python
def _extract_first_json_object(text: str) -> str:
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return ""
    return match.group(0)

def supervisor_node(state: AgentState) -> AgentState:
    mode = (os.getenv("SUPERVISOR_MODE") or "openai").strip().lower()
    has_openai_key = bool(os.getenv("OPENAI_API_KEY"))
    use_openai = (mode != "keyword") and has_openai_key
    ...
    if use_openai:
        try:
            decision, raw, model = _call_openai_supervisor(...)
            decision = _normalize_supervisor_decision(decision)
        except Exception:
            used_fallback = True
            decision = _keyword_supervisor_decision(state["task"])
```

Sau khi thêm các bước này, tôi chạy được `eval_trace.py` và hệ thống sinh trace JSON trong `repo/artifacts/traces/` (ví dụ `run_20260414_171542_547459.json`).

---

## 4. Tôi tự đánh giá đóng góp của mình (100–150 từ)

**Tôi làm tốt nhất ở điểm nào?** Tôi làm được end-to-end “chạy được và có quan sát được”: mỗi bước đều ghi `history`, `worker_io_logs`, và trace có đủ `supervisor_route/route_reason/supervisor_mode/supervisor_used_fallback` để debug. Việc này giúp nhìn ra lỗi thuộc routing, retrieval hay synthesis một cách rõ ràng thay vì đoán.

**Tôi làm chưa tốt hoặc còn yếu ở điểm nào?** Phần retrieval/indexing chưa đảm bảo dữ liệu luôn có trong ChromaDB (một số trace trả về `total_found=0`), dẫn tới confidence thấp và HITL bị trigger.

**Nhóm phụ thuộc vào tôi ở đâu?** Vì làm một mình nên toàn bộ repo phụ thuộc vào tôi; nếu `graph.py` hoặc contract state sai thì toàn pipeline dừng.

**Phần tôi phụ thuộc vào thành viên khác:** Không có.

---

## 5. Nếu có thêm 2 giờ, tôi sẽ làm gì? (50–100 từ)

Tôi sẽ tập trung làm “indexing & dữ liệu hóa retrieval” để giảm trường hợp không tìm thấy tài liệu. Bằng chứng là trace `run_20260414_171542_547459.json` cho câu `q02` có `search_kb` trả về `total_found: 0` và synthesis trả lời “Không đủ thông tin…”, kèm `confidence: 0.1` và `hitl_triggered: true`. Nếu thêm script/build step để đảm bảo `day09_cs/day09_it/day09_hr` luôn có data, chất lượng trả lời và confidence sẽ tăng rõ rệt.
