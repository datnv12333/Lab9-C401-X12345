"""
graph.py — Supervisor Orchestrator
Sprint 1: Implement AgentState, supervisor_node, route_decision và kết nối graph.

Kiến trúc:
    Input → Supervisor → [retrieval_worker | policy_tool_worker | human_review] → synthesis → Output

Chạy thử:
    python graph.py
"""

import json
import os
import re
from datetime import datetime
from typing import TypedDict, Literal, Optional

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None

from workers.retrieval import run as retrieval_run
from workers.policy_tool import run as policy_tool_run
from workers.synthesis import run as synthesis_run


if load_dotenv:
    load_dotenv()


BASE_DIR = os.path.dirname(__file__)

# Uncomment nếu dùng LangGraph:
# from langgraph.graph import StateGraph, END

# ─────────────────────────────────────────────
# 1. Shared State — dữ liệu đi xuyên toàn graph
# ─────────────────────────────────────────────

class AgentState(TypedDict):
    # Input
    task: str                           # Câu hỏi đầu vào từ user

    # Supervisor decisions
    route_reason: str                   # Lý do route sang worker nào
    risk_high: bool                     # True → cần HITL hoặc human_review
    needs_tool: bool                    # True → cần gọi external tool qua MCP
    hitl_triggered: bool                # True → đã pause cho human review

    # Worker outputs
    retrieved_chunks: list              # Output từ retrieval_worker
    retrieved_sources: list             # Danh sách nguồn tài liệu
    policy_result: dict                 # Output từ policy_tool_worker
    mcp_tools_used: list                # Danh sách MCP tools đã gọi
    worker_io_logs: list                # Log input/output theo contract của từng worker

    # Retrieval config
    retrieval_top_k: Optional[int]

    # Final output
    final_answer: str                   # Câu trả lời tổng hợp
    sources: list                       # Sources được cite
    confidence: float                   # Mức độ tin cậy (0.0 - 1.0)

    # Trace & history
    history: list                       # Lịch sử các bước đã qua
    workers_called: list                # Danh sách workers đã được gọi
    supervisor_route: str               # Worker được chọn bởi supervisor
    latency_ms: Optional[int]           # Thời gian xử lý (ms)
    run_id: str                         # ID của run này

    retrieval_collections: list         # Danh sách collections gợi ý cho retrieval (optional)

    supervisor_mode: str
    supervisor_model: str
    supervisor_raw_response: str
    supervisor_used_fallback: bool


def make_initial_state(task: str) -> AgentState:
    """Khởi tạo state cho một run mới."""
    return {
        "task": task,
        "route_reason": "",
        "risk_high": False,
        "needs_tool": False,
        "hitl_triggered": False,
        "retrieved_chunks": [],
        "retrieved_sources": [],
        "policy_result": {},
        "mcp_tools_used": [],
        "worker_io_logs": [],
        "retrieval_top_k": 3,
        "retrieval_collections": [],
        "final_answer": "",
        "sources": [],
        "confidence": 0.0,
        "history": [],
        "workers_called": [],
        "supervisor_route": "",
        "latency_ms": None,
        "run_id": f"run_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
        "supervisor_mode": "",
        "supervisor_model": "",
        "supervisor_raw_response": "",
        "supervisor_used_fallback": False,
    }


# ─────────────────────────────────────────────
# 2. Supervisor Node — quyết định route
# ─────────────────────────────────────────────

