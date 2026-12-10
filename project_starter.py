"""
project_starter.py
------------------
Starter infrastructure for the Beavers Choice Paper Company multi-agent
paper sales and inventory management system.

Provides:
  * SQLite database initialization (inventory, transactions, quotes, settings)
  * Helper functions that every agent MUST use (no raw-SQL reimplementation):
      get_all_inventory, get_inventory, get_cash_balance,
      record_transaction, purchase_from_supplier, supplier_delivery_date,
      record_quote, generate_financial_report, reset_database
  * An evaluation stub used to process quote_requests_sample.csv and
    emit test_results.csv.

Agents call these helpers rather than issuing their own SQL.
"""

from __future__ import annotations

import csv
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

DB_PATH = "beavers_choice.db"
SEED_CASH = Decimal("5000.00")
MIN_MARGIN = Decimal("0.20")  # 20% minimum margin over acquisition cost

# (paper_type, quantity, unit_cost, unit_price, reorder_threshold, supplier_lead_time_days)
SEED_INVENTORY = [
    ("A4 Bond", 500, Decimal("1.00"), Decimal("2.00"), 100, 2),
    ("A4 Cardstock", 200, Decimal("1.50"), Decimal("3.00"), 50, 3),
    ("A3 Poster", 50, Decimal("3.00"), Decimal("6.00"), 20, 5),
    ("Photo Glossy", 100, Decimal("2.00"), Decimal("4.50"), 30, 4),
    ("Label Sticker", 30, Decimal("0.50"), Decimal("1.20"), 10, 2),
]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_database(reset: bool = False) -> None:
    """Create tables and seed inventory + opening cash balance."""
    conn = get_connection()
    try:
        if reset:
            for table in ("transactions", "quotes", "inventory", "settings"):
                conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS inventory (
                paper_type TEXT PRIMARY KEY,
                quantity INTEGER NOT NULL,
                unit_cost TEXT NOT NULL,
                unit_price TEXT NOT NULL,
                reorder_threshold INTEGER NOT NULL,
                supplier_lead_time_days INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                paper_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price TEXT NOT NULL,
                total TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                order_id TEXT
            );
            CREATE TABLE IF NOT EXISTS quotes (
                quote_id TEXT PRIMARY KEY,
                paper_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price TEXT NOT NULL,
                discount_rate TEXT NOT NULL,
                total TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                fulfilled INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        existing = conn.execute("SELECT COUNT(*) AS c FROM inventory").fetchone()["c"]
        if reset or existing == 0:
            conn.executemany(
                "INSERT INTO inventory "
                "(paper_type, quantity, unit_cost, unit_price, reorder_threshold, supplier_lead_time_days) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [(p, q, str(c), str(pr), th, lt) for p, q, c, pr, th, lt in SEED_INVENTORY],
            )
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('cash_balance', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(SEED_CASH),),
            )
        conn.commit()
    finally:
        conn.close()


def reset_database() -> None:
    """Reset the database to its seeded initial state."""
    init_database(reset=True)


def _money(value: Decimal) -> str:
    return str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _get_setting(key: str) -> Optional[str]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else None
    finally:
        conn.close()


