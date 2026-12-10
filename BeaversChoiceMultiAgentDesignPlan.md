# Beaver's Choice Paper Company: Multi-Agent System Design Plan

## 1. Project Overview

- **Project:** Intelligent Inventory, Quotation, and Sales Management System
- **Duration:** 6 hours
- **Language:** Python
- **Database:** SQLite (`sqlite3`)
- **Recommended framework:** `pydantic-ai`
- **Architecture:** Four agents with centralized orchestration
- **Interface:** Text-only inputs and outputs

### Objective

Build a multi-agent system that (1) answers inventory questions and manages replenishment decisions, (2) generates competitive quotes using historical pricing and bulk discounts, and (3) completes feasible sales while maintaining accurate inventory and financial records. The evaluation must fulfill at least three orders, reject or leave unfulfilled at least one with a clear explanation, and show at least three cash-balance changes.

## 2. Proposed Architecture

| Agent | Primary responsibility | Scope |
|---|---|---|
| Orchestrator | Classify and coordinate requests | Route tasks, maintain request state, compose response |
| Inventory | Stock availability and replenishment | Inventory lookup, supplier timing, purchasing feasibility |
| Quotation | Pricing and discounts | Historical quotes, pricing rules, quote explanation |
| Sales | Order fulfillment | Revalidate availability, commit transactions, report outcome |

The four agents have non-overlapping decision ownership. The Orchestrator delegates but does not execute SQL or calculate prices. Business-critical calculations and database mutations use deterministic Python functions and validated inputs.

### Proposed workflow diagram (Mermaid draft)

> The final submission must include an exported PNG image. Update the diagram after inspecting the starter code and confirming helper signatures.

```mermaid
flowchart TD
    C[Customer text request] --> O[Orchestrator Agent: classify, route, respond]
    O -->|Inventory inquiry or stock check| I[Inventory Agent]
    O -->|Quote request| Q[Quotation Agent]
    O -->|Authorized purchase| S[Sales Agent]
    I -->|Availability and ETA| O
    I -->|Stock and lead time| Q
    Q -->|Price and discount| O
    Q -->|Validated quote| S
    S -->|Success or rejection reason| O
    O --> R[Customer text response]
    I --> IT[Inventory tools: get_all_inventory; get_stock_level; get_supplier_delivery_date; get_cash_balance; create_transaction for supported purchases]
    Q --> QT[Quote tool: search_quote_history]
    S --> ST[Sales tools: get_stock_level; get_supplier_delivery_date; create_transaction; get_cash_balance; generate_financial_report]
    IT --> DB[(SQLite database)]
    QT --> DB
    ST --> DB
```

### Routing

- **Inventory inquiry:** Orchestrator -> Inventory -> Orchestrator.
- **Quote request:** Orchestrator -> Inventory -> Quotation -> Orchestrator.
- **Purchase request:** Orchestrator -> Inventory -> Quotation -> Sales -> Orchestrator.
- **Replenishment request:** Orchestrator -> Inventory -> Orchestrator.

## 3. Agent Specifications

### 3.1 Orchestrator Agent

**Purpose:** Interpret customer text, extract product/quantity/deadline, classify intent, delegate tasks, and assemble the customer response.

**Intents:** `INVENTORY_INQUIRY`, `QUOTE_REQUEST`, `PURCHASE_REQUEST`, `REORDER_REQUEST`, `GENERAL_INQUIRY`.

**Rules:** Ask for missing material details; do not treat a request for a quote as authorization to purchase; never mutate the database directly; return actionable reasons for rejection.

### 3.2 Inventory Agent

**Purpose:** Report stock, detect shortages, estimate replenishment lead times, and assess whether reordering is feasible.

**Tools:** `get_all_inventory`, `get_stock_level`, `get_supplier_delivery_date`, `get_cash_balance`, and `create_transaction` only if the starter function supports supplier purchase transactions.

**Proposed replenishment policy:**

```python
if current_stock < reorder_point:
    reorder_quantity = max(0, target_stock - current_stock)
    if available_cash >= estimated_purchase_cost:
        initiate_reorder_if_supported()
    else:
        flag_insufficient_funds()
```

Thresholds, costs, and supplier lead times must come from real starter data or explicit configuration. Prevent duplicate purchase transactions.