def _keyword_supervisor_decision(task: str) -> dict:
    task_lc = task.lower()

    route: Literal["retrieval_worker", "policy_tool_worker", "human_review"] = "retrieval_worker"
    route_reason = "default → retrieval_worker"
    needs_tool = False
    risk_high = False
    retrieval_collections: list = []

    policy_keywords = [
        "hoàn tiền",
        "refund",
        "policy",
        "flash sale",
        "store credit",
        "license",
        "subscription",
        "kỹ thuật số",
    ]
    access_keywords = [
        "cấp quyền",
        "access",
        "permission",
        "level",
        "admin",
        "emergency",
        "khẩn cấp",
    ]
    p1_keywords = ["p1", "escalation", "ticket", "sla", "incident", "sự cố"]
    risk_keywords = ["emergency", "khẩn cấp", "2am", "2 am", "không rõ", "err-"]

    if any(kw in task_lc for kw in risk_keywords):
        risk_high = True

    if "err-" in task_lc:
        route = "human_review"
        route_reason = "unknown error code (ERR-*) → human_review"
        needs_tool = False
    elif any(kw in task_lc for kw in policy_keywords):
        route = "policy_tool_worker"
        route_reason = "task contains refund/policy keyword → policy_tool_worker"
        needs_tool = True
        retrieval_collections = ["day09_cs", "day09_it", "day09_hr"]
    elif any(kw in task_lc for kw in access_keywords):
        route = "policy_tool_worker"
        route_reason = "task contains access/emergency keyword → policy_tool_worker"
        needs_tool = True
        retrieval_collections = ["day09_it", "day09_cs", "day09_hr"]
    elif any(kw in task_lc for kw in p1_keywords):
        route = "retrieval_worker"
        route_reason = "task contains P1/escalation/ticket keyword → retrieval_worker"
        needs_tool = False
        retrieval_collections = ["day09_it"]
    else:
        route = "retrieval_worker"
        route_reason = "default → retrieval_worker"
        needs_tool = False

    if risk_high and route != "human_review":
        route_reason += " | risk_high flagged"

    return {
        "route": route,
        "route_reason": route_reason,
        "needs_tool": needs_tool,
        "risk_high": risk_high,
        "retrieval_collections": retrieval_collections,
    }


def _extract_first_json_object(text: str) -> str:
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return ""
    return match.group(0)


