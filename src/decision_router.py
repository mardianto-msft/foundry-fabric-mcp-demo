"""Router for the declarative workflow backed by Microsoft-Decision-1.1.

Decision-1.1 does not generate text; it answers typed questions with probabilities. One request asks five yes/no
checkpoints about *what the question asks for*; fixed rules map them to specialists. The router returns the same
`route_plan` JSON the workflow expects from a router agent (`<specialist>_question` + `clarification`).
"""
import ast
import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import requests
from agent_framework import AgentResponse, Message
from opentelemetry import trace

SPECIALISTS = ("product", "sales", "customer", "inventory")
DOMAINS = {
    "product": "product catalog, prices, costs, margins and best/worst-selling products",
    "sales": "revenue and orders by channel, territory and period, sales reps and quota",
    "customer": "online customer segments and what they buy",
    "inventory": "stock levels, inventory value and stock-out risk",
}
CONTEXT = ("Adventure Works Cycles is a bike company. Its analytics data (Dec 2010 - Jan 2014) covers sales, products, "
           "online customers and inventory.")
CLARIFICATION = (
    "I can only answer questions about Adventure Works Cycles business data (Dec 2010 - Jan 2014): sales and revenue "
    "by channel, territory, period and sales rep; products, prices, costs and margins; online customer segments and "
    "what they buy; and inventory, stock levels and stock-out risk. For example: \"Which 3 bikes generated the most "
    "revenue in 2013, and do we have enough stock of them?\"")

CHECKPOINTS: dict[str, dict[str, Any]] = {
    "in_scope": {"type": "noul", "instructions": "Can Adventure Works Cycles' own business data answer this request?",
        "criteria": {"true": "Asks about Adventure Works sales, products, prices, customers, sales reps, territories or stock",
                     "false": "General knowledge, chit-chat, creative writing, weather, or anything outside the company's data"}},
    "asks_stock": {"type": "noul", "instructions": "Does the request ask about stock / inventory?",
        "criteria": {"true": "Asks about stock on hand, inventory value, units received or shipped, days of supply, reorder "
                             "or stock-out risk, or whether there is enough stock",
                     "false": "Does not ask about stock or inventory"}},
    "asks_customer_segments": {"type": "noul", "instructions": "Does the request ask about customers or customer segments?",
        "criteria": {"true": "Asks about customer demographics or segments (age, gender, income, education, occupation, "
                             "customer country), how many customers, or what a group of customers buys or spends",
                     "false": "Does not mention customer characteristics or customer groups"}},
    "asks_product_details": {"type": "noul",
        "instructions": "Does the request ask about product catalog details or product-level performance?",
        "criteria": {"true": "Asks about list or dealer price, cost, list or realized margin of products/categories, or which "
                             "products / subcategories / models sell best or worst, or promotion/discount impact",
                     "false": "Does not ask about prices, costs, margins or ranking specific products"}},
    "asks_sales_org": {"type": "noul",
        "instructions": "Does the request ask about sales performance by channel, territory, time, or sales team?",
        "criteria": {"true": "Asks about revenue or orders by Internet/Reseller channel, sales territory or region, period "
                             "trend, sales reps, quota or targets",
                     "false": "Does not ask about channels, territories, time trends or sales reps"}},
}


class DecisionError(RuntimeError):
    pass


def select_specialists(p: dict[str, float], threshold: float = 0.5) -> list[str]:
    """Map checkpoint probabilities to specialists (empty list = out of scope)."""
    if p["in_scope"] < threshold:
        return []
    picked = set()
    if p["asks_stock"] >= threshold:
        picked.add("inventory")
    if p["asks_customer_segments"] >= threshold:
        picked.add("customer")
    # The customer specialist owns "what a segment buys/spends", so it replaces product and sales for those parts.
    if p["asks_product_details"] >= threshold and "customer" not in picked:
        picked.add("product")
    if p["asks_sales_org"] >= threshold and "customer" not in picked:
        picked.add("sales")
    return [s for s in SPECIALISTS if s in picked]


