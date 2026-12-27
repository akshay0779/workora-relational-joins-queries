# [Day 2] Relational Joins Queries — Workora Data Science (Task 2)

This repository completes **Day 2 · Task 2: Relational Joins Queries** for the Data Science track. It generates indexed **multi-million record** test tables (`customers` + `orders`, defaulting to 2,100,000 total rows in SQLite 3.55+), executes structured SQL `INNER JOIN`, `LEFT OUTER JOIN`, `RIGHT OUTER JOIN`, and `FULL OUTER JOIN` queries, and validates all inputs with clear user-facing error messages.

## Project Structure
- `sql/joins_queries.sql` — Structured SQL queries for `INNER`, `LEFT OUTER`, `RIGHT OUTER`, and `FULL OUTER` joins.
- `src/sql_joins.py` — Input validation (`InputValidationError`), fast CTE-based multi-million record table generator (`generate_test_tables`), and parameterized SQL join runners (`execute_joins_suite`).
- `scripts/run_joins.py` — CLI entry point reporting record counts, execution times, formatted result tables, and clear `[INPUT ERROR]` messages on bad arguments.
- `tests/test_sql_joins.py` — Unit tests verifying join semantics, reconciliation counts, input validation, and CLI behavior.
- `requirements.txt` & `environment.yml` — Optional environment specs (core pipeline uses Python's built-in `sqlite3`).

---

## How to Run It

### 1. Clone the Repository
```bash
git clone https://github.com/akshay0779/workora-relational-joins-queries.git
cd workora-relational-joins-queries
```

### 2. Run All Joins on 2.1 Million Test Records (100k Customers + 2M Orders)
```bash
python scripts/run_joins.py --rows 2000000 --customers 100000 --join-type all
```

### 3. Filter by Join Type, Region, or Minimum Amount
```bash
python scripts/run_joins.py --rows 2000000 --join-type inner --region North --min-amount 100
```

### 4. Example of Clear Input Validation Error Handling
```bash
python scripts/run_joins.py --join-type cross_magic
# [INPUT ERROR] Invalid join type 'cross_magic'. Choose one of: inner, left, right, full, all.

python scripts/run_joins.py --rows -500
# [INPUT ERROR] Invalid rows '-500'. Value must be between 1 and 20,000,000.
```

### 5. Run Unit Tests
```bash
python -m unittest discover -s tests -v
```
