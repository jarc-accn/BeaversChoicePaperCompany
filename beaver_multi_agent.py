"""
beaver_multi_agent.py
---------------------
Beaver's Choice Paper Company: multi-agent inventory, quotation, and sales
system. Single-file implementation following BeaversChoiceMultiAgentDesignPlan.md.

Architecture: four agents (Orchestrator, Inventory, Quotation, Sales) with
centralized deterministic orchestration. SQLite access goes exclusively through
the starter helpers in project_starter.py (no raw-SQL reimplementation).
Framework: pydantic-ai for agent definitions, Pydantic models, and tool
wrappers. Orchestration is deterministic, so the system runs end-to-end
without an LLM endpoint or API key.

Section 6 layout:
  1. Imports and configuration
  2. Database initialization
  3. Starter helper functions (reused from project_starter)
  4. Pydantic data models
  5. Framework-compatible tool wrappers
  6. Four agent definitions
  7. Deterministic pricing, inventory, and delivery rules
  8. Orchestration and state transitions
  9. Customer response formatting
  10. Evaluation and CSV output
  11. Main entry point
"""

from __future__ import annotations

import os
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

import project_starter as starter

try:
    from pydantic_ai import Agent
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    PYDANTIC_AI_AVAILABLE = True
except Exception:  # pragma: no cover - allows import without pydantic-ai
    PYDANTIC_AI_AVAILABLE = False
    Agent = None  # type: ignore[assignment]
    OpenAIChatModel = None  # type: ignore[assignment]
    OpenAIProvider = None  # type: ignore[assignment]

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

# ---------------------------------------------------------------------------
# 1. Imports and configuration
# ---------------------------------------------------------------------------

DB_PATH = starter.DB_PATH
SEED_CASH = starter.SEED_CASH
MIN_MARGIN = starter.MIN_MARGIN

# Quantity discount tiers (design plan section 3.3, illustrative policy)
DISCOUNT_TIERS = [
    (1000, Decimal("0.08")),
    (500, Decimal("0.05")),
    (100, Decimal("0.03")),
    (1, Decimal("0.00")),
]

# Intent names (design plan section 3.1)
INTENT_INVENTORY_INQUIRY = "INVENTORY_INQUIRY"
INTENT_QUOTE_REQUEST = "QUOTE_REQUEST"
INTENT_PURCHASE_REQUEST = "PURCHASE_REQUEST"
INTENT_REORDER_REQUEST = "REORDER_REQUEST"
INTENT_GENERAL_INQUIRY = "GENERAL_INQUIRY"

# Order statuses (design plan section 5)
STATUS_PENDING = "PENDING"
STATUS_QUOTED = "QUOTED"
STATUS_FULFILLED = "FULFILLED"
STATUS_REJECTED = "REJECTED"
STATUS_ERROR = "ERROR"


def money(value: Decimal) -> str:
    """Format a Decimal as a two-decimal currency string."""
    return str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# 2. Database initialization
# ---------------------------------------------------------------------------

def initialize_database(reset: bool = False) -> None:
    """Create tables and seed inventory + opening cash balance (starter helper)."""
    starter.init_database(reset=reset)


# ---------------------------------------------------------------------------
# 3. Starter helper functions
# ---------------------------------------------------------------------------
# All helpers are imported from project_starter and reused verbatim. No raw-SQL
# reimplementation of starter helpers (see STARTER_REVIEW.md).
# Exposed: get_all_inventory, get_inventory, get_cash_balance, record_transaction,
#   purchase_from_supplier, supplier_delivery_date, record_quote,
#   generate_financial_report, reset_database, init_database.


# ---------------------------------------------------------------------------
# 4. Pydantic data models
# ---------------------------------------------------------------------------

class ProductInventory(BaseModel):
    paper_type: str
    quantity: int
    unit_cost: Decimal
    unit_price: Decimal
    reorder_threshold: int
    supplier_lead_time_days: int


class InventoryCheck(BaseModel):
    paper_type: str
    quantity_requested: int
    quantity_available: int
    sufficient: bool
    reorder_needed: bool
    supplier_lead_time_days: int
    earliest_delivery: Optional[date] = None


class PriceQuote(BaseModel):
    paper_type: str
    quantity: int
    unit_price: Decimal
    discount_rate: Decimal
    discount_amount: Decimal
    subtotal: Decimal
    final_price: Decimal
    quote_id: Optional[str] = None
    valid: bool = True
    note: Optional[str] = None


class SalesOutcome(BaseModel):
    fulfilled: bool
    reason: str
    transaction_id: Optional[str] = None
    final_total: Optional[Decimal] = None
    delivery_date: Optional[date] = None