def _set_setting(key: str, value: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Starter helper functions (agents MUST use these, not raw SQL)
# ---------------------------------------------------------------------------

def get_all_inventory() -> List[Dict[str, Any]]:
    """Return every inventory row as a list of dicts. Read-only."""
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM inventory ORDER BY paper_type").fetchall()
        return [
            dict(
                paper_type=r["paper_type"],
                quantity=r["quantity"],
                unit_cost=Decimal(r["unit_cost"]),
                unit_price=Decimal(r["unit_price"]),
                reorder_threshold=r["reorder_threshold"],
                supplier_lead_time_days=r["supplier_lead_time_days"],
            )
            for r in rows
        ]
    finally:
        conn.close()


def get_inventory(paper_type: str) -> Optional[Dict[str, Any]]:
    """Return the inventory row for a single paper type, or None if unknown."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM inventory WHERE paper_type = ?", (paper_type,)
        ).fetchone()
        if row is None:
            return None
        return dict(
            paper_type=row["paper_type"],
            quantity=row["quantity"],
            unit_cost=Decimal(row["unit_cost"]),
            unit_price=Decimal(row["unit_price"]),
            reorder_threshold=row["reorder_threshold"],
            supplier_lead_time_days=row["supplier_lead_time_days"],
        )
    finally:
        conn.close()


def get_cash_balance() -> Decimal:
    """Return the current cash balance. Read-only."""
    raw = _get_setting("cash_balance")
    return Decimal(raw) if raw is not None else Decimal("0.00")


def record_transaction(
    tx_type: str,
    paper_type: str,
    quantity: int,
    unit_price: Decimal,
    total: Decimal,
    order_id: Optional[str] = None,
) -> str:
    """
    Record an irreversible financial/inventory transaction.

    'sale'   -> deducts inventory, adds cash
    'restock'-> adds inventory, deducts cash

    Returns the new transaction_id. Atomic (BEGIN/COMMIT with ROLLBACK on error).
    """
    assert tx_type in ("sale", "restock"), "tx_type must be 'sale' or 'restock'"
    transaction_id = f"TX-{uuid.uuid4().hex[:10]}"
    timestamp = datetime.now().isoformat()
    unit_price = Decimal(unit_price)
    total = Decimal(total)

    # Read current cash via the starter helper (single-threaded; sees committed state).
    current_cash = get_cash_balance()
    if tx_type == "sale":
        new_cash = current_cash + total
        qty_delta = -quantity
    else:
        new_cash = current_cash - total
        qty_delta = +quantity

    conn = get_connection()
    try:
        conn.execute("BEGIN")
        conn.execute(
            """INSERT INTO transactions
               (transaction_id, type, paper_type, quantity, unit_price, total, timestamp, order_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                transaction_id,
                tx_type,
                paper_type,
                quantity,
                _money(unit_price),
                _money(total),
                timestamp,
                order_id,
            ),
        )
        conn.execute(
            "UPDATE inventory SET quantity = quantity + ? WHERE paper_type = ?",
            (qty_delta, paper_type),
        )
        conn.execute(
            "INSERT INTO settings(key, value) VALUES('cash_balance', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (_money(new_cash),),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return transaction_id


def purchase_from_supplier(
    paper_type: str, quantity: int, needed_by: date
) -> Dict[str, Any]:
    """
    Restock from the supplier if delivery can arrive before `needed_by`
    and there is sufficient cash to cover the acquisition cost.

    Returns a dict: {success, reason, delivery_date, cost}.
    """
    inv = get_inventory(paper_type)
    if inv is None:
        return {
            "success": False,
            "reason": f"Unknown product '{paper_type}' cannot be restocked.",
            "delivery_date": None,
            "cost": Decimal("0.00"),
        }
    lead_days = inv["supplier_lead_time_days"]
    delivery_date = date.today() + timedelta(days=lead_days)
    cost = Decimal(quantity) * inv["unit_cost"]

    if delivery_date > needed_by:
        return {
            "success": False,
            "reason": (
                f"Supplier cannot deliver {quantity} {paper_type} by {needed_by}; "
                f"earliest delivery is {delivery_date}."
            ),
            "delivery_date": delivery_date,
            "cost": cost,
        }
    if get_cash_balance() < cost:
        return {
            "success": False,
            "reason": (
                f"Insufficient funds to restock {quantity} {paper_type}: "
                f"need {cost}, have {get_cash_balance()}."
            ),
            "delivery_date": delivery_date,
            "cost": cost,
        }

    record_transaction("restock", paper_type, quantity, inv["unit_cost"], cost)
    return {
        "success": True,
        "reason": f"Restocked {quantity} {paper_type}; delivery {delivery_date}.",
        "delivery_date": delivery_date,
        "cost": cost,
    }


def supplier_delivery_date(paper_type: str) -> Optional[date]:
    """Return the earliest date the supplier can deliver the paper type."""
    inv = get_inventory(paper_type)
    if inv is None:
        return None
    return date.today() + timedelta(days=inv["supplier_lead_time_days"])


def record_quote(
    paper_type: str,
    quantity: int,
    unit_price: Decimal,
    discount_rate: Decimal,
    total: Decimal,
) -> str:
    """Persist a generated quote to the quotes table. Returns quote_id."""
    quote_id = f"QT-{uuid.uuid4().hex[:10]}"
    timestamp = datetime.now().isoformat()
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO quotes
               (quote_id, paper_type, quantity, unit_price, discount_rate, total, timestamp, fulfilled)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                quote_id,
                paper_type,
                quantity,
                _money(unit_price),
                _money(discount_rate),
                _money(total),
                timestamp,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return quote_id


def generate_financial_report() -> Dict[str, Any]:
    """Produce a financial report using the starter helpers (read-only)."""
    cash = get_cash_balance()
    conn = get_connection()
    try:
        rows = conn.execute("SELECT type, total FROM transactions").fetchall()
        total_sales = sum(
            (Decimal(r["total"]) for r in rows if r["type"] == "sale"), Decimal("0")
        )
        total_restock = sum(
            (Decimal(r["total"]) for r in rows if r["type"] == "restock"),
            Decimal("0"),
        )
        sales_count = sum(1 for r in rows if r["type"] == "sale")
        restock_count = sum(1 for r in rows if r["type"] == "restock")
    finally:
        conn.close()
    return {
        "cash_balance": cash,
        "total_sales": total_sales,
        "total_restock_cost": total_restock,
        "net_cash_change": total_sales - total_restock,
        "sales_count": sales_count,
        "restock_count": restock_count,
        "timestamp": datetime.now().isoformat(),
    }


# ---------------------------------------------------------------------------
# Evaluation stub (integration point referenced by the plan)
# ---------------------------------------------------------------------------

def run_starter_evaluation(
    process_request,
    csv_path: str = "quote_requests_sample.csv",
    output_path: str = "test_results.csv",
) -> List[Dict[str, Any]]:
    """
    Run every request in csv_path through `process_request` and write the
    results to output_path (test_results.csv). This is the starter's
    evaluation infrastructure; the multi-agent system plugs into it via
    `process_request`.
    """
    results: List[Dict[str, Any]] = []
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            request = {
                "request_id": row["request_id"],
                "customer_name": row["customer_name"],
                "paper_type": row["paper_type"],
                "quantity": int(row["quantity"]),
                "requested_delivery_date": (
                    row["requested_delivery_date"] if row.get("requested_delivery_date") else None
                ),
                "budget": row["budget"] if row.get("budget") else None,
            }
            result = process_request(request)
            merged = dict(request)
            merged.update(result)
            results.append(merged)

    fieldnames = [
        "request_id",
        "customer_name",
        "paper_type",
        "quantity",
        "requested_delivery_date",
        "budget",
        "fulfilled",
        "reason",
        "transaction_id",
        "final_total",
        "delivery_date",
    ]
    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow({k: r.get(k) for k in fieldnames})
    return results


if __name__ == "__main__":
    # Local import to avoid a circular import at module load time.
    from beaver_multi_agent import process_request

    reset_database()
    run_starter_evaluation(process_request)
    print("Starter evaluation complete -> test_results.csv")