def route_plan(question: str, specialists: list[str]) -> dict[str, str]:
    plan = {f"{s}_question": "" for s in SPECIALISTS}
    for s in specialists:
        plan[f"{s}_question"] = question if len(specialists) == 1 else (
            f"{question}\n\nAnswer only the part about {DOMAINS[s]}.")
    plan["clarification"] = "" if specialists else CLARIFICATION
    return plan


def _unwrap(text: str) -> str:
    """Workflows that pass `UserMessage(...)` deliver the str() of a {"role", "text"} dict; recover the text."""
    if text.startswith("{'role'"):
        try:
            value = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            return text
        if isinstance(value, dict):
            return str(value.get("text") or value.get("content") or "")
    return text


def _last_user_text(messages: Any) -> str:
    if isinstance(messages, str):
        return _unwrap(messages)
    if isinstance(messages, Message):
        return _unwrap(messages.text)
    for m in reversed(list(messages or [])):
        if isinstance(m, str):
            return _unwrap(m)
        if getattr(m, "role", None) == "user":
            return _unwrap(m.text)
    return ""


@dataclass
class DecisionRouter:
    """Custom MAF agent (SupportsAgentRun) bound to the workflow's `orchestrator-router` name."""

    endpoint: str
    deployment: str
    credential: Any
    threshold: float = 0.5
    timeout: float = 10.0
    name: str = "orchestrator-router"
    id: str = "decision-router"
    description: str = "Routes questions to specialists with Microsoft-Decision-1.1"
    last_decision: dict[str, Any] | None = field(default=None, init=False)

    def decide(self, question: str) -> dict[str, Any]:
        token = self.credential.get_token("https://cognitiveservices.azure.com/.default").token
        body = {"model": self.deployment, "state": {"request": question, "context": CONTEXT}, "questions": CHECKPOINTS}
        start = time.perf_counter()
        for attempt in range(3):
            try:
                r = requests.post(f"{self.endpoint.rstrip('/')}/providers/microsoft/v1/systemone", json=body,
                                  headers={"Authorization": f"Bearer {token}"}, timeout=self.timeout)
            except requests.RequestException as e:
                raise DecisionError(f"Decision endpoint unreachable: {e}") from e
            if r.status_code == 429 and attempt < 2:
                time.sleep(min(int(r.headers.get("Retry-After", 2)), 10))
                continue
            break
        if r.status_code != 200:
            raise DecisionError(f"Decision endpoint returned HTTP {r.status_code}: {r.text[:200]}")
        answers = r.json()["answers"]
        probs = {k: float(answers[k]["noul"]) for k in CHECKPOINTS}
        specialists = select_specialists(probs, self.threshold)
        return {"probabilities": probs, "specialists": specialists,
                "latency_ms": round((time.perf_counter() - start) * 1000),
                "plan": route_plan(question, specialists)}

    async def run(self, messages: Any = None, *, stream: bool = False, session: Any = None, **kwargs: Any) -> AgentResponse:
        if stream:
            raise NotImplementedError("DecisionRouter does not stream")
        question = _last_user_text(messages)
        self.last_decision = await asyncio.to_thread(self.decide, question)
        span = trace.get_current_span()
        span.set_attribute("aw.router.specialists", ",".join(self.last_decision["specialists"]) or "none")
        span.set_attribute("aw.router.latency_ms", self.last_decision["latency_ms"])
        for name, p in self.last_decision["probabilities"].items():
            span.set_attribute(f"aw.router.p.{name}", round(p, 3))
        return AgentResponse(messages=[Message(role="assistant", contents=[json.dumps(self.last_decision["plan"])])],
                             agent_id=self.id)

    def create_session(self, **kwargs: Any) -> Any:
        return None

    def get_session(self, *args: Any, **kwargs: Any) -> Any:
        return None