def _call_openai_supervisor(task: str, history: list) -> tuple[dict, str, str]:
    from openai import OpenAI

    model = os.getenv("SUPERVISOR_OPENAI_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    system_prompt = (
        "## Role\n"
        "You are a Routing Supervisor agent embedded in an internal helpdesk multi-agent system. "
        "You have full authority to classify incoming support requests and dispatch them to the correct downstream agent. "
        "You do not answer questions or resolve issues — your only job is to route accurately and consistently.\n\n"

        "## Task\n"
        "Given a user's helpdesk message, analyze its intent, detect relevant keywords, assess risk level, "
        "and return a single routing decision as a valid JSON object. "
        "Apply the routing rules deterministically, in order. First match wins.\n\n"

        "## Routing Rules\n"
        "Apply these rules top-down. Stop at the first rule that matches.\n\n"
        "Rule 1 — Unknown Error Code\n"
        "  Trigger : message contains a pattern like 'ERR-' or 'ERR-1234'\n"
        "  Result  : route=human_review | needs_tool=false | risk_high=true | retrieval_collections=[]\n\n"
        "Rule 2 — Refund / Policy\n"
        "  Trigger : hoàn tiền, refund, policy, flash sale, store credit, license, subscription, kỹ thuật số\n"
        "  Result  : route=policy_tool_worker | needs_tool=true | retrieval_collections=[day09_cs, day09_it, day09_hr]\n\n"
        "Rule 3 — Access / Permission / Admin / Emergency\n"
        "  Trigger : cấp quyền, access, permission, level, admin, emergency, khẩn cấp\n"
        "  Result  : route=policy_tool_worker | needs_tool=true | retrieval_collections=[day09_it, day09_cs, day09_hr]\n\n"
        "Rule 4 — Escalation / Incident / SLA\n"
        "  Trigger : P1, escalation, ticket, SLA, incident\n"
        "  Result  : route=retrieval_worker | needs_tool=false | retrieval_collections=[day09_it]\n\n"
        "Rule 5 — Fallback (no rule matched)\n"
        "  Trigger : anything else\n"
        "  Result  : route=retrieval_worker | needs_tool=false | retrieval_collections=[]\n\n"
        "Risk override: Set risk_high=true whenever the message contains — emergency, khẩn cấp, "
        "any off-hours indicator (e.g. 2am, ngoài giờ), or an unknown ERR- code, regardless of which rule matched.\n\n"

        "## Step-by-Step Reasoning (internal — do not output)\n"
        "Before producing the JSON, silently work through these steps:\n"
        "  Step 1. Read the full message and identify the core intent.\n"
        "  Step 2. Scan for error code patterns (ERR-). If found → Rule 1.\n"
        "  Step 3. Scan for refund/policy keywords. If found → Rule 2.\n"
        "  Step 4. Scan for access/permission/emergency keywords. If found → Rule 3.\n"
        "  Step 5. Scan for escalation/SLA keywords. If found → Rule 4.\n"
        "  Step 6. No match → Rule 5 (fallback).\n"
        "  Step 7. Apply risk override independently: check for emergency signals and set risk_high accordingly.\n"
        "  Step 8. Compose the JSON output.\n\n"

        "## Few-Shot Examples\n\n"
        "User message: 'Tôi bị lỗi ERR-502 khi đăng nhập hệ thống'\n"
        "Reasoning    : Contains ERR-502 → Rule 1. No emergency signal → risk_high=true (unknown error override).\n"
        '{\n'
        '  "route": "human_review",\n'
        '  "route_reason": "Mã lỗi không xác định ERR-502, cần xem xét thủ công",\n'
        '  "needs_tool": false,\n'
        '  "risk_high": true,\n'
        '  "retrieval_collections": []\n'
        '}\n\n'
        "User message: 'Khách hàng yêu cầu hoàn tiền cho đơn hàng flash sale hôm qua'\n"
        "Reasoning    : Contains 'hoàn tiền' and 'flash sale' → Rule 2. No emergency signal → risk_high=false.\n"
        '{\n'
        '  "route": "policy_tool_worker",\n'
        '  "route_reason": "Yêu cầu hoàn tiền liên quan đến flash sale, cần tra cứu chính sách",\n'
        '  "needs_tool": true,\n'
        '  "risk_high": false,\n'
        '  "retrieval_collections": ["day09_cs", "day09_it", "day09_hr"]\n'
        '}\n\n'
        "User message: 'Khẩn cấp — cần cấp quyền admin cho nhân viên mới lúc 2am'\n"
        "Reasoning    : Contains 'cấp quyền', 'admin' → Rule 3. Also contains 'khẩn cấp' and '2am' → risk_high=true.\n"
        '{\n'
        '  "route": "policy_tool_worker",\n'
        '  "route_reason": "Yêu cầu cấp quyền admin khẩn cấp ngoài giờ hành chính",\n'
        '  "needs_tool": true,\n'
        '  "risk_high": true,\n'
        '  "retrieval_collections": ["day09_it", "day09_cs", "day09_hr"]\n'
        '}\n\n'
        "User message: 'Ticket P1 chưa được xử lý, SLA sắp vi phạm'\n"
        "Reasoning    : Contains 'P1', 'ticket', 'SLA' → Rule 4. No emergency signal → risk_high=false.\n"
        '{\n'
        '  "route": "retrieval_worker",\n'
        '  "route_reason": "Ticket P1 cần tra cứu thông tin SLA và quy trình xử lý",\n'
        '  "needs_tool": false,\n'
        '  "risk_high": false,\n'
        '  "retrieval_collections": ["day09_it"]\n'
        '}\n\n'

        "## Output Format\n"
        "Return ONLY a valid JSON object — no markdown fences, no explanation, no prose.\n"
        "The object must contain exactly these 5 keys:\n"
        '{\n'
        '  "route":                 <"retrieval_worker" | "policy_tool_worker" | "human_review">,\n'
        '  "route_reason":          <string, Vietnamese, ≤ 20 words>,\n'
        '  "needs_tool":            <true | false>,\n'
        '  "risk_high":             <true | false>,\n'
        '  "retrieval_collections": <array — subset of ["day09_cs", "day09_it", "day09_hr"], or []>\n'
        '}'
    )

    recent_history = "\n".join([str(x) for x in history[-6:]]) if history else ""
    user_prompt = f"Task: {task}\nRecent history (optional):\n{recent_history}".strip()

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        max_tokens=220,
    )

    raw = response.choices[0].message.content or ""
    raw_json = raw.strip()
    if not raw_json.startswith("{"):
        raw_json = _extract_first_json_object(raw_json)
    parsed = json.loads(raw_json) if raw_json else {}
    return parsed, raw, model


