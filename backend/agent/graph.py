"""
LangGraph Agent: Think → Decide → Act → Respond → Reflect
Real Groq LLM calls with full memory context injection.
"""
import os, re, json, logging
from groq import AsyncGroq
from langgraph.graph import StateGraph, END
from typing import TypedDict, Optional
from agent.memory import store_memory, search_memory
from agent.tools import get_customer, check_order, issue_refund, create_ticket

logger = logging.getLogger("graph")
groq  = AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
MODEL = "llama-3.3-70b-versatile"

# ── State ──────────────────────────────────────────────────────────────────────
class State(TypedDict):
    user_id:      str
    message:      str
    intent:       str
    customer:     dict
    memories:     list
    tool_results: list
    tools_used:   list
    reply:        str
    escalated:    bool
    issue_count:  int
    memory_used:  bool
    reflection:   str
    entities:     dict   # extracted entities (order_id, amount, etc.)

# ── LLM helper ─────────────────────────────────────────────────────────────────
async def llm_call(system: str, user: str, max_tokens: int = 800) -> str:
    try:
        r = await groq.chat.completions.create(
            model=MODEL,
            messages=[{"role":"system","content":system},
                      {"role":"user","content":user}],
            max_tokens=max_tokens, temperature=0.5,
        )
        return r.choices[0].message.content.strip()
    except Exception as e:
        logger.error(f"Groq error: {e}")
        raise

# ── Node 1: THINK — classify intent + extract entities ────────────────────────
async def node_think(s: State) -> State:
    logger.info(f"[THINK] {s['user_id']}: {s['message'][:70]}")
    prompt = f"""Analyze this customer message and respond ONLY with valid JSON.

Message: "{s['message']}"

JSON format:
{{
  "intent": one of [order_status, payment_issue, refund_request, complaint, general_query, escalation_request, product_inquiry, delivery_issue],
  "order_id": extracted order ID or null,
  "amount": extracted amount as number or null,
  "product": extracted product name or null,
  "urgency": "low" | "medium" | "high"
}}"""
    raw = await llm_call("You are a JSON-only intent classifier. Never output anything except valid JSON.", prompt, 150)
    try:
        data = json.loads(re.search(r'\{.*\}', raw, re.DOTALL).group())
    except:
        data = {"intent":"general_query","order_id":None,"amount":None,"product":None,"urgency":"low"}
    
    intent = data.get("intent","general_query")
    if intent not in {"order_status","payment_issue","refund_request","complaint",
                      "general_query","escalation_request","product_inquiry","delivery_issue"}:
        intent = "general_query"
    
    # Also try regex extraction as backup
    order_match = re.search(r'(?:ord[-_]?\d+|#\d{4,10})', s['message'], re.I)
    order_id = data.get("order_id") or (order_match.group(0).upper() if order_match else None)

    return {**s, "intent": intent,
            "entities": {"order_id": order_id, "amount": data.get("amount"),
                         "product": data.get("product"), "urgency": data.get("urgency","medium")}}

# ── Node 2: DECIDE — load memory + customer + set escalation ──────────────────
async def node_decide(s: State) -> State:
    logger.info(f"[DECIDE] intent={s['intent']}")
    
    # Parallel: get customer + search memories
    customer  = get_customer(s["user_id"])
    memories  = await search_memory(s["user_id"], f"{s['intent']} {s['message'][:80]}", limit=8)
    
    # Count how many times this issue appeared before
    issue_count = sum(
        1 for m in memories
        if s["intent"] in m.get("metadata",{}).get("intent","")
        or s["intent"].replace("_"," ") in m.get("content","").lower()
    )
    
    escalated = (
        issue_count >= 3 or
        s["intent"] == "escalation_request" or
        s["entities"].get("urgency") == "high" and issue_count >= 2
    )
    memory_used = len(memories) > 0
    
    logger.info(f"[DECIDE] memories={len(memories)} issue_count={issue_count} escalated={escalated}")
    return {**s, "customer": customer, "memories": memories,
            "issue_count": issue_count, "escalated": escalated, "memory_used": memory_used}

# ── Node 3: ACT — call relevant tools ─────────────────────────────────────────
async def node_act(s: State) -> State:
    logger.info(f"[ACT] intent={s['intent']} entities={s['entities']}")
    results, tools_used = [], []
    ent = s["entities"]

    if s["intent"] in ("order_status", "delivery_issue"):
        oid = ent.get("order_id") or "ORD-UNKNOWN"
        results.append({"tool":"check_order","data": check_order(oid)})
        tools_used.append("check_order")

    if s["intent"] == "refund_request":
        oid = ent.get("order_id") or "ORD-UNKNOWN"
        amt = ent.get("amount") or 499.0
        results.append({"tool":"issue_refund","data": issue_refund(oid, amt)})
        tools_used.append("issue_refund")

    if s["escalated"] or s["intent"] in ("complaint","escalation_request"):
        t = create_ticket(s["user_id"], s["message"][:80],
                          priority="High" if s["issue_count"] >= 3 else "Medium")
        results.append({"tool":"create_ticket","data": t})
        tools_used.append("create_ticket")

    return {**s, "tool_results": results, "tools_used": tools_used}

