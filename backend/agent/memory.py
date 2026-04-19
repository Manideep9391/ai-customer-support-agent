"""
Hindsight API — primary persistent memory.
Falls back gracefully if API key not set (uses in-process dict for demo).
"""
import os, logging, httpx, json
from datetime import datetime

logger = logging.getLogger("memory")

HINDSIGHT_BASE = os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.so")
HINDSIGHT_KEY  = os.getenv("HINDSIGHT_API_KEY", "")

# ── In-process fallback store (used when no Hindsight key) ─────────────────
_local: dict[str, list[dict]] = {}

def _headers():
    return {"Authorization": f"Bearer {HINDSIGHT_KEY}", "Content-Type": "application/json"}

# ─────────────────────────────────────────────────────────────────────────────
async def store_memory(user_id: str, content: str, metadata: dict = None) -> bool:
    meta = metadata or {}
    meta["ts"] = datetime.utcnow().isoformat()
    meta["user_id"] = user_id

    if not HINDSIGHT_KEY:
        # local fallback
        _local.setdefault(user_id, []).append({"content": content, "metadata": meta})
        logger.info(f"[MEM-LOCAL] stored for {user_id}: {content[:60]}")
        return True

    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.post(f"{HINDSIGHT_BASE}/v1/memory",
                             json={"user_id": user_id, "content": content, "metadata": meta},
                             headers=_headers())
            r.raise_for_status()
            logger.info(f"[HINDSIGHT] stored for {user_id}")
            return True
    except Exception as e:
        logger.warning(f"[HINDSIGHT] store failed: {e} — using local fallback")
        _local.setdefault(user_id, []).append({"content": content, "metadata": meta})
        return True


async def search_memory(user_id: str, query: str, limit: int = 8) -> list[dict]:
    if not HINDSIGHT_KEY:
        items = _local.get(user_id, [])
        # simple keyword match
        q = query.lower()
        scored = [(m, sum(w in m["content"].lower() for w in q.split())) for m in items]
        scored.sort(key=lambda x: x[1], reverse=True)
        results = [s[0] for s in scored if s[1] > 0][:limit]
        if not results:
            results = items[-limit:]  # return latest if no match
        logger.info(f"[MEM-LOCAL] retrieved {len(results)} for {user_id}")
        return results

    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.post(f"{HINDSIGHT_BASE}/v1/memory/search",
                             json={"user_id": user_id, "query": query, "limit": limit},
                             headers=_headers())
            r.raise_for_status()
            data = r.json()
            mems = data.get("memories", data.get("results", []))
            logger.info(f"[HINDSIGHT] retrieved {len(mems)} for {user_id}")
            return mems
    except Exception as e:
        logger.warning(f"[HINDSIGHT] search failed: {e} — using local fallback")
        return _local.get(user_id, [])[-limit:]


async def get_all_memories(user_id: str) -> list[dict]:
    if not HINDSIGHT_KEY:
        return _local.get(user_id, [])
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(f"{HINDSIGHT_BASE}/v1/memory",
                            params={"user_id": user_id, "limit": 100},
                            headers=_headers())
            r.raise_for_status()
            data = r.json()
            return data.get("memories", data.get("results", []))
    except:
        return _local.get(user_id, [])