### 3.3 Quotation Agent

**Purpose:** Use quote history and validated pricing rules to calculate clear, competitive prices.

**Tool:** `search_quote_history`.

**Illustrative discount policy (not established company policy):**

| Quantity | Discount |
|---|---:|
| 1-99 | 0% |
| 100-499 | 3% |
| 500-999 | 5% |
| 1,000+ | 8% |

`subtotal = quantity * unit_price`; `discount_amount = subtotal * discount_rate`; `final_price = subtotal - discount_amount`.

Historical prices and available cost constraints should inform unit pricing. Never invent a price when required data is missing; respect configured minimum prices. Example only: 500 sheets at $0.10 each with 5% discount totals $47.50.

### 3.4 Sales Agent

**Purpose:** Complete authorized orders that can be fulfilled, commit transactions safely, and explain failures.

**Tools:** `get_stock_level`, `get_supplier_delivery_date`, `create_transaction`, `get_cash_balance`, `generate_financial_report`.

**Validation:** Product exists; quantity is positive; quote is valid; inventory is sufficient; delivery date is feasible; transaction is recorded once; inventory and cash changes are consistent. Recheck stock immediately before committing a sale. For the six-hour scope, reject unavailable-stock orders unless the starter code explicitly supports backorders.

**Example rejection:** "We cannot fulfill 2,000 sheets within two days because stock is insufficient and replenishment would arrive after your requested date." No sale transaction should be created for a rejected order.

## 4. Required Helper Function Mapping

All seven rubric-listed helper functions must be used in at least one framework-compatible tool definition.

| Helper | Owner(s) | Purpose |
|---|---|---|
| `create_transaction` | Sales; Inventory if supported | Record sales and supported replenishment purchases |
| `get_all_inventory` | Inventory | Retrieve full stock overview |
| `get_stock_level` | Inventory, Sales | Check available quantity; revalidate before sale |
| `get_supplier_delivery_date` | Inventory, Sales | Determine supplier arrival feasibility |
| `get_cash_balance` | Inventory, Sales | Check purchasing capacity and financial state |
| `generate_financial_report` | Sales | Verify/report financial outcomes |
| `search_quote_history` | Quotation | Find comparable historical prices |

**Starter-code review requirement:** Spend at least 30 minutes reviewing `project_starter.py`. Document every provided function, its signature, side effects, return format, and error cases. Preserve existing helpers unless modification is necessary. Update the diagram and tools after review. The actual file has not been supplied, so these mappings are provisional.

## 5. Framework and State Design

