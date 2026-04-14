"""
workers/retrieval.py — Retrieval Worker
Sprint 2: Implement retrieval từ ChromaDB, trả về chunks + sources.

Input (từ AgentState):
    - task: câu hỏi cần retrieve
    - (optional) retrieved_chunks nếu đã có từ trước

Output (vào AgentState):
    - retrieved_chunks: list of {"text", "source", "score", "metadata"}
    - retrieved_sources: list of source filenames
    - worker_io_log: log input/output của worker này

Gọi độc lập để test:
    python workers/retrieval.py
"""

import os

# ─────────────────────────────────────────────
# Worker Contract (xem contracts/worker_contracts.yaml)
# Input:  {"task": str, "top_k": int = 3}
# Output: {"retrieved_chunks": list, "retrieved_sources": list, "error": dict | None}
# ─────────────────────────────────────────────

WORKER_NAME = "retrieval_worker"
DEFAULT_TOP_K = 3
DEFAULT_COLLECTION = os.getenv("DEFAULT_COLLECTION", "day09_it")
KNOWN_COLLECTIONS = ["day09_it", "day09_hr", "day09_cs"]


def select_collections(task: str) -> list:
    t = (task or "").lower()

    hr_keywords = ["nghỉ", "nghỉ phép", "leave", "probation", "thử việc", "remote", "wfh", "hr"]
    cs_keywords = ["hoàn tiền", "refund", "policy", "flash sale", "store credit", "credit", "đơn hàng"]
    it_keywords = ["p1", "ticket", "escalation", "sla", "vpn", "mật khẩu", "password", "email", "jira", "helpdesk"]

    wants_hr = any(k in t for k in hr_keywords)
    wants_cs = any(k in t for k in cs_keywords)
    wants_it = any(k in t for k in it_keywords)

    if wants_hr and not (wants_cs or wants_it):
        return ["day09_hr"]
    if wants_cs and not wants_hr:
        return ["day09_cs", "day09_it"]
    if wants_it and not wants_hr:
        return ["day09_it"]

    return ["day09_it", "day09_hr", "day09_cs"]


def _get_embedding_fn():
    """
    Trả về embedding function.
    TODO Sprint 1: Implement dùng OpenAI hoặc Sentence Transformers.
    """
    # Option A: Sentence Transformers (offline, không cần API key)
    try:
        from sentence_transformers import SentenceTransformer
        model_name = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        model = SentenceTransformer(model_name)
        def embed(text: str) -> list:
            return model.encode([text])[0].tolist()
        return embed
    except ImportError:
        pass

    # Option B: OpenAI (cần API key)
    try:
        from openai import OpenAI
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        def embed(text: str) -> list:
            resp = client.embeddings.create(input=text, model="text-embedding-3-small")
            return resp.data[0].embedding
        return embed
    except ImportError:
        pass

    # Fallback: random embeddings cho test (KHÔNG dùng production)
    import random
    def embed(text: str) -> list:
        return [random.random() for _ in range(384)]
    print("⚠️  WARNING: Using random embeddings (test only). Install sentence-transformers.")
    return embed


def _get_collection(collection_name: str = DEFAULT_COLLECTION):
    """
    Kết nối ChromaDB collection.
    TODO Sprint 2: Đảm bảo collection đã được build từ Step 3 trong README.
    """
    import chromadb
    db_path = os.getenv("CHROMA_DB_PATH")
    if db_path:
        if not os.path.isabs(db_path):
            db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", db_path))
        client = chromadb.PersistentClient(path=db_path)
    else:
        if hasattr(chromadb, "EphemeralClient"):
            client = chromadb.EphemeralClient()
        else:
            client = chromadb.Client()
    try:
        collection = client.get_collection(collection_name)
    except Exception:
        # Auto-create nếu chưa có
        collection = client.get_or_create_collection(
            collection_name,
            metadata={"hnsw:space": "cosine"}
        )
        print(f"⚠️  Collection '{collection_name}' chưa có data. Chạy index script trước.")
    return collection


