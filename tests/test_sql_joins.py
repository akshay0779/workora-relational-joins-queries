"""Unit tests for multi-million-row SQL join generation, join semantics, and validation."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_joins import main as cli_main
from src.sql_joins import (
    InputValidationError,
    create_connection,
    execute_joins_suite,
    generate_test_tables,
    run_full_outer_join,
    run_inner_join,
    run_left_outer_join,
    run_right_outer_join,
    validate_existing_database,
)


class TestRelationalJoins(unittest.TestCase):
    """Validate SQL inner/outer join behavior and clear input error handling."""

    def setUp(self) -> None:
        self.conn = create_connection(":memory:")
        self.stats = generate_test_tables(self.conn, num_orders=2_000, num_customers=100)

    def tearDown(self) -> None:
        self.conn.close()

    def test_inner_join_returns_aggregated_matched_revenue(self) -> None:
        res = run_inner_join(self.conn, limit=12)
        self.assertEqual(res.join_type, "INNER JOIN")
        self.assertGreater(len(res.rows), 0)
        total_matched = sum(row[2] for row in res.rows)
        # 2000 orders minus 20 orphan orders (every 100th order) = 1980 matched
        self.assertEqual(total_matched, 1980)

    def test_left_outer_join_surfaces_zero_order_customers(self) -> None:
        res = run_left_outer_join(self.conn, limit=10)
        self.assertEqual(res.join_type, "LEFT OUTER JOIN")
        zero_order_rows = [r for r in res.rows if r[4] == 0]
        # Top 5% of 100 customers = customer IDs 96..100 have 0 orders
        self.assertEqual(len(zero_order_rows), 5)

    def test_right_outer_join_surfaces_orphan_orders(self) -> None:
        res = run_right_outer_join(self.conn, limit=25)
        self.assertEqual(res.join_type, "RIGHT OUTER JOIN")
        self.assertEqual(len(res.rows), 20)
        for row in res.rows:
            self.assertIsNone(row[2])  # customer_name is NULL for orphan orders

    def test_full_outer_join_reconciles_all_three_categories(self) -> None:
        res = run_full_outer_join(self.conn)
        counts = {row[0]: row[1] for row in res.rows}
        self.assertEqual(counts["matched"], 1980)
        self.assertEqual(counts["orphan_order"], 20)
        self.assertEqual(counts["unmatched_customer"], 5)

    def test_invalid_inputs_raise_clear_messages(self) -> None:
        with self.assertRaises(InputValidationError) as ctx_rows:
            generate_test_tables(self.conn, num_orders=0, num_customers=100)
        self.assertIn("between 1 and 20,000,000", str(ctx_rows.exception))

        with self.assertRaises(InputValidationError) as ctx_join:
            execute_joins_suite(self.conn, join_type="cross_magic")
        self.assertIn("Invalid join type", str(ctx_join.exception))

        with self.assertRaises(InputValidationError) as ctx_region:
            execute_joins_suite(self.conn, region="Atlantis")
        self.assertIn("Invalid region", str(ctx_region.exception))

        with self.assertRaises(InputValidationError) as ctx_amt:
            execute_joins_suite(self.conn, min_amount=-50.0)
        self.assertIn("must be finite and >= 0", str(ctx_amt.exception))

        with self.assertRaises(InputValidationError) as ctx_db:
            validate_existing_database(ROOT / "missing_db.sqlite")
        self.assertIn("Database file not found", str(ctx_db.exception))

    def test_invalid_sqlite_file_raises_clear_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_db = Path(tmpdir) / "not_a_db.db"
            bad_db.write_text("corrupted text", encoding="utf-8")
            with self.assertRaises(InputValidationError) as ctx_bad:
                validate_existing_database(bad_db)
            self.assertIn("not a valid SQLite database", str(ctx_bad.exception))

    def test_cli_valid_and_invalid_exit_codes(self) -> None:
        rc_ok = cli_main(["--rows", "5000", "--customers", "100", "--join-type", "all"])
        self.assertEqual(rc_ok, 0)

        rc_bad_rows = cli_main(["--rows", "-10"])
        self.assertEqual(rc_bad_rows, 2)

        rc_bad_nogen = cli_main(["--no-generate"])
        self.assertEqual(rc_bad_nogen, 2)

    def test_sql_file_and_readme_present(self) -> None:
        sql_text = (ROOT / "sql" / "joins_queries.sql").read_text(encoding="utf-8")
        for keyword in ["INNER JOIN", "LEFT OUTER JOIN", "RIGHT OUTER JOIN", "FULL OUTER JOIN"]:
            self.assertIn(keyword, sql_text)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ["run_joins.py", "--rows", "--join-type", "unittest"]:
            self.assertIn(token, readme)


if __name__ == "__main__":
    unittest.main()
