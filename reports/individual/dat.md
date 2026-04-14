# Báo cáo cá nhân — dat

## Phần đã làm
- Hoàn thiện supervisor routing theo hướng agent gọi OpenAI để quyết định route.
- Chuẩn hoá cấu trúc repo theo yêu cầu bài nộp.

## Kết quả
- `graph.py` chạy được và tạo trace.
- `eval_trace.py` chạy được và sinh `artifacts/traces/`.

## Ghi chú
- Có thể chuyển `SUPERVISOR_MODE=keyword` nếu muốn tắt gọi LLM khi demo offline.