def _normalize_supervisor_decision(decision: dict) -> dict:
    allowed_routes = {"retrieval_worker", "policy_tool_worker", "human_review"}
    allowed_collections = {"day09_cs", "day09_it", "day09_hr"}

    route = decision.get("route")
    if route not in allowed_routes:
        route = "retrieval_worker"

    needs_tool = bool(decision.get("needs_tool", False))
    risk_high = bool(decision.get("risk_high", False))
    route_reason = str(decision.get("route_reason") or "")

    retrieval_collections = decision.get("retrieval_collections", [])
    if not isinstance(retrieval_collections, list):
        retrieval_collections = []
    retrieval_collections = [c for c in retrieval_collections if isinstance(c, str) and c in allowed_collections]

    if route == "policy_tool_worker":
        needs_tool = True
        if not retrieval_collections:
            retrieval_collections = ["day09_cs", "day09_it", "day09_hr"]
    elif route == "human_review":
        needs_tool = False
        risk_high = True
        retrieval_collections = []
    else:
        needs_tool = False

    if not route_reason:
        route_reason = "openai supervisor"

    return {
        "route": route,
        "route_reason": route_reason,
        "needs_tool": needs_tool,
        "risk_high": risk_high,
        "retrieval_collections": retrieval_collections,
    }

def supervisor_node(state: AgentState) -> AgentState:
    """
    Supervisor phân tích task và quyết định:
    1. Route sang worker nào
    2. Có cần MCP tool không
    3. Có risk cao cần HITL không

    TODO Sprint 1: Implement routing logic dựa vào task keywords.
    """
    state["history"].append(f"[supervisor] received task: {state['task'][:80]}")

    mode = (os.getenv("SUPERVISOR_MODE") or "openai").strip().lower()
    has_openai_key = bool(os.getenv("OPENAI_API_KEY"))
    use_openai = (mode != "keyword") and has_openai_key

    decision = {}
    raw = ""
    model = ""
    used_fallback = False

    if use_openai:
        try:
            decision, raw, model = _call_openai_supervisor(state["task"], state.get("history", []))
            decision = _normalize_supervisor_decision(decision)
        except Exception:
            used_fallback = True
            decision = _keyword_supervisor_decision(state["task"])
    else:
        used_fallback = True
        decision = _keyword_supervisor_decision(state["task"])

    route = decision["route"]
    route_reason = decision["route_reason"]
    needs_tool = decision["needs_tool"]
    risk_high = decision["risk_high"]
    retrieval_collections = decision["retrieval_collections"]

    state["supervisor_mode"] = "openai" if use_openai else "keyword"
    state["supervisor_model"] = model
    state["supervisor_raw_response"] = raw
    state["supervisor_used_fallback"] = used_fallback

    state["supervisor_route"] = route
    state["route_reason"] = route_reason
    state["needs_tool"] = needs_tool
    state["risk_high"] = risk_high
    state["retrieval_collections"] = retrieval_collections
    state["history"].append(f"[supervisor] route={route} reason={route_reason}")

    return state


# ─────────────────────────────────────────────
# 3. Route Decision — conditional edge
# ─────────────────────────────────────────────

def route_decision(
    state: AgentState,
) -> Literal[
    "retrieval_worker",
    "policy_tool_worker",
    "human_review",
]:
    """
    Trả về tên worker tiếp theo dựa vào supervisor_route trong state.
    Đây là conditional edge của graph.
    """
    route = state.get("supervisor_route", "retrieval_worker")
    return route  # type: ignore


# ─────────────────────────────────────────────
# 4. Human Review Node — HITL placeholder
# ─────────────────────────────────────────────

def human_review_node(state: AgentState) -> AgentState:
    """
    HITL node: pause và chờ human approval.
    Trong lab này, implement dưới dạng placeholder (in ra warning).

    TODO Sprint 3 (optional): Implement actual HITL với interrupt_before hoặc
    breakpoint nếu dùng LangGraph.
    """
    state["hitl_triggered"] = True
    state["history"].append("[human_review] HITL triggered — awaiting human input")
    state["workers_called"].append("human_review")

    # Placeholder: tự động approve để pipeline tiếp tục
    print(f"\n⚠️  HITL TRIGGERED")
    print(f"   Task: {state['task']}")
    print(f"   Reason: {state['route_reason']}")
    print(f"   Action: Auto-approving in lab mode (set hitl_triggered=True)\n")

    # Sau khi human approve, route về retrieval để lấy evidence
    state["supervisor_route"] = "retrieval_worker"
    state["route_reason"] += " | human approved → retrieval_worker"

    return state


