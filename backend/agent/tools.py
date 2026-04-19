"""Mock business tools — replace with real APIs in production."""
import random, logging
from datetime import datetime, timedelta

logger = logging.getLogger("tools")

CUSTOMERS = {
    "customer1": {"name": "Priya Sharma",  "email": "priya@example.com",  "tier": "Gold",     "orders": 24, "since": "2022-03-15"},
    "customer2": {"name": "Rahul Mehta",   "email": "rahul@example.com",   "tier": "Silver",   "orders": 8,  "since": "2023-07-01"},
    "customer3": {"name": "Ananya Iyer",   "email": "ananya@example.com",  "tier": "Platinum", "orders": 51, "since": "2021-11-20"},
    "customer4": {"name": "Vikram Nair",   "email": "vikram@example.com",  "tier": "Bronze",   "orders": 3,  "since": "2024-02-10"},
}

STATUSES = ["Processing", "Shipped", "Out for Delivery", "Delivered",
            "Cancelled", "Payment Failed", "Refund Initiated", "Return Accepted"]

def get_customer(user_id: str) -> dict:
    c = CUSTOMERS.get(user_id, {"name": "Valued Customer", "email": "n/a",
                                "tier": "Silver", "orders": 0, "since": "2024-01-01"})
    return {"user_id": user_id, **c, "found": user_id in CUSTOMERS}

def check_order(order_id: str) -> dict:
    idx = abs(hash(order_id)) % len(STATUSES)
    status = STATUSES[idx]
    eta = (datetime.now() + timedelta(days=random.randint(1,5))).strftime("%d %b %Y")
    carriers = ["BlueDart", "FedEx", "Delhivery", "DTDC", "Ekart"]
    return {
        "order_id": order_id,
        "status": status,
        "eta": eta if status not in ("Delivered","Cancelled") else None,
        "carrier": carriers[abs(hash(order_id+order_id)) % len(carriers)],
        "last_update": datetime.now().strftime("%d %b %Y, %I:%M %p"),
        "tracking": f"https://track.shopsmart.in/{order_id}",
    }

def issue_refund(order_id: str, amount: float) -> dict:
    ref_id = f"REF{abs(hash(order_id))%90000+10000}"
    return {
        "refund_id": ref_id,
        "order_id": order_id,
        "amount": amount,
        "status": "Initiated",
        "eta": "3-5 business days",
        "mode": "Original payment method",
    }

def create_ticket(user_id: str, issue: str, priority: str = "Medium") -> dict:
    ticket_id = f"TKT{abs(hash(user_id+issue))%90000+10000}"
    return {
        "ticket_id": ticket_id,
        "user_id": user_id,
        "issue": issue[:80],
        "priority": priority,
        "status": "Open",
        "assigned_to": "Support Team",
        "eta": "24 hours",
    }
