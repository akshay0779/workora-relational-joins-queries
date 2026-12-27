"""Generate multi-million record test tables and run structured SQL inner/outer joins."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import sqlite3
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple


VALID_JOIN_TYPES: Tuple[str, ...] = ("inner", "left", "right", "full", "all")
VALID_REGIONS: Tuple[str, ...] = ("North", "South", "East", "West")


class InputValidationError(ValueError):
    """Raised when CLI or API query parameters are invalid."""


@dataclass
class JoinQueryResult:
    """Result container for a structured SQL join query."""

    join_type: str
    description: str
    elapsed_ms: float
    columns: List[str]
    rows: List[Tuple[Any, ...]]


def validate_positive_int(value: int, name: str, minimum: int = 1, maximum: int = 20_000_000) -> int:
    """Validate an integer parameter within [minimum, maximum]."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise InputValidationError(f"Invalid {name} '{value}'. Expected an integer.")
    if value < minimum or value > maximum:
        raise InputValidationError(
            f"Invalid {name} '{value}'. Value must be between {minimum:,} and {maximum:,}."
        )
    return value


def validate_join_type(join_type: str) -> str:
    """Validate the requested SQL join mode."""
    if not isinstance(join_type, str) or join_type.lower() not in VALID_JOIN_TYPES:
        allowed = ", ".join(VALID_JOIN_TYPES)
        raise InputValidationError(
            f"Invalid join type '{join_type}'. Choose one of: {allowed}."
        )
    return join_type.lower()


def validate_region(region: Optional[str]) -> Optional[str]:
    """Validate optional region filter."""
    if region is None or region.upper() == "ALL":
        return None
    normalized = region.strip().title()
    if normalized not in VALID_REGIONS:
        allowed = ", ".join(VALID_REGIONS)
        raise InputValidationError(
            f"Invalid region '{region}'. Valid regions are: {allowed} (or 'ALL')."
        )
    return normalized


def validate_min_amount(min_amount: float) -> float:
    """Validate minimum order amount filter."""
    if isinstance(min_amount, bool) or not isinstance(min_amount, (int, float)):
        raise InputValidationError(
            f"Invalid min_amount '{min_amount}'. Expected a non-negative number."
        )
    if math.isnan(min_amount) or math.isinf(min_amount) or min_amount < 0:
        raise InputValidationError(
            f"Invalid min_amount '{min_amount}'. '--min-amount' must be finite and >= 0."
        )
    return float(min_amount)


def validate_existing_database(db_path: str | Path) -> Path:
    """Verify an existing SQLite database file exists and contains required tables."""
    path = Path(db_path)
    if not path.exists():
        raise InputValidationError(
            f"Database file not found: '{path}'. Omit '--no-generate' to build test tables first."
        )
    if not path.is_file():
        raise InputValidationError(
            f"Database path is not a file: '{path}'."
        )

    try:
        conn = sqlite3.connect(str(path))
    except sqlite3.DatabaseError as exc:
        raise InputValidationError(f"Unable to open SQLite database '{path}': {exc}") from exc

    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('customers', 'orders');"
        )
        found = {row[0] for row in cursor.fetchall()}
    except sqlite3.DatabaseError as exc:
        raise InputValidationError(
            f"File '{path}' is not a valid SQLite database: {exc}"
        ) from exc
    finally:
        conn.close()

    missing = {"customers", "orders"} - found
    if missing:
        raise InputValidationError(
            f"Database '{path}' is missing required table(s): {sorted(missing)}."
        )
    return path


def create_connection(db_path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open a SQLite connection tuned for large read/write analytical queries."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode = MEMORY;")
    conn.execute("PRAGMA synchronous = OFF;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -64000;")
    return conn


