# Aria — AI Customer Support Agent v2

## Stack
- **Backend**: FastAPI + LangGraph + Groq (llama-3.3-70b)
- **Memory**: Hindsight API (with in-process fallback for demos)
- **Frontend**: Single HTML file, light professional theme

## Setup & Run

### 1. Install dependencies
```bash
cd backend
pip install -r requirements.txt
```

### 2. Configure API keys
```bash
cp .env.example .env
# Edit .env:
# GROQ_API_KEY=gsk_...       ← required
# HINDSIGHT_API_KEY=hs_...   ← optional (uses in-memory fallback if missing)
```

### 3. Start backend
```bash
cd backend
uvicorn main:app --reload --port 8000
```

### 4. Open frontend
Open `frontend/index.html` in your browser
(or visit http://localhost:8000/ — backend serves it too)

---

## Test Memory Learning
Send these messages as **customer1** to see memory in action:

| Turn | Message | Expected Behavior |
|------|---------|-------------------|
| 1 | "My payment failed" | Standard helpful response |
| 2 | "Payment failed again!" | References previous issue, extra empathy |  
| 3 | "Payment STILL failing!!" | Auto-escalation, ticket created, apology + compensation |
| 4 | "Where is order ORD-4821?" | Tool call, live order status |
| 5 | "I never got my order ORD-5566" | Delivery issue + memory of past payments |

---

## API Endpoints
```
POST /chat           → main chat
POST /feedback       → store star rating
GET  /memories/{uid} → view all stored memories
GET  /analytics/{uid}→ issue frequency stats
GET  /health         → server status
```

## Agent Pipeline (LangGraph)
```
THINK → DECIDE → ACT → RESPOND → REFLECT
  ↓       ↓       ↓       ↓         ↓
Intent  Memory  Tools   Groq    Store to
detect  recall  call    LLM     Hindsight
```
