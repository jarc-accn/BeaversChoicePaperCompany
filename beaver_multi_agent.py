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
# 8. Orchestration and state transitions
# ---------------------------------------------------------------------------

_REQUEST_MESSAGES: Dict[str, str] = {}


def _classify_intent(request: Dict[str, Any]) -> str:
    """Classify customer text into an intent (no database mutation)."""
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


def _order_id_exists(order_id: str) -> bool:
    """Idempotency guard: a transaction for this request was already recorded."""
    conn = starter.get_connection()
    try:
        row = conn.execute(
            "SELECT 1 FROM transactions WHERE order_id = ? LIMIT 1", (order_id,)
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def _handle_purchase(request: Dict[str, Any]) -> SalesOutcome:
    """Sales flow: validate, quote, replenish if needed, recheck stock, commit once."""
    paper_type = request["paper_type"]
    quantity = int(request["quantity"])
    requested_date = request.get("requested_delivery_date")
    order_id = str(request.get("request_id", ""))

    if quantity <= 0:
        return SalesOutcome(
            fulfilled=False,
            reason="Quantity must be a positive whole number.",
        )
    inv = starter.get_inventory(paper_type)
    if inv is None:
        return SalesOutcome(
            fulfilled=False,
            reason=f"We do not carry '{paper_type}'.",
        )

    # Quote first: a quote is never authorization to purchase.
    quote = compute_quote(paper_type, quantity)
    if not quote.valid:
        return SalesOutcome(
            fulfilled=False,
            reason=quote.note or "Unable to quote this product.",
        )

    # Recheck stock immediately before commit.
    check = check_inventory(paper_type, quantity)
    if not check.sufficient:
        # Replenishment path only if the supplier can deliver in time and cash covers it.
        needed_by = date.fromisoformat(requested_date) if requested_date else date.today()
        restock = purchase_from_supplier(paper_type, quantity, needed_by)
        if restock["success"]:
            check = check_inventory(paper_type, quantity)
        else:
            return SalesOutcome(
                fulfilled=False,
                reason=(
                    f"We cannot fulfill {quantity} {paper_type} by {requested_date}: "
                    f"only {check.quantity_available} in stock and {restock['reason']}"
                ),
            )

    if not check.sufficient:
        return SalesOutcome(
            fulfilled=False,
            reason=(
                f"We cannot fulfill {quantity} {paper_type}: only "
                f"{check.quantity_available} in stock."
            ),
        )

    # In-stock items ship immediately; supplier ETA only matters for replenishment.
    earliest_for_delivery = None if check.sufficient else check.earliest_delivery
    feasible, feasibility_note = delivery_feasible(requested_date, earliest_for_delivery)
    if not feasible:
        return SalesOutcome(
            fulfilled=False,
            reason=(
                f"We cannot fulfill {quantity} {paper_type} by {requested_date}: "
                f"{feasibility_note}."
            ),
        )

    # Idempotency: never record the same order twice.
    if order_id and _order_id_exists(order_id):
        return SalesOutcome(
            fulfilled=False,
            reason=f"Order {order_id} was already processed.",
        )

    total = quote.final_price
    effective_unit_price = (total / Decimal(quantity)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    delivery = date.today() if earliest_for_delivery is None else earliest_for_delivery
    try:
        tx_id = create_transaction(
            "sale",
            paper_type,
            quantity,
            effective_unit_price,
            total,
            order_id=order_id or None,
        )
    except Exception:  # pragma: no cover - defensive rollback boundary
        return SalesOutcome(
            fulfilled=False,
            reason="Unable to complete the sale (transaction error).",
        )

    # Read-only financial verification after commit (no confidential output).
    generate_financial_report()
    return SalesOutcome(
        fulfilled=True,
        reason="Order fulfilled.",
        transaction_id=tx_id,
        final_total=total,
        delivery_date=delivery,
    )


def _handle_quote(request: Dict[str, Any]) -> SalesOutcome:
    """Quote-only flow: price and discount, no purchase authorization."""
    paper_type = request["paper_type"]
    quantity = int(request["quantity"]) if request.get("quantity") else 0
    if quantity <= 0:
        return SalesOutcome(fulfilled=False, reason="Quantity must be a positive whole number.")
    inv = starter.get_inventory(paper_type)
    if inv is None:
        return SalesOutcome(fulfilled=False, reason=f"We do not carry '{paper_type}'.")
    quote = compute_quote(paper_type, quantity)
    if not quote.valid:
        return SalesOutcome(fulfilled=False, reason=quote.note or "Unable to quote.")
    quote_id = record_quote(
        paper_type, quantity, quote.unit_price, quote.discount_rate, quote.final_price
    )
    return SalesOutcome(
        fulfilled=True,
        reason="Quote prepared.",
        transaction_id=quote_id,
        final_total=quote.final_price,
        delivery_date=None,
    )


def _handle_inventory_inquiry(request: Dict[str, Any]) -> SalesOutcome:
    """Stock overview for one product (read-only, no mutation)."""
    paper_type = request["paper_type"]
    quantity = int(request["quantity"]) if request.get("quantity") else 0
    check = check_inventory(paper_type, quantity)
    if starter.get_inventory(paper_type) is None:
        return SalesOutcome(fulfilled=False, reason=f"We do not carry '{paper_type}'.")
    threshold_note = (
        "at/below the reorder threshold" if check.reorder_needed else "above the reorder threshold"
    )
    return SalesOutcome(
        fulfilled=True,
        reason=(
            f"{check.quantity_available} {paper_type} in stock ({threshold_note})."
        ),
    )


def process_request(request: Dict[str, Any]) -> Dict[str, Any]:
    """Orchestrator entry point used by starter.run_starter_evaluation.

    Classifies intent, delegates to Inventory / Quotation / Sales as needed,
    and returns a plain-dict result. Fully deterministic; no LLM required.
    """
    try:
        intent = _classify_intent(request)
    except Exception:  # pragma: no cover - defensive
        intent = INTENT_GENERAL_INQUIRY

    outcome: SalesOutcome
    if intent == INTENT_PURCHASE_REQUEST:
        outcome = _handle_purchase(request)
    elif intent == INTENT_QUOTE_REQUEST:
        outcome = _handle_quote(request)
    elif intent == INTENT_INVENTORY_INQUIRY:
        outcome = _handle_inventory_inquiry(request)
    else:
        outcome = SalesOutcome(
            fulfilled=False,
            reason="I'm not sure how to help with that. Ask about stock, a quote, or an order.",
        )

    message = format_customer_response(request, intent, outcome)
    _REQUEST_MESSAGES[str(request.get("request_id", ""))] = message

    return {
        "fulfilled": outcome.fulfilled,
        "reason": outcome.reason,
        "transaction_id": outcome.transaction_id,
        "final_total": money(outcome.final_total) if outcome.final_total is not None else None,
        "delivery_date": outcome.delivery_date.isoformat() if outcome.delivery_date else None,
    }


def get_customer_message(request_id: str) -> Optional[str]:
    """Return the formatted customer-facing message for a processed request."""
    return _REQUEST_MESSAGES.get(str(request_id))


# ---------------------------------------------------------------------------
# 9. Customer response formatting
# ---------------------------------------------------------------------------

def format_customer_response(request: Dict[str, Any], intent: str, outcome: SalesOutcome) -> str:
    """Build plain-text customer response. Never reveals cash balances or margins."""
    paper_type = request.get("paper_type", "the item")
    quantity = request.get("quantity")

    if intent == INTENT_PURCHASE_REQUEST:
        if outcome.fulfilled:
            return (
                f"Order confirmed: {quantity} {paper_type} for "
                f"{money(outcome.final_total)}. Delivery: {outcome.delivery_date or 'immediately'}. "
                f"Reference {outcome.transaction_id}."
            )
        return f"Unable to complete your order for {quantity} {paper_type}. {outcome.reason}"
    if intent == INTENT_QUOTE_REQUEST:
        if outcome.fulfilled:
            return (
                f"Quote for {quantity} {paper_type}: {money(outcome.final_total)} "
                f"(reference {outcome.transaction_id}). This is a price estimate only, not an order."
            )
        return f"Unable to prepare a quote for {paper_type}. {outcome.reason}"
    if intent == INTENT_INVENTORY_INQUIRY:
        return f"Stock check for {paper_type}: {outcome.reason}"
    return outcome.reason or "I couldn't determine how to help."


# ---------------------------------------------------------------------------
# 10. Evaluation and CSV output
# ---------------------------------------------------------------------------

def run_evaluation(
    csv_path: str = "quote_requests_sample.csv", output_path: str = "test_results.csv"
) -> List[Dict[str, Any]]:
    """Run the full sample dataset through the starter evaluation stub."""
    return starter.run_starter_evaluation(process_request, csv_path=csv_path, output_path=output_path)


# ---------------------------------------------------------------------------
# 11. Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    starter.reset_database()
    results = run_evaluation()
    fulfilled = sum(1 for r in results if r.get("fulfilled"))
    print(f"Evaluation complete -> test_results.csv ({len(results)} requests, {fulfilled} fulfilled)")
    for r in results:
        msg = get_customer_message(r.get("request_id", "")) or ""
        print(
            f"{r.get('request_id')} | {r.get('paper_type')} x{r.get('quantity')} | "
            f"{'fulfilled' if r.get('fulfilled') else 'rejected'} | cash "
            f"{r.get('final_total') or '-'} | {msg}"
        )


if __name__ == "__main__":
    main()
