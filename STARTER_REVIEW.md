# Starter Code Review: project_starter.py

Reviewed per design plan section 4. Every helper signature, side effect, return
format, and error case is documented below. `beaver_multi_agent.py` imports and
reuses these helpers; it does not reimplement them with raw SQL (except the new
read-only `search_quote_history`, which the starter does not provide).

## Configuration constants

| Name | Value | Purpose |
|---|---|---|
| `DB_PATH` | `"beavers_choice.db"` | SQLite database file |
| `SEED_CASH` | `Decimal("5000.00")` | Opening cash balance |
| `MIN_MARGIN` | `Decimal("0.20")` | 20% minimum margin over acquisition cost |
| `SEED_INVENTORY` | 5 rows | A4 Bond, A4 Cardstock, A3 Poster, Photo Glossy, Label Sticker with quantity, unit_cost, unit_price, reorder_threshold, supplier_lead_time_days |

## Database schema

- `inventory(paper_type PK, quantity, unit_cost TEXT, unit_price TEXT, reorder_threshold, supplier_lead_time_days)`
- `transactions(transaction_id PK, type, paper_type, quantity, unit_price TEXT, total TEXT, timestamp, order_id)`
- `quotes(quote_id PK, paper_type, quantity, unit_price TEXT, discount_rate TEXT, total TEXT, timestamp, fulfilled DEFAULT 0)`
- `settings(key PK, value TEXT)` — holds `cash_balance`

## Helper functions

### `get_connection() -> sqlite3.Connection`
- Side effects: opens a new SQLite connection with `row_factory = sqlite3.Row`.
- Returns: connection object. Caller must close it.

### `init_database(reset: bool = False) -> None`
- Side effects: creates tables if missing; drops and recreates tables when `reset=True`; seeds inventory and `cash_balance = 5000.00` when `reset=True` or tables are empty.
- Returns: None.
- Errors: SQLite errors propagate.

### `reset_database() -> None`
- Side effects: full reseed to initial state via `init_database(reset=True)`.
- Returns: None.

### `get_all_inventory() -> List[Dict[str, Any]]`
- Side effects: read-only; opens/closes its own connection.
- Returns: list of dicts ordered by paper_type: `paper_type, quantity (int), unit_cost (Decimal), unit_price (Decimal), reorder_threshold (int), supplier_lead_time_days (int)`.
- Errors: none expected beyond SQLite errors.

### `get_inventory(paper_type: str) -> Optional[Dict[str, Any]]`
- Side effects: read-only.
- Returns: single inventory dict as above, or `None` if unknown product.
- Errors: none expected.

### `get_cash_balance() -> Decimal`
- Side effects: read-only.
- Returns: current cash balance from settings; `Decimal("0.00")` if unset.

### `record_transaction(tx_type, paper_type, quantity, unit_price, total, order_id=None) -> str`
- `tx_type` must be `"sale"` (deducts inventory, adds cash) or `"restock"` (adds inventory, deducts cash); asserted otherwise.
- Side effects: atomic `BEGIN/COMMIT` (ROLLBACK on error); inserts transaction row, updates inventory quantity, updates `cash_balance` setting.
- Returns: new `transaction_id` (`TX-<10 hex chars>`).
- Errors: assertion error on bad type; SQLite errors roll back.

### `purchase_from_supplier(paper_type: str, quantity: int, needed_by: date) -> Dict[str, Any]`
- Side effects: on success calls `record_transaction("restock", ...)` (mutates inventory + cash).
- Returns: `{"success": bool, "reason": str, "delivery_date": date|None, "cost": Decimal}`.
- Error cases returned (not raised): unknown product, supplier cannot deliver by `needed_by`, insufficient cash.

### `supplier_delivery_date(paper_type: str) -> Optional[date]`
- Side effects: read-only.
- Returns: `date.today() + lead_time_days`, or `None` for unknown product.

### `record_quote(paper_type, quantity, unit_price, discount_rate, total) -> str`
- Side effects: inserts a row into `quotes` with `fulfilled = 0`.
- Returns: new `quote_id` (`QT-<10 hex chars>`).

### `generate_financial_report() -> Dict[str, Any]`
- Side effects: read-only.
- Returns: `cash_balance, total_sales, total_restock_cost, net_cash_change, sales_count, restock_count, timestamp`.

### `run_starter_evaluation(process_request, csv_path="quote_requests_sample.csv", output_path="test_results.csv") -> List[Dict]`
- Side effects: reads CSV, calls `process_request(request)` per row, writes `test_results.csv`.
- Returns: merged result list.
- Expected result keys: `fulfilled, reason, transaction_id, final_total, delivery_date`.

## Provisional rubric-name mapping

| Rubric name | Starter implementation | Notes |
|---|---|---|
| `create_transaction` | `record_transaction` | wrapper in beaver_multi_agent.py |
| `get_all_inventory` | `get_all_inventory` | used as-is |
| `get_stock_level` | `get_inventory` | wrapper returns quantity-focused view |
| `get_supplier_delivery_date` | `supplier_delivery_date` | used as-is |
| `get_cash_balance` | `get_cash_balance` | used as-is |
| `generate_financial_report` | `generate_financial_report` | used as-is |
| `search_quote_history` | (not provided) | new read-only wrapper over the `quotes` table |