class CustomerRequest(BaseModel):
    request_id: str
    customer_name: str
    paper_type: str
    quantity: Optional[int] = None
    requested_delivery_date: Optional[str] = None
    budget: Optional[str] = None


class OrchestratorResponse(BaseModel):
    request_id: str
    intent: str
    customer_message: str
    fulfilled: bool = False
    rejection_reason: Optional[str] = None


# ---------------------------------------------------------------------------
# 5. Framework-compatible tool wrappers
# ---------------------------------------------------------------------------
# The seven rubric-listed helpers (create_transaction, get_all_inventory,
# get_stock_level, get_supplier_delivery_date, get_cash_balance,
# generate_financial_report, search_quote_history) plus record_quote and
# purchase_from_supplier are exposed as plain functions. They are registered as
# tools on the pydantic-ai agents (section 6) and called directly by the
# deterministic coordinator (section 8).


def create_transaction(
    tx_type: str,
    paper_type: str,
    quantity: int,
    unit_price: Decimal,
    total: Decimal,
    order_id: Optional[str] = None,
) -> str:
    """Record a sale or restock transaction. Wrapper around starter.record_transaction."""
    assert tx_type in ("sale", "restock"), "tx_type must be 'sale' or 'restock'"
    return starter.record_transaction(
        tx_type, paper_type, int(quantity), Decimal(unit_price), Decimal(total), order_id
    )


def get_stock_level(paper_type: str) -> Dict[str, Any]:
    """Return a quantity-focused view of one inventory row (starter.get_inventory)."""
    inv = starter.get_inventory(paper_type)
    if inv is None:
        return {
            "paper_type": paper_type,
            "quantity": 0,
            "available": False,
            "error": f"Unknown product '{paper_type}'.",
        }
    return {
        "paper_type": inv["paper_type"],
        "quantity": inv["quantity"],
        "unit_cost": inv["unit_cost"],
        "unit_price": inv["unit_price"],
        "reorder_threshold": inv["reorder_threshold"],
        "supplier_lead_time_days": inv["supplier_lead_time_days"],
        "available": True,
    }


def get_all_inventory() -> List[Dict[str, Any]]:
    """Return every inventory row (starter helper)."""
    return starter.get_all_inventory()


def get_supplier_delivery_date(paper_type: str) -> Optional[date]:
    """Earliest supplier delivery date for a paper type (starter helper)."""
    return starter.supplier_delivery_date(paper_type)


def get_cash_balance() -> Decimal:
    """Current cash balance (starter helper)."""
    return starter.get_cash_balance()


def generate_financial_report() -> Dict[str, Any]:
    """Financial outcomes report (starter helper, read-only)."""
    return starter.generate_financial_report()