# ── Node 4: RESPOND — generate full contextual reply ─────────────────────────
async def node_respond(s: State) -> State:
    logger.info("[RESPOND] generating reply")
    c = s["customer"]

    # Build memory context string
    mem_ctx = ""
    if s["memories"]:
        snippets = []
        for m in s["memories"][-5:]:
            content = m.get("content","")
            ts = m.get("metadata",{}).get("ts","")[:10]
            snippets.append(f"  [{ts}] {content[:200]}")
        mem_ctx = "PAST INTERACTIONS FROM MEMORY:\n" + "\n".join(snippets)

    # Build tool context string
    tool_ctx = ""
    if s["tool_results"]:
        parts = []
        for t in s["tool_results"]:
            parts.append(f"{t['tool'].upper()}:\n{json.dumps(t['data'], indent=2)}")
        tool_ctx = "LIVE TOOL DATA:\n" + "\n\n".join(parts)

    # Escalation instruction
    esc_note = ""
    if s["escalated"]:
        ticket = next((t["data"] for t in s["tool_results"] if t["tool"]=="create_ticket"), {})
        esc_note = f"""
IMPORTANT: This customer has had this issue {s['issue_count']}+ times. 
You MUST escalate. Reference ticket ID: {ticket.get('ticket_id','TKT-XXXXX')}.
Express sincere apology. Offer concrete compensation (voucher/priority support)."""
    elif s["issue_count"] >= 2:
        esc_note = f"\nNOTE: This customer reported a similar issue {s['issue_count']} times before. Acknowledge this, show extra empathy, offer proactive help."

    system = f"""You are Aria, an expert AI customer support agent for ShopSmart — India's premium e-commerce platform.

CUSTOMER PROFILE:
  Name: {c.get('name','Valued Customer')}
  Tier: {c.get('tier','Standard')} member since {c.get('since','')}
  Total orders: {c.get('orders',0)}
  Email: {c.get('email','')}

{mem_ctx}

{tool_ctx}
{esc_note}

RESPONSE RULES:
1. Address the customer by first name naturally (not every sentence)
2. If you have past memory context, EXPLICITLY reference it: "I can see from your history that...", "Last time you reported...", "Since you've had this issue before..."
3. If you have tool data, use the EXACT values (order status, refund ID, ticket ID etc.)
4. Be warm, empathetic, solution-focused
5. Give concrete next steps, not vague promises
6. For payment/refund issues: give timeline and reference numbers
7. Keep response 3-6 sentences, conversational not robotic
8. NEVER say you don't have access to their account — you do (it's shown above)
9. NEVER give a generic response — every response must feel personalized"""

    user_prompt = f"Intent: {s['intent']}\nCustomer message: {s['message']}"
    reply = await llm_call(system, user_prompt, 500)
    return {**s, "reply": reply}

# ── Node 5: REFLECT — store everything in Hindsight ──────────────────────────
async def node_reflect(s: State) -> State:
    logger.info("[REFLECT] storing to Hindsight")
    
    # Store the full interaction
    await store_memory(
        s["user_id"],
        f"User: {s['message']} | Agent: {s['reply'][:300]}",
        metadata={
            "intent": s["intent"],
            "issue": s["intent"],
            "escalated": s["escalated"],
            "tools_used": s["tools_used"],
            "issue_count": s["issue_count"],
            "type": "interaction",
        }
    )
    
    # Store reflection insight
    if s["issue_count"] >= 2:
        insight = (
            f"User {s['user_id']} has reported '{s['intent']}' {s['issue_count']+1} times. "
            f"{'Escalated.' if s['escalated'] else 'Monitor closely.'} "
            f"Last message: {s['message'][:100]}"
        )
        await store_memory(
            s["user_id"],
            insight,
            metadata={"type":"reflection","intent":s["intent"],"count":s["issue_count"]+1}
        )
    
    reflection = f"Stored interaction. Issue count: {s['issue_count']+1}. Escalated: {s['escalated']}."
    return {**s, "reflection": reflection}

# ── Build graph ────────────────────────────────────────────────────────────────
def build_graph():
    g = StateGraph(State)
    g.add_node("think",   node_think)
    g.add_node("decide",  node_decide)
    g.add_node("act",     node_act)
    g.add_node("respond", node_respond)
    g.add_node("reflect", node_reflect)
    g.set_entry_point("think")
    g.add_edge("think",   "decide")
    g.add_edge("decide",  "act")
    g.add_edge("act",     "respond")
    g.add_edge("respond", "reflect")
    g.add_edge("reflect", END)
    return g.compile()

_graph = build_graph()

async def run_agent(user_id: str, message: str) -> dict:
    initial: State = {
        "user_id": user_id, "message": message,
        "intent": "", "customer": {}, "memories": [],
        "tool_results": [], "tools_used": [], "reply": "",
        "escalated": False, "issue_count": 0,
        "memory_used": False, "reflection": "", "entities": {},
    }
    final = await _graph.ainvoke(initial)
    return {
        "reply":            final["reply"],
        "intent":           final["intent"],
        "used_tools":       final["tools_used"],
        "memory_used":      final["memory_used"],
        "escalated":        final["escalated"],
        "issue_count":      final["issue_count"],
        "reflection":       final["reflection"],
        "customer_name":    final["customer"].get("name",""),
        "customer_tier":    final["customer"].get("tier",""),
        "memories_found":   len(final["memories"]),
        "tool_results":     final["tool_results"],
    }