**Recommendation:** Pydantic AI. Use four distinct agent definitions, validated Pydantic input/output models, and deterministic Python coordination for database writes. See [Pydantic AI documentation](https://ai.pydantic.dev/).

### Example request state

```python
request_state = {
    "request_id": "REQ-001",
    "customer_id": "CUSTOMER-001",
    "intent": "PURCHASE_REQUEST",
    "product": "A4 Premium Paper",
    "quantity": 500,
    "delivery_days": 5,
    "inventory_available": None,
    "unit_price": None,
    "discount": None,
    "total_price": None,
    "order_status": "PENDING",
    "rejection_reason": None,
}
```

Statuses: `PENDING`, `QUOTED`, `FULFILLED`, `REJECTED`, `ERROR`. `QUOTED` is not a completed sale.

### Reliability and security

- Validate quantities, prices, dates, and agent outputs.
- Use parameterized SQL and SQLite transactions.
- Prevent duplicate transactions using unique request IDs/idempotency checks.
- Recheck stock before order commit; roll back failed writes.
- Log internal errors without exposing sensitive details to customers.
- Explain quotes, discounts, and rejection reasons without revealing internal margins, confidential cash balances, or unnecessary personal data.

## 6. Single-File Source Code Layout

Final source file: `beaver_multi_agent.py`.

1. Imports and configuration
2. Database initialization
3. Starter helper functions
4. Pydantic data models
5. Framework-compatible tool wrappers
6. Four agent definitions
7. Deterministic pricing, inventory, and delivery rules
8. Orchestration and state transitions
9. Customer response formatting
10. Evaluation functions and CSV output
11. Main entry point

Use descriptive `snake_case` functions/variables, `PascalCase` classes, docstrings, and targeted comments.

## 7. Testing and Evaluation

Run the **full** `quote_requests_sample.csv` dataset through the starter evaluation stub and save actual results to `test_results.csv`. Do not fabricate outcomes or adjust data to force rubric compliance.

| Test | Scenario | Expected behavior |
|---|---|---|
| T01 | Available-stock inquiry | Correct quantity |
| T02 | Small quote | Valid base price |
| T03 | Bulk quote | Consistent discount |
| T04 | Available-stock purchase | Fulfilled; records updated |
| T05 | Another available-stock purchase | Fulfilled; records updated |
| T06 | Bulk purchase | Fulfilled; records updated |
| T07 | Insufficient stock | Rejected or supported replenishment path |
| T08 | Impossible delivery date | Rejected with explanation |
| T09 | Reorder with insufficient cash | Rejected/deferred safely |
| T10 | Financial report | Consistent report |

### Rubric acceptance checks

- At least **three fulfilled** quote requests.
- At least **one rejected/unfulfilled** request with a reason.
- At least **three requests causing cash-balance changes**.
- Inventory deductions and financial transactions agree with recorded orders.
- Every sample request is evaluated and documented.
- Customer outputs are relevant, explainable, and free of confidential internal details.

Suggested result fields, subject to the starter stub: `request_id`, `customer_request`, `request_type`, `product`, `quantity`, `quoted_price`, `order_status`, `rejection_reason`, `cash_before`, `cash_after`, `inventory_before`, `inventory_after`.

**Metrics:** fulfillment rate = fulfilled / purchase requests; rejection rate = rejected / purchase requests; also assess pricing consistency, stock accuracy, financial correctness, delivery feasibility, and response quality.

## 8. Six-Hour Execution Schedule

| Phase | Time | Output |
|---|---:|---|
| Architecture and initial diagram | 30 min | Workflow draft |
| Starter code and helper review | 40 min | Function inventory; revised diagram |
| Framework setup | 30 min | Configured agents/models |
| Implementation | 140 min | Single Python script |
| Full-dataset testing/debugging | 75 min | `test_results.csv` |
| Documentation and final checks | 45 min | Final diagram and report |
| **Total** | **360 min** | **6 hours** |

## 9. Reflection Report Outline

1. **Introduction:** Business challenges and goals.
2. **Architecture:** Why four agents; delegation, boundaries, and workflow.
3. **Framework selection:** Why Pydantic AI fits structured tools and outputs.
4. **Implementation:** Database schema, helper function usage, pricing, inventory, transactions, and failure handling.
5. **Final diagram:** Explain every agent, tool, and data flow.
6. **Evaluation:** Actual `test_results.csv` metrics, fulfilled/rejected cases, cash changes, strengths, and limitations.
7. **Future improvements:** At least two distinct recommendations.
8. **Conclusion:** Verified outcomes against requirements.

### Future improvements

- **Predictive replenishment:** Forecast demand and dynamically adjust reorder thresholds.
- **Dynamic pricing:** Optimize quotes using history, demand, and stock while protecting pricing floors.
- **Persistent order state:** Add recovery and idempotency for interrupted operations.

## 10. Submission Checklist

- [ ] Final workflow diagram exported as `agent_workflow.png`.
- [ ] Diagram includes four agents, responsibilities, delegation, tool purposes, helper names, and data flows.
- [ ] Single implementation file `beaver_multi_agent.py` uses Pydantic AI and SQLite.
- [ ] All seven required starter helpers appear in agent tools and are exercised appropriately.
- [ ] All sample requests evaluated into `test_results.csv`.
- [ ] At least three fulfilled orders and three cash-balance changes verified.
- [ ] At least one request rejected/unfulfilled with clear reason.
- [ ] Customer outputs explain decisions without revealing sensitive information.
- [ ] Reflection report documents actual results and at least two improvements.
- [ ] Rubric cross-check completed before submission.

## 11. Deliverables

1. `agent_workflow.png` - final diagram image.
2. `beaver_multi_agent.py` - one Python implementation file.
3. `test_results.csv` - actual evaluation results.
4. `reflection_report.md` - architecture, evaluation, and improvements.

**Next step:** Review the actual `project_starter.py` and `quote_requests_sample.csv` before coding. Function signatures, data schema, transaction semantics, and actual evaluation outcomes are not yet verified.