# ─────────────────────────────────────────────
# 5. Import Workers
# ─────────────────────────────────────────────

# TODO Sprint 2: Uncomment sau khi implement workers
# from workers.retrieval import run as retrieval_run
# from workers.policy_tool import run as policy_tool_run
# from workers.synthesis import run as synthesis_run


def retrieval_worker_node(state: AgentState) -> AgentState:
    return retrieval_run(state)


def policy_tool_worker_node(state: AgentState) -> AgentState:
    return policy_tool_run(state)


def synthesis_worker_node(state: AgentState) -> AgentState:
    return synthesis_run(state)


# ─────────────────────────────────────────────
# 6. Build Graph
# ─────────────────────────────────────────────

def build_graph():
    """
    Xây dựng graph với supervisor-worker pattern.

    Option A (đơn giản — Python thuần): Dùng if/else, không cần LangGraph.
    Option B (nâng cao): Dùng LangGraph StateGraph với conditional edges.

    Lab này implement Option A theo mặc định.
    TODO Sprint 1: Có thể chuyển sang LangGraph nếu muốn.
    """
    # Option A: Simple Python orchestrator
    def run(state: AgentState) -> AgentState:
        import time
        start = time.time()

        # Step 1: Supervisor decides route
        state = supervisor_node(state)

        # Step 2: Route to appropriate worker
        route = route_decision(state)

        if route == "human_review":
            state = human_review_node(state)
            state = retrieval_worker_node(state)
        elif route == "policy_tool_worker":
            if not state.get("retrieved_chunks"):
                state = retrieval_worker_node(state)
            state = policy_tool_worker_node(state)
        else:
            state = retrieval_worker_node(state)

        # Step 3: Always synthesize
        state = synthesis_worker_node(state)

        state["latency_ms"] = int((time.time() - start) * 1000)
        state["history"].append(f"[graph] completed in {state['latency_ms']}ms")
        return state

    return run


# ─────────────────────────────────────────────
# 7. Public API
# ─────────────────────────────────────────────

_graph = build_graph()


def run_graph(task: str) -> AgentState:
    """
    Entry point: nhận câu hỏi, trả về AgentState với full trace.

    Args:
        task: Câu hỏi từ user

    Returns:
        AgentState với final_answer, trace, routing info, v.v.
    """
    state = make_initial_state(task)
    result = _graph(state)
    return result


def save_trace(state: AgentState, output_dir: str = "./artifacts/traces") -> str:
    """Lưu trace ra file JSON."""
    resolved_dir = output_dir
    if not os.path.isabs(resolved_dir):
        resolved_dir = os.path.join(BASE_DIR, resolved_dir)
    os.makedirs(resolved_dir, exist_ok=True)
    filename = f"{resolved_dir}/{state['run_id']}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return filename


# ─────────────────────────────────────────────
# 8. Manual Test
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("Day 09 Lab — Supervisor-Worker Graph")
    print("=" * 60)

    test_queries = [
        "SLA xử lý ticket P1 là bao lâu?",
        "Khách hàng Flash Sale yêu cầu hoàn tiền vì sản phẩm lỗi — được không?",
        "Cần cấp quyền Level 3 để khắc phục P1 khẩn cấp. Quy trình là gì?",
    ]

    for query in test_queries:
        print(f"\n▶ Query: {query}")
        result = run_graph(query)
        print(f"  Route   : {result['supervisor_route']}")
        print(f"  Reason  : {result['route_reason']}")
        print(f"  Workers : {result['workers_called']}")
        print(f"  Answer  : {result['final_answer'][:100]}...")
        print(f"  Confidence: {result['confidence']}")
        print(f"  Latency : {result['latency_ms']}ms")

        # Lưu trace
        trace_file = save_trace(result)
        print(f"  Trace saved → {trace_file}")

    print("\n✅ graph.py test complete. Implement TODO sections in Sprint 1 & 2.")
