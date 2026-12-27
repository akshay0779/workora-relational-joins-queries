"""CLI to generate multi-million record SQLite tables and run SQL inner/outer joins."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.sql_joins import (
    VALID_JOIN_TYPES,
    VALID_REGIONS,
    InputValidationError,
    JoinQueryResult,
    create_connection,
    execute_joins_suite,
    generate_test_tables,
    validate_existing_database,
    validate_join_type,
    validate_min_amount,
    validate_positive_int,
    validate_region,
)


def _format_table(result: JoinQueryResult) -> str:
    widths = [len(col) for col in result.columns]
    str_rows = [[str(val) for val in row] for row in result.rows]
    for row in str_rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    header = " | ".join(col.ljust(widths[i]) for i, col in enumerate(result.columns))
    sep = "-+-".join("-" * w for w in widths)
    lines = [
        f"[{result.join_type}] {result.description} ({result.elapsed_ms:.2f} ms)",
        f"  {header}",
        f"  {sep}",
    ]
    for row in str_rows:
        lines.append("  " + " | ".join(row[i].ljust(widths[i]) for i in range(len(row))))
    if not str_rows:
        lines.append("  (0 rows returned)")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run structured SQL inner and outer joins on multi-million record "
            "SQLite test tables with strict input validation."
        )
    )
    parser.add_argument(
        "--rows",
        type=int,
        default=2_000_000,
        help="Number of order records to generate (default: 2,000,000).",
    )
    parser.add_argument(
        "--customers",
        type=int,
        default=100_000,
        help="Number of customer records to generate (default: 100,000).",
    )
    parser.add_argument(
        "--join-type",
        default="all",
        help=f"SQL join query to run ({', '.join(VALID_JOIN_TYPES)}).",
    )
    parser.add_argument(
        "--region",
        default=None,
        help=f"Optional region filter ({', '.join(VALID_REGIONS)}, or ALL).",
    )
    parser.add_argument(
        "--min-amount",
        type=float,
        default=0.0,
        help="Minimum order amount filter (>= 0.0).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Maximum sample rows displayed for detail queries (1..1000).",
    )
    parser.add_argument(
        "--db-path",
        default=":memory:",
        help="SQLite database path (defaults to ':memory:').",
    )
    parser.add_argument(
        "--no-generate",
        action="store_true",
        help="Query an existing SQLite database at --db-path without regenerating tables.",
    )
    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        validate_join_type(args.join_type)
        validate_region(args.region)
        validate_min_amount(args.min_amount)
        validate_positive_int(args.limit, "limit", minimum=1, maximum=1000)

        if args.no_generate:
            if args.db_path == ":memory:":
                raise InputValidationError(
                    "Cannot use '--no-generate' with ':memory:'. Provide '--db-path <file.db>'."
                )
            db_file = validate_existing_database(args.db_path)
            conn = create_connection(db_file)
            cust_count = conn.execute("SELECT COUNT(*) FROM customers;").fetchone()[0]
            order_count = conn.execute("SELECT COUNT(*) FROM orders;").fetchone()[0]
            stats = {
                "customers": cust_count,
                "orders": order_count,
                "total_records": cust_count + order_count,
                "generation_ms": 0.0,
            }
        else:
            validate_positive_int(args.rows, "rows", minimum=1, maximum=20_000_000)
            validate_positive_int(args.customers, "customers", minimum=20, maximum=5_000_000)
            conn = create_connection(args.db_path)
            stats = generate_test_tables(
                conn,
                num_orders=args.rows,
                num_customers=args.customers,
            )

        results = execute_joins_suite(
            conn,
            join_type=args.join_type,
            region=args.region,
            min_amount=args.min_amount,
            limit=args.limit,
        )
    except InputValidationError as exc:
        print(f"[INPUT ERROR] {exc}", file=sys.stderr)
        return 2

    try:
        print(
            f"Tables ready: customers={stats['customers']:,}, "
            f"orders={stats['orders']:,}, "
            f"total_records={stats['total_records']:,} "
            f"(build_ms={stats['generation_ms']:.2f} ms)"
        )
        print()
        for res in results:
            print(_format_table(res))
            print()
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
