# MIDAS Ledger

**A Fault-Tolerant, Concurrency-Safe Financial Ledger System**

## Overview

MIDAS Ledger is a backend-only financial ledger system designed to guarantee correctness under high concurrency.
It implements **double-entry accounting**, **idempotent operations**, and **strict transactional invariants**, with correctness proven through repeatable concurrency stress tests.

This project intentionally omits a UI. The focus is on system guarantees, not presentation.

---

## Core Guarantees

MIDAS Ledger is built around the following non-negotiable guarantees:

### 1. Double-Entry Accounting
Every transfer produces exactly:
- **One DEBIT entry**
- **One CREDIT entry**

Ledger entries are immutable.

### 2. Atomic Transfers
Transfers succeed or fail as a single atomic operation.
- Partial writes are impossible.

### 3. Idempotency
Replaying the same request with the same idempotency key:
- Never duplicates ledger entries.
- Never changes balances twice.

### 4. Concurrency Safety
- High parallel load does not corrupt balances.
- Failed requests do not alter state.

### 5. Explicit Failure Over Silent Corruption
Under extreme load, the system returns `503 System Busy`.
- **No hidden partial failures.**
- **No balance drift.**

---

## Architecture Summary

- **API Layer**: FastAPI
- **Database**: PostgreSQL
- **ORM**: SQLAlchemy (Async)
- **Transactions**: Database-level transactions with row-level locking
- **Concurrency Control**: `SELECT ... FOR UPDATE` with deterministic lock ordering
- **Audit Trail**: Immutable ledger entries, queryable per transaction

### Data Model (Simplified)
- `Tenant`
- `Account`
- `Transfer`
- `LedgerEntry`
- `Refund` (implemented as reverse-double-entry)

Every balance is derived from ledger entries, never stored as a mutable source of truth.


---

## Project Structure

```bash
├── alembic/
│   ├── versions/         # Migration versions
│   ├── env.py            # Migration environment context
│   └── script.py.mako    # Migration template
├── app/
│   ├── api/v1/           # API Endpoints (Transfers, Accounts)
│   ├── core/
│   │   ├── config.py     # App Configuration (Vars)
│   │   ├── logging.py    # Structlog Setup
│   │   └── security.py   # API Key/Result Auth
│   ├── db/
│   │   ├── base.py       # SQLAlchemy Base
│   │   └── session.py    # AsyncEngine Setup
│   ├── models/
│   │   ├── account.py    # Account Model
│   │   ├── ledger.py     # LedgerEntry, Event, Outbox Models
│   │   └── tenant.py     # Tenant Model
│   ├── schemas/
│   │   ├── account.py    # Account Pydantic Schemas
│   │   ├── audit.py      # Audit Log Schemas
│   │   ├── refund.py     # Refund Request/Response
│   │   └── transfer.py   # Transfer Request/Response
│   ├── services/
│   │   └── ledger.py     # Core Ledger Logic (Double-Entry, Locks)
│   ├── workers/
│   │   └── outbox_publisher.py # Background Event Publisher
│   └── main.py           # Application Entrypoint
├── tests/
│   └── test_concurrency_proof.py # The Concurrency Verification Suite
├── alembic.ini           # Alembic Config
├── docker-compose.yaml   # DB & Service Orchestration
└── requirements.txt      # Dependencies
```

---

## Concurrency Proof Methodology

### Test Strategy
A dedicated test suite (`tests/test_concurrency_proof.py`) performs:
1.  Creation of isolated tenants.
2.  Direct DB initialization of balances.
3.  **50 concurrent transfer requests** from the same source account.
4.  Verification of all invariants after execution.

Each test run is fully isolated and repeatable.

### Proven Invariants
After **every** concurrency test run, the following invariants are verified:

#### 1. Balance Conservation
```
Initial Alice Balance = 1000
Transfers Attempted   = 50
Transfer Amount       = 1

Expected Alice Balance = 1000 - successful_transfers
Expected Bob Balance   = successful_transfers
```
**Observed Result**: ✔️ Always matches expected values.

#### 2. Ledger Entry Count
`Expected Ledger Entries = successful_transfers × 2`
Each transfer produces 1 DEBIT + 1 CREDIT.
**Observed Result**: ✔️ Ledger entry count always exact.

#### 3. Idempotency Proof (Replay Attack)
A previously successful transfer is replayed using the same idempotency key.
**Expected behavior**: HTTP `200 OK`, No new ledger entries, No balance changes.
**Observed Result**: ✔️ Idempotent replay always safe.

#### 4. Failure Safety
Under extreme concurrency, some requests may return `503 System Busy`. This is intentional behavior.
**Critical Property**:
- ✔️ Failed requests do not mutate state.
- ✔️ No partial ledger entries.
- ✔️ No balance corruption.

---

## Parallel Test Execution Proof

Multiple concurrency tests were executed simultaneously to stress the system:

```bash
tests/test_concurrency_proof.py &
tests/test_concurrency_proof.py &
tests/test_concurrency_proof.py
```

**Observed Behavior**:
- Tenant creation retries under load (expected).
- Transfers remain correct.
- **All invariants hold across all processes.**

---

## Refund Safety Proof

Refunds are implemented as reverse double-entry transactions. For a refunded transfer:
- Original **DEBIT** becomes **CREDIT**
- Original **CREDIT** becomes **DEBIT**

**Refund Invariants**:
- Refund does not modify original ledger entries.
- Refund creates a new immutable transaction.
- Balances return to pre-transfer state.

✔️ Verified through audit queries and balance checks.

---

## Setup & Installation

### Prerequisites
- Python 3.9+
- Docker & Docker Compose

### 1. Environment Setup
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Start Infrastructure
```bash
docker-compose up -d
```
(Starts PostgreSQL on port 5433)

### 3. Run Migrations
```bash
alembic upgrade head
```

## Running the System

**Terminal 1: Web Server (API)**
```bash
/tmp/midas_venv/bin/uvicorn app.main:app --reload --workers 4
```
*Server running at: `http://localhost:8000`*

**Terminal 2: Outbox Worker**
```bash
/tmp/midas_venv/bin/python3 -m app.workers.outbox_publisher
```

---

## What This Project Intentionally Does NOT Do

- **No UI** (by design).
- **No distributed consensus** (single-node correctness focus).
- **No eventual consistency shortcuts**.
- **No silent retries** that risk duplication.

This system prioritizes **correctness over convenience**.

## Why This Project Matters

Most systems fail not because of missing features, but because of:
- Race conditions
- Silent partial writes
- Duplicated transactions
- Inconsistent retries

MIDAS Ledger demonstrates:
- How to **prevent** those failures.
- How to **prove** correctness.
- How to **fail safely**.

---

## Status

**Stable – Proven Correct Under High Concurrency**

This project has passed:
- Repeated stress tests
- Parallel execution tests
- Idempotency replay tests
- Refund reversal tests

Further feature additions would be additive, not corrective.

## Author

**Abishek Kumar Giri**
*Backend / Systems Engineering Focus*
