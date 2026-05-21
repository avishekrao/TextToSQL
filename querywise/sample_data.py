from __future__ import annotations

import sqlite3
from pathlib import Path


def create_sample_finance_db(path: str | Path) -> Path:
    """Create a small personal finance analytics SQLite database."""

    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(
            """
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                institution TEXT NOT NULL,
                account_type TEXT NOT NULL
            );

            CREATE TABLE merchants (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                type TEXT NOT NULL
            );

            CREATE TABLE categories (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                parent_category TEXT
            );

            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL,
                merchant_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                transaction_date TEXT NOT NULL,
                amount REAL NOT NULL,
                description TEXT NOT NULL,
                FOREIGN KEY(account_id) REFERENCES accounts(id),
                FOREIGN KEY(merchant_id) REFERENCES merchants(id),
                FOREIGN KEY(category) REFERENCES categories(name)
            );

            CREATE TABLE budgets (
                id INTEGER PRIMARY KEY,
                month TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                FOREIGN KEY(category) REFERENCES categories(name)
            );
            """
        )
        conn.executemany(
            "INSERT INTO accounts VALUES (?, ?, ?, ?)",
            [
                (1, "Everyday Checking", "Northwind Bank", "checking"),
                (2, "Rewards Credit", "Fabrikam Card", "credit"),
            ],
        )
        conn.executemany(
            "INSERT INTO merchants VALUES (?, ?, ?)",
            [
                (1, "FreshMart", "retail"),
                (2, "Metro Transit", "transport"),
                (3, "StreamBox", "subscription"),
                (4, "City Power", "utility"),
                (5, "Cloud Cafe", "restaurant"),
                (6, "BookBarn", "retail"),
                (7, "Acme Payroll", "income"),
            ],
        )
        conn.executemany(
            "INSERT INTO categories VALUES (?, ?, ?)",
            [
                (1, "Groceries", "Needs"),
                (2, "Transportation", "Needs"),
                (3, "Subscriptions", "Wants"),
                (4, "Utilities", "Needs"),
                (5, "Dining", "Wants"),
                (6, "Books", "Wants"),
                (7, "Income", "Income"),
            ],
        )
        transactions = [
            (1, 2, 1, "Groceries", "2026-01-05", -84.20, "Weekly groceries"),
            (2, 2, 5, "Dining", "2026-01-08", -42.50, "Dinner"),
            (3, 2, 3, "Subscriptions", "2026-01-12", -15.99, "Streaming"),
            (4, 1, 7, "Income", "2026-01-15", 4200.00, "Salary"),
            (5, 2, 2, "Transportation", "2026-01-20", -65.00, "Monthly pass"),
            (6, 2, 4, "Utilities", "2026-01-23", -118.80, "Electric bill"),
            (7, 2, 1, "Groceries", "2026-02-04", -96.45, "Weekly groceries"),
            (8, 2, 5, "Dining", "2026-02-09", -80.10, "Birthday dinner"),
            (9, 2, 3, "Subscriptions", "2026-02-12", -30.98, "Streaming plus music"),
            (10, 1, 7, "Income", "2026-02-15", 4200.00, "Salary"),
            (11, 2, 2, "Transportation", "2026-02-18", -78.40, "Transit and rideshare"),
            (12, 2, 4, "Utilities", "2026-02-24", -132.10, "Electric bill"),
            (13, 2, 6, "Books", "2026-02-26", -34.75, "Technical book"),
            (14, 2, 1, "Groceries", "2026-03-03", -130.25, "Groceries and supplies"),
            (15, 2, 5, "Dining", "2026-03-11", -105.90, "Client dinner"),
            (16, 2, 3, "Subscriptions", "2026-03-12", -30.98, "Streaming plus music"),
            (17, 1, 7, "Income", "2026-03-15", 4200.00, "Salary"),
            (18, 2, 2, "Transportation", "2026-03-21", -92.20, "Transit and rideshare"),
            (19, 2, 4, "Utilities", "2026-03-25", -126.40, "Electric bill"),
            (20, 2, 6, "Books", "2026-03-27", -68.20, "Books"),
        ]
        conn.executemany(
            """
            INSERT INTO transactions(
                id,
                account_id,
                merchant_id,
                category,
                transaction_date,
                amount,
                description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            transactions,
        )
        conn.executemany(
            "INSERT INTO budgets VALUES (?, ?, ?, ?)",
            [
                (1, "2026-01", "Groceries", 450.00),
                (2, "2026-01", "Dining", 180.00),
                (3, "2026-01", "Transportation", 120.00),
                (4, "2026-02", "Groceries", 450.00),
                (5, "2026-02", "Dining", 180.00),
                (6, "2026-02", "Transportation", 120.00),
                (7, "2026-03", "Groceries", 450.00),
                (8, "2026-03", "Dining", 180.00),
                (9, "2026-03", "Transportation", 120.00),
            ],
        )
    return db_path