def search_quote_history(paper_type: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Read-only search of historical quotes for a paper type.

    The starter provides no quote-history reader, so this read-only,
    parameterized query over the quotes table is added here. It never mutates
    data and is used only by the Quotation agent for price comparison.
    """
    conn = starter.get_connection()
    try:
        rows = conn.execute(
            """
            SELECT quote_id, paper_type, quantity, unit_price, discount_rate,
                   total, timestamp, fulfilled
            FROM quotes
            WHERE paper_type = ?
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (paper_type, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def record_quote(
    paper_type: str,
    quantity: int,
    unit_price: Decimal,
    discount_rate: Decimal,
    total: Decimal,
) -> str:
    """Persist a generated quote (starter helper)."""
    return starter.record_quote(
        paper_type, quantity, Decimal(unit_price), Decimal(discount_rate), Decimal(total)
    )


def purchase_from_supplier(
    paper_type: str, quantity: int, needed_by: date
) -> Dict[str, Any]:
    """Restock from supplier if delivery is feasible and cash suffices (starter helper)."""
    return starter.purchase_from_supplier(paper_type, int(quantity), needed_by)


# ---------------------------------------------------------------------------
# 6. Four agent definitions
# ---------------------------------------------------------------------------
# pydantic-ai Agent objects are built only when a model is configured
# (OPENAI_API_KEY / BEAVER_OPENAI_API_KEY). With no LLM endpoint available the
# agent names still exist (None placeholders) and the deterministic coordinator
# in section 8 does the work using the same tool functions.


def _openai_model():
    if not PYDANTIC_AI_AVAILABLE:
        return None
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("BEAVER_OPENAI_API_KEY")
    if not api_key:
        return None
    model_name = os.environ.get("BEAVER_MODEL", "gpt-4o-mini")
    return OpenAIChatModel(model_name, provider=OpenAIProvider(api_key=api_key))


def build_inventory_agent():
    if Agent is None:
        return None
    agent = Agent(model=_openai_model(), output_type=InventoryCheck, name="inventory_agent")

    @agent.tool_plain
    def get_all_inventory_tool() -> List[Dict[str, Any]]:
        return get_all_inventory()

    @agent.tool_plain
    def get_stock_level_tool(paper_type: str) -> Dict[str, Any]:
        return get_stock_level(paper_type)

    @agent.tool_plain
    def get_supplier_delivery_date_tool(paper_type: str) -> Optional[date]:
        return get_supplier_delivery_date(paper_type)

    @agent.tool_plain
    def get_cash_balance_tool() -> Decimal:
        return get_cash_balance()

    @agent.tool_plain
    def create_transaction_tool(
        tx_type: str,
        paper_type: str,
        quantity: int,
        unit_price: Decimal,
        total: Decimal,
        order_id: Optional[str] = None,
    ) -> str:
        return create_transaction(tx_type, paper_type, quantity, unit_price, total, order_id)

    return agent


def build_quotation_agent():
    if Agent is None:
        return None
    agent = Agent(model=_openai_model(), output_type=PriceQuote, name="quotation_agent")

    @agent.tool_plain
    def search_quote_history_tool(paper_type: str, limit: int = 5) -> List[Dict[str, Any]]:
        return search_quote_history(paper_type, limit)

    @agent.tool_plain
    def record_quote_tool(
        paper_type: str,
        quantity: int,
        unit_price: Decimal,
        discount_rate: Decimal,
        total: Decimal,
    ) -> str:
        return record_quote(paper_type, quantity, unit_price, discount_rate, total)

    return agent


def build_sales_agent():
    if Agent is None:
        return None
    agent = Agent(model=_openai_model(), output_type=SalesOutcome, name="sales_agent")

    @agent.tool_plain
    def get_stock_level_tool(paper_type: str) -> Dict[str, Any]:
        return get_stock_level(paper_type)

    @agent.tool_plain
    def get_supplier_delivery_date_tool(paper_type: str) -> Optional[date]:
        return get_supplier_delivery_date(paper_type)

    @agent.tool_plain
    def create_transaction_tool(
        tx_type: str,
        paper_type: str,
        quantity: int,
        unit_price: Decimal,
        total: Decimal,
        order_id: Optional[str] = None,
    ) -> str:
        return create_transaction(tx_type, paper_type, quantity, unit_price, total, order_id)

    @agent.tool_plain
    def get_cash_balance_tool() -> Decimal:
        return get_cash_balance()

    @agent.tool_plain
    def generate_financial_report_tool() -> Dict[str, Any]:
        return generate_financial_report()

    return agent


def build_orchestrator_agent():
    if Agent is None:
        return None
    agent = Agent(model=_openai_model(), output_type=OrchestratorResponse, name="orchestrator_agent")
    return agent


inventory_agent = build_inventory_agent()
quotation_agent = build_quotation_agent()
sales_agent = build_sales_agent()
orchestrator_agent = build_orchestrator_agent()

AGENTS = {
    "orchestrator": orchestrator_agent,
    "inventory": inventory_agent,
    "quotation": quotation_agent,
    "sales": sales_agent,
}


# ---------------------------------------------------------------------------
# 7. Deterministic pricing, inventory, and delivery rules (stub)
# ---------------------------------------------------------------------------
# Implemented in full in the next commit; this stub keeps the module importable
# and the evaluation entry point present while agent setup is committed.

def discount_rate_for(quantity: int) -> Decimal:
    """Return the bulk discount rate for a quantity (design plan section 3.3)."""
    for threshold, rate in DISCOUNT_TIERS:
        if quantity >= threshold:
            return rate
    return Decimal("0.00")


def compute_quote(paper_type: str, quantity: int) -> PriceQuote:
    """Deterministic quote: unit price from inventory, bulk discount, margin floor."""
    if quantity <= 0:
        return PriceQuote(
            paper_type=paper_type,
            quantity=quantity,
            unit_price=Decimal("0"),
            discount_rate=Decimal("0"),
            discount_amount=Decimal("0"),
            subtotal=Decimal("0"),
            final_price=Decimal("0"),
            valid=False,
            note="Quantity must be a positive whole number.",
        )
    inv = starter.get_inventory(paper_type)
    if inv is None:
        return PriceQuote(
            paper_type=paper_type,
            quantity=quantity,
            unit_price=Decimal("0"),
            discount_rate=Decimal("0"),
            discount_amount=Decimal("0"),
            subtotal=Decimal("0"),
            final_price=Decimal("0"),
            valid=False,
            note=f"Unknown product '{paper_type}'.",
        )
    unit_price = inv["unit_price"]
    min_price = inv["unit_cost"] * (Decimal("1") + MIN_MARGIN)
    note = None
    if unit_price < min_price:
        unit_price = min_price
        note = "Unit price adjusted to the configured minimum margin floor."
    rate = discount_rate_for(quantity)
    subtotal = unit_price * quantity
    discount_amount = (subtotal * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    final_price = subtotal - discount_amount
    return PriceQuote(
        paper_type=paper_type,
        quantity=quantity,
        unit_price=unit_price,
        discount_rate=rate,
        discount_amount=discount_amount,
        subtotal=subtotal,
        final_price=final_price,
        valid=True,
        note=note,
    )


def check_inventory(paper_type: str, quantity: int) -> InventoryCheck:
    """Inventory agent decision: availability, reorder need, supplier ETA."""
    inv = starter.get_inventory(paper_type)
    if inv is None:
        return InventoryCheck(
            paper_type=paper_type,
            quantity_requested=quantity,
            quantity_available=0,
            sufficient=False,
            reorder_needed=False,
            supplier_lead_time_days=0,
        )
    sufficient = inv["quantity"] >= quantity
    reorder_needed = inv["quantity"] < inv["reorder_threshold"]
    earliest = starter.supplier_delivery_date(paper_type)
    return InventoryCheck(
        paper_type=paper_type,
        quantity_requested=quantity,
        quantity_available=inv["quantity"],
        sufficient=sufficient,
        reorder_needed=reorder_needed,
        supplier_lead_time_days=inv["supplier_lead_time_days"],
        earliest_delivery=earliest,
    )


def delivery_feasible(requested_date_str: Optional[str], earliest: Optional[date]) -> tuple[bool, str]:
    """Feasible when stock commits immediately (earliest=None) or supplier
    delivers on/before the requested date."""
    if requested_date_str is None:
        return True, "no delivery date specified"
    try:
        requested = date.fromisoformat(requested_date_str)
    except ValueError:
        return False, f"Invalid delivery date '{requested_date_str}'."
    if earliest is None:
        return True, "in stock: available for immediate delivery"
    if earliest <= requested:
        return True, f"supplier delivery expected {earliest.isoformat()}, on time"
    return False, f"supplier delivery expected {earliest.isoformat()}, after requested date {requested.isoformat()}"


# ---------------------------------------------------------------------------
# 8. Orchestration and state transitions (stub)
# ---------------------------------------------------------------------------

_REQUEST_MESSAGES: Dict[str, str] = {}


def _classify_intent(request: Dict[str, Any]) -> str:
    paper_type = request.get("paper_type")
    quantity = request.get("quantity")
    budget = request.get("budget")
    if not paper_type:
        return INTENT_GENERAL_INQUIRY
    if budget is not None and quantity is not None:
        return INTENT_PURCHASE_REQUEST
    if quantity is not None:
        return INTENT_QUOTE_REQUEST
    return INTENT_INVENTORY_INQUIRY


def process_request(request: Dict[str, Any]) -> Dict[str, Any]:
    """Orchestrator entry point used by starter.run_starter_evaluation.

    Stub for the agent-setup commit: returns a structured not-implemented
    result. Full deterministic orchestration is implemented in the next step.
    """
    request_id = str(request.get("request_id", ""))
    _REQUEST_MESSAGES[request_id] = (
        f"Orchestration for {request.get('paper_type', 'the item')} is not yet implemented."
    )
    return {
        "fulfilled": False,
        "reason": "orchestration not yet implemented",
        "transaction_id": None,
        "final_total": None,
        "delivery_date": None,
    }


def get_customer_message(request_id: str) -> Optional[str]:
    return _REQUEST_MESSAGES.get(str(request_id))


# ---------------------------------------------------------------------------
# 9-11. Customer response formatting, evaluation, main (stub)
# ---------------------------------------------------------------------------

def format_customer_response(request: Dict[str, Any], intent: str, outcome: SalesOutcome) -> str:
    return outcome.reason or "I couldn't determine how to help."


def run_evaluation(
    csv_path: str = "quote_requests_sample.csv", output_path: str = "test_results.csv"
) -> List[Dict[str, Any]]:
    return starter.run_starter_evaluation(process_request, csv_path=csv_path, output_path=output_path)


def main() -> None:
    starter.reset_database()
    run_evaluation()
    print("Evaluation complete -> test_results.csv")


if __name__ == "__main__":
    main()