def generate_test_tables(
    conn: sqlite3.Connection,
    num_orders: int = 2_000_000,
    num_customers: int = 100_000,
) -> Dict[str, Any]:
    """Create and populate multi-million row customers and orders tables in SQLite."""
    validate_positive_int(num_orders, "rows", minimum=1, maximum=20_000_000)
    validate_positive_int(num_customers, "customers", minimum=20, maximum=5_000_000)

    t0 = time.perf_counter()
    conn.executescript(
        """
        DROP TABLE IF EXISTS orders;
        DROP TABLE IF EXISTS customers;

        CREATE TABLE customers (
            customer_id   INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            region        TEXT NOT NULL,
            tier          TEXT NOT NULL
        );

        CREATE TABLE orders (
            order_id    INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            category    TEXT NOT NULL,
            amount      REAL NOT NULL,
            order_date  TEXT NOT NULL
        );
        """
    )

    matched_customer_cap = max(1, int(num_customers * 0.95))
    cust_batches = math.ceil(num_customers / 1000)
    ord_batches = math.ceil(num_orders / 1000)

    # Pure SQL set generation via 1000-row CTE cross join populates millions of rows in seconds.
    conn.execute(
        """
        WITH RECURSIVE
            seq_a(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM seq_a WHERE x < 1000),
            seq_b(y) AS (SELECT 1 UNION ALL SELECT y + 1 FROM seq_b WHERE y < ?)
        INSERT INTO customers (customer_id, customer_name, region, tier)
        SELECT
            id,
            'Customer_' || id,
            CASE id % 4
                WHEN 0 THEN 'North'
                WHEN 1 THEN 'South'
                WHEN 2 THEN 'East'
                ELSE 'West'
            END,
            CASE id % 3
                WHEN 0 THEN 'Enterprise'
                WHEN 1 THEN 'Growth'
                ELSE 'Starter'
            END
        FROM (
            SELECT (seq_b.y - 1) * 1000 + seq_a.x AS id
            FROM seq_a CROSS JOIN seq_b
        )
        WHERE id <= ?;
        """,
        (cust_batches, num_customers),
    )

    # Every 100th order uses a non-existent customer_id to exercise RIGHT and FULL OUTER joins;
    # the top 5% of customers receive zero orders to exercise LEFT and FULL OUTER joins.
    conn.execute(
        """
        WITH RECURSIVE
            seq_a(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM seq_a WHERE x < 1000),
            seq_b(y) AS (SELECT 1 UNION ALL SELECT y + 1 FROM seq_b WHERE y < ?)
        INSERT INTO orders (order_id, customer_id, category, amount, order_date)
        SELECT
            id,
            CASE
                WHEN id % 100 = 0 THEN ? + ((id / 100) % 500) + 1
                ELSE ((id - 1) % ?) + 1
            END,
            CASE id % 4
                WHEN 0 THEN 'Cloud'
                WHEN 1 THEN 'Analytics'
                WHEN 2 THEN 'Storage'
                ELSE 'Security'
            END,
            ROUND(15.0 + (id % 485) + ((id % 17) * 0.25), 2),
            date('2026-01-01', '+' || (id % 360) || ' days')
        FROM (
            SELECT (seq_b.y - 1) * 1000 + seq_a.x AS id
            FROM seq_a CROSS JOIN seq_b
        )
        WHERE id <= ?;
        """,
        (ord_batches, num_customers, matched_customer_cap, num_orders),
    )

    conn.execute("CREATE INDEX idx_orders_customer_id ON orders(customer_id);")
    conn.commit()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    cust_count = conn.execute("SELECT COUNT(*) FROM customers;").fetchone()[0]
    order_count = conn.execute("SELECT COUNT(*) FROM orders;").fetchone()[0]
    return {
        "customers": int(cust_count),
        "orders": int(order_count),
        "total_records": int(cust_count + order_count),
        "generation_ms": round(elapsed_ms, 2),
    }


def run_inner_join(
    conn: sqlite3.Connection,
    region: Optional[str] = None,
    min_amount: float = 0.0,
    limit: int = 10,
) -> JoinQueryResult:
    """Execute structured INNER JOIN aggregating matched orders by region and tier."""
    validated_region = validate_region(region)
    validated_min = validate_min_amount(min_amount)
    validated_limit = validate_positive_int(limit, "limit", minimum=1, maximum=1000)

    params: List[Any] = [validated_min]
    region_clause = ""
    if validated_region is not None:
        region_clause = "AND c.region = ?"
        params.append(validated_region)
    params.append(validated_limit)

    sql = f"""
        SELECT
            c.region,
            c.tier,
            COUNT(*) AS matched_orders,
            ROUND(SUM(o.amount), 2) AS total_revenue,
            ROUND(AVG(o.amount), 2) AS avg_order_amount
        FROM customers AS c
        INNER JOIN orders AS o
            ON c.customer_id = o.customer_id
        WHERE o.amount >= ?
        {region_clause}
        GROUP BY c.region, c.tier
        ORDER BY total_revenue DESC
        LIMIT ?;
    """
    t0 = time.perf_counter()
    cursor = conn.execute(sql, params)
    rows = cursor.fetchall()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    cols = [desc[0] for desc in cursor.description]
    return JoinQueryResult(
        join_type="INNER JOIN",
        description="Matched customer orders aggregated by region and tier",
        elapsed_ms=round(elapsed_ms, 2),
        columns=cols,
        rows=rows,
    )


