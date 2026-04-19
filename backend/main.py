"""
Aria AI Support Agent — FastAPI Backend
"""
import os, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("main")

from agent.graph import run_agent
from agent.memory import store_memory, search_memory, get_all_memories

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=== Aria AI Support Agent starting ===")
    logger.info(f"Groq key set: {bool(os.getenv('GROQ_API_KEY'))}")
    logger.info(f"Hindsight key set: {bool(os.getenv('HINDSIGHT_API_KEY'))}")
    yield
    logger.info("=== Shutting down ===")

app = FastAPI(title="Aria AI Support Agent", version="2.0.0", lifespan=lifespan)

app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

# ── Models ─────────────────────────────────────────────────────────────────────
class ChatReq(BaseModel):
    user_id: str
    message: str

class FeedbackReq(BaseModel):
    user_id: str
    message: str
    reply: str
    rating: int
    comment: Optional[str] = None

# ── Routes ─────────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok",
            "groq": bool(os.getenv("GROQ_API_KEY")),
            "hindsight": bool(os.getenv("HINDSIGHT_API_KEY"))}

@app.post("/chat")
async def chat(req: ChatReq):
    if not req.user_id.strip() or not req.message.strip():
        raise HTTPException(400, "user_id and message required")
    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(500, "GROQ_API_KEY not configured. Please add it to backend/.env")
    logger.info(f"[CHAT] user={req.user_id} msg={req.message[:80]}")
    try:
        return await run_agent(user_id=req.user_id.strip(), message=req.message.strip())
    except Exception as e:
        logger.exception("Agent error")
        raise HTTPException(500, str(e))

@app.post("/feedback")
async def feedback(req: FeedbackReq):
    content = f"[FEEDBACK] Rating:{req.rating}/5 | User: {req.message[:100]} | Bot: {req.reply[:150]} | Note: {req.comment or 'none'}"
    ok = await store_memory(req.user_id, content, {"type":"feedback","rating":req.rating})
    return {"stored": ok}

@app.get("/memories/{user_id}")
async def get_memories(user_id: str):
    mems = await get_all_memories(user_id)
    return {"user_id": user_id, "count": len(mems), "memories": mems}

@app.get("/analytics/{user_id}")
async def analytics(user_id: str):
    mems = await get_all_memories(user_id)
    by_intent: dict[str,int] = {}
    feedbacks, escalations = [], 0
    for m in mems:
        meta = m.get("metadata", {})
        t = meta.get("type","")
        intent = meta.get("intent","general")
        if t == "interaction":
            by_intent[intent] = by_intent.get(intent, 0) + 1
            if meta.get("escalated"): escalations += 1
        elif t == "feedback":
            feedbacks.append(meta.get("rating",3))
    avg_rating = round(sum(feedbacks)/len(feedbacks),1) if feedbacks else None
    return {
        "user_id": user_id,
        "total_interactions": sum(by_intent.values()),
        "escalations": escalations,
        "avg_feedback_rating": avg_rating,
        "by_intent": sorted(by_intent.items(), key=lambda x:x[1], reverse=True),
    }

# Serve frontend
frontend_path = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(frontend_path):
    app.mount("/static", StaticFiles(directory=frontend_path), name="static")

    @app.get("/")
    async def serve_frontend():
        return FileResponse(os.path.join(frontend_path, "index.html"))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