def retrieve_dense(query: str, top_k: int = DEFAULT_TOP_K, collection_name: str = DEFAULT_COLLECTION) -> list:
    """
    Dense retrieval: embed query → query ChromaDB → trả về top_k chunks.

    TODO Sprint 2: Implement phần này.
    - Dùng _get_embedding_fn() để embed query
    - Query collection với n_results=top_k
    - Format result thành list of dict

    Returns:
        list of {"text": str, "source": str, "score": float, "metadata": dict}
    """
    # TODO: Implement dense retrieval
    embed = _get_embedding_fn()
    query_embedding = embed(query)

    try:
        collection = _get_collection(collection_name=collection_name)
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "distances", "metadatas"]
        )

        chunks = []
        for doc, dist, meta in zip(
            results["documents"][0],
            results["distances"][0],
            results["metadatas"][0]
        ):
            source = "unknown"
            if isinstance(meta, dict):
                source = meta.get("source_file") or meta.get("source") or "unknown"
            chunks.append({
                "text": doc,
                "source": source,
                "score": round(1 - dist, 4),  # cosine similarity
                "metadata": meta,
            })
        return chunks

    except Exception as e:
        print(f"⚠️  ChromaDB query failed: {e}")
        # Fallback: return empty (abstain)
        return []


def retrieve_multi(query: str, top_k: int, collection_names: list) -> list:
    all_chunks = []
    for name in collection_names:
        if name not in KNOWN_COLLECTIONS:
            continue
        chunks = retrieve_dense(query, top_k=top_k, collection_name=name)
        for c in chunks:
            meta = c.get("metadata") if isinstance(c, dict) else None
            if isinstance(meta, dict):
                meta.setdefault("collection", name)
            else:
                c["metadata"] = {"collection": name}
        all_chunks.extend(chunks)

    unique = {}
    for c in all_chunks:
        key = (c.get("source"), (c.get("text") or "")[:200])
        existing = unique.get(key)
        if existing is None or c.get("score", 0) > existing.get("score", 0):
            unique[key] = c

    merged = list(unique.values())
    merged.sort(key=lambda x: x.get("score", 0), reverse=True)
    return merged[:top_k]


def run(state: dict) -> dict:
    """
    Worker entry point — gọi từ graph.py.

    Args:
        state: AgentState dict

    Returns:
        Updated AgentState với retrieved_chunks và retrieved_sources
    """
    task = state.get("task", "")
    top_k = state.get("retrieval_top_k") or state.get("top_k") or DEFAULT_TOP_K
    requested_collections = state.get("retrieval_collections")
    if isinstance(requested_collections, list) and requested_collections:
        collection_names = requested_collections
    else:
        collection_names = select_collections(task)

    state.setdefault("workers_called", [])
    state.setdefault("history", [])

    state["workers_called"].append(WORKER_NAME)

    # Log worker IO (theo contract)
    worker_io = {
        "worker": WORKER_NAME,
        "input": {"task": task, "top_k": top_k, "collections": collection_names},
        "output": None,
        "error": None,
    }

    try:
        chunks = retrieve_multi(task, top_k=top_k, collection_names=collection_names)

        sources = list({c["source"] for c in chunks})

        state["retrieved_chunks"] = chunks
        state["retrieved_sources"] = sources

        worker_io["output"] = {
            "chunks_count": len(chunks),
            "sources": sources,
            "collections": collection_names,
        }
        state["history"].append(
            f"[{WORKER_NAME}] retrieved {len(chunks)} chunks from {sources}"
        )

    except Exception as e:
        worker_io["error"] = {"code": "RETRIEVAL_FAILED", "reason": str(e)}
        state["retrieved_chunks"] = []
        state["retrieved_sources"] = []
        state["history"].append(f"[{WORKER_NAME}] ERROR: {e}")

    # Ghi worker IO vào state để trace
    state.setdefault("worker_io_logs", []).append(worker_io)

    return state


# ─────────────────────────────────────────────
# Test độc lập
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 50)
    print("Retrieval Worker — Standalone Test")
    print("=" * 50)

    test_queries = [
        "SLA ticket P1 là bao lâu?",
        "Điều kiện được hoàn tiền là gì?",
        "Ai phê duyệt cấp quyền Level 3?",
    ]

    for query in test_queries:
        print(f"\n▶ Query: {query}")
        result = run({"task": query})
        chunks = result.get("retrieved_chunks", [])
        print(f"  Retrieved: {len(chunks)} chunks")
        for c in chunks[:2]:
            print(f"    [{c['score']:.3f}] {c['source']}: {c['text'][:80]}...")
        print(f"  Sources: {result.get('retrieved_sources', [])}")

    print("\n✅ retrieval_worker test done.")
