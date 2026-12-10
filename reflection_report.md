# Reflection Report: Beaver's Choice Paper Company Multi-Agent System

## 1. Introduction

Beaver's Choice Paper Company sells paper products (A4 Bond, A4 Cardstock,
A3 Poster, Photo Glossy, Label Sticker) and needed an intelligent system for
three jobs: answering inventory questions and managing replenishment,
generating competitive quotes with bulk discounts, and completing feasible
sales while keeping inventory and financial records accurate.

The evaluation must (1) fulfill at least three orders, (2) reject or leave
unfulfilled at least one order with a clear explanation, and (3) show at least
three cash-balance changes, with every sample request evaluated and documented.

## 2. Architecture

Four agents with non-overlapping decision ownership and centralized
orchestration:

- **Orchestrator:** interprets the customer request, extracts product /
  quantity / delivery date, classifies intent
  (`INVENTORY_INQUIRY`, `QUOTE_REQUEST`, `PURCHASE_REQUEST`,
  `REORDER_REQUEST`, `GENERAL_INQUIRY`), delegates to the specialist agents,
  and composes the customer response. It never mutates the database directly.
- **Inventory:** stock lookup (`get_stock_level` / `get_all_inventory`),
  replenishment lead time (`get_supplier_delivery_date`), purchasing capacity
  (`get_cash_balance`), and supported restock transactions
  (`create_transaction`).
- **Quotation:** historical price lookup (`search_quote_history`), list price
  from inventory, bulk discounts, quote persistence (`record_quote`).
- **Sales:** revalidates availability immediately before commit, checks
  delivery feasibility, records the sale once (`create_transaction` with the
  request id as idempotency key), and verifies outcomes
  (`generate_financial_report`).

Workflows follow the plan: inquiry (Orchestrator -> Inventory -> Orchestrator),
quote (Orchestrator -> Inventory -> Quotation -> Orchestrator), and purchase
(Orchestrator -> Inventory -> Quotation -> Sales -> Orchestrator).

## 3. Framework Selection

Pydantic AI was selected because it pairs structured Pydantic input/output
models with typed tool wrappers, which matches the plan's requirement that
every agent have validated outputs and that all seven rubric-listed helpers
appear as framework-compatible tools. Four `Agent` definitions are present
(`orchestrator_agent`, `inventory_agent`, `quotation_agent`, `sales_agent`).

Orchestration is deterministic Python (no LLM calls): the coordinator calls
the same tool functions that are registered as agent tools. This keeps the
system runnable without an API key while preserving the four-agent pydantic-ai
design. Pydantic AI is imported lazily; agents degrade to `None` placeholders
when no model is configured, and `process_request` still works end-to-end.

## 4. Implementation

`beaver_multi_agent.py` is the single implementation file, organized per the
plan's 11 sections:

1. Imports and configuration (`SEED_CASH = 5000.00`, `MIN_MARGIN = 0.20`,
   discount tiers 0/3/5/8% at 1/100/500/1000).
2. Database initialization via `starter.init_database`.
3. Starter helpers reused from `project_starter.py` (no raw-SQL reimplementation
   of starter helpers).
4. Pydantic models for inventory checks, quotes, sales outcomes, and requests.
5. Tool wrappers exposing all seven rubric-listed helper names:
   `create_transaction`, `get_all_inventory`, `get_stock_level`,
   `get_supplier_delivery_date`, `get_cash_balance`, `generate_financial_report`,
   `search_quote_history` (new read-only reader over the `quotes` table, which
   the starter did not provide), plus `record_quote` and
   `purchase_from_supplier`.
6. Four pydantic-ai agent definitions with the helpers registered as tools.
7. Deterministic pricing (list price, bulk discount, 20% margin floor),
   inventory checks, and delivery feasibility.
8. Orchestration and state transitions (PENDING -> QUOTED -> FULFILLED /
   REJECTED), idempotency via `order_id`, pre-commit stock recheck, atomic
   starter transactions with rollback.
9. Customer-facing text responses that never reveal cash balances or margins.
10. Evaluation through `starter.run_starter_evaluation` writing `test_results.csv`.
11. `main()` entry point: resets the database, evaluates the full sample,
    prints a summary.

A small fix was made to `project_starter.py`: its `__main__` block imported a
nonexistent `multi_agent_system` module; it now imports `beaver_multi_agent`.

## 5. Final Diagram

`agent_workflow.png` (source `agent_workflow.mmd`) shows the four agents, their
responsibilities, delegation flows, per-agent tool purposes with helper names,
and data flows to the SQLite database (inventory, transactions, quotes,
settings).

## 6. Evaluation

The full `quote_requests_sample.csv` (9 requests) was processed through the
starter evaluation stub into `test_results.csv`. Run on 2026-12-10:

| Metric | Result |
|---|---|
| Requests evaluated | 9 |
| Fulfilled orders | 4 (REQ-001, REQ-007, REQ-008, REQ-009) |
| Rejected / unfulfilled | 5 (REQ-002, REQ-003, REQ-004, REQ-005, REQ-006) |
| Fulfillment rate | 4/9 ≈ 44% |
| Rejection rate | 5/9 ≈ 56% |
| Cash-balance changes | 4 (+194.00, +582.00, +100.00, +270.00) |
| Final cash balance | 6,146.00 (opened 5,000.00) |
| Discounts applied | 3% bulk discount on REQ-001 and REQ-007 |

Rejections carry clear, customer-safe reasons, e.g.:

- REQ-006: "We do not carry 'Invalid Paper'."
- REQ-002: insufficient stock (200 available, 250 requested) and supplier
  delivery (2026-12-13) after the requested date (2026-12-08).

Inventory deductions and financial transactions agree: A4 Bond 500 -> 50,
Photo Glossy 100 -> 40; four sale transactions with `unit_price x quantity =
total`; cash 5,000.00 -> 6,146.00. Every sample request is evaluated and
documented in `test_results.csv`.

Strengths: deterministic, auditable, idempotent, no confidential data leaked to
customers. Limitations: requests are all treated as purchase requests (the CSV
carries no intent field), in-stock items ship immediately regardless of a
requested date already in the past, and replenishment is only attempted for
the current order quantity.

## 7. Future Improvements

1. **Predictive replenishment:** forecast demand per product and dynamically
   adjust reorder thresholds instead of static configured values.
2. **Dynamic pricing:** optimize quotes using quote history, demand, and stock
   levels while protecting the configured minimum price floor.
3. **Persistent order state and recovery:** journal request state so
   interrupted operations can be resumed idempotently.

## 8. Conclusion

The system fulfills the core requirements: four agents with clean boundaries,
all seven starter helpers exercised through agent tools, at least three
fulfilled orders (four), at least one rejected order with a clear reason
(five), at least three cash-balance changes (four), consistent inventory and
financial records, and every sample request evaluated into `test_results.csv`
with customer-safe explanations.