def run_left_outer_join(
    conn: sqlite3.Connection,
    region: Optional[str] = None,
    min_amount: float = 0.0,
    limit: int = 5,
) -> JoinQueryResult:
    """Execute LEFT OUTER JOIN identifying customers with and without orders."""
    validated_region = validate_region(region)
    validated_min = validate_min_amount(min_amount)
    validated_limit = validate_positive_int(limit, "limit", minimum=1, maximum=1000)

    params: List[Any] = [validated_min]
    region_clause = ""
    if validated_region is not None:
        region_clause = "WHERE c.region = ?"
        params.append(validated_region)
    params.append(validated_limit)

    sql = f"""
        SELECT
            c.customer_id,
            c.customer_name,
            c.region,
            c.tier,
            COUNT(o.order_id) AS order_count,
            ROUND(COALESCE(SUM(o.amount), 0.0), 2) AS total_spend
        FROM customers AS c
        LEFT OUTER JOIN orders AS o
            ON c.customer_id = o.customer_id
            AND o.amount >= ?
        {region_clause}
        GROUP BY c.customer_id, c.customer_name, c.region, c.tier
        ORDER BY order_count ASC, c.customer_id ASC
        LIMIT ?;
    """
    t0 = time.perf_counter()
    cursor = conn.execute(sql, params)
    rows = cursor.fetchall()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    cols = [desc[0] for desc in cursor.description]
    return JoinQueryResult(
        join_type="LEFT OUTER JOIN",
        description="All customers including zero-order accounts",
        elapsed_ms=round(elapsed_ms, 2),
        columns=cols,
        rows=rows,
    )


def run_right_outer_join(
    conn: sqlite3.Connection,
    min_amount: float = 0.0,
    limit: int = 5,
) -> JoinQueryResult:
    """Execute RIGHT OUTER JOIN surfacing orphan orders with missing customer records."""
    validated_min = validate_min_amount(min_amount)
    validated_limit = validate_positive_int(limit, "limit", minimum=1, maximum=1000)

    sql = """
        SELECT
            o.order_id,
            o.customer_id AS order_customer_id,
            c.customer_name,
            o.category,
            ROUND(o.amount, 2) AS amount,
            o.order_date
        FROM customers AS c
        RIGHT OUTER JOIN orders AS o
            ON c.customer_id = o.customer_id
        WHERE c.customer_id IS NULL
          AND o.amount >= ?
        ORDER BY o.order_id ASC
        LIMIT ?;
    """
    t0 = time.perf_counter()
    cursor = conn.execute(sql, (validated_min, validated_limit))
    rows = cursor.fetchall()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    cols = [desc[0] for desc in cursor.description]
    return JoinQueryResult(
        join_type="RIGHT OUTER JOIN",
        description="Orphan orders with no matching customer record",
        elapsed_ms=round(elapsed_ms, 2),
        columns=cols,
        rows=rows,
    )


def run_full_outer_join(
    conn: sqlite3.Connection,
    min_amount: float = 0.0,
) -> JoinQueryResult:
    """Execute FULL OUTER JOIN reconciling matched, unmatched-customer, and orphan-order rows."""
    validated_min = validate_min_amount(min_amount)

    sql = """
        SELECT
            CASE
                WHEN c.customer_id IS NOT NULL AND o.order_id IS NOT NULL THEN 'matched'
                WHEN c.customer_id IS NOT NULL AND o.order_id IS NULL THEN 'unmatched_customer'
                ELSE 'orphan_order'
            END AS match_status,
            COUNT(*) AS record_count,
            ROUND(COALESCE(SUM(o.amount), 0.0), 2) AS total_amount
        FROM customers AS c
        FULL OUTER JOIN orders AS o
            ON c.customer_id = o.customer_id
        WHERE o.order_id IS NULL OR o.amount >= ?
        GROUP BY match_status
        ORDER BY record_count DESC;
    """
    t0 = time.perf_counter()
    cursor = conn.execute(sql, (validated_min,))
    rows = cursor.fetchall()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    cols = [desc[0] for desc in cursor.description]
    return JoinQueryResult(
        join_type="FULL OUTER JOIN",
        description="Full reconciliation across matched, unmatched customers, and orphan orders",
        elapsed_ms=round(elapsed_ms, 2),
        columns=cols,
        rows=rows,
    )


def execute_joins_suite(
    conn: sqlite3.Connection,
    join_type: str = "all",
    region: Optional[str] = None,
    min_amount: float = 0.0,
    limit: int = 5,
) -> List[JoinQueryResult]:
    """Run one or all structured SQL join queries after validating inputs."""
    mode = validate_join_type(join_type)
    validate_region(region)
    validate_min_amount(min_amount)
    validate_positive_int(limit, "limit", minimum=1, maximum=1000)

    runners = {
        "inner": lambda: run_inner_join(conn, region=region, min_amount=min_amount, limit=limit),
        "left": lambda: run_left_outer_join(conn, region=region, min_amount=min_amount, limit=limit),
        "right": lambda: run_right_outer_join(conn, min_amount=min_amount, limit=limit),
        "full": lambda: run_full_outer_join(conn, min_amount=min_amount),
    }

    keys: Sequence[str] = ("inner", "left", "right", "full") if mode == "all" else (mode,)
    return [runners[k]() for k in keys]
