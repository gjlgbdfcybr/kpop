import sqlite3

from fastapi import HTTPException, Query

from common import create_app, database, enqueue


def pay(event):
    order_id = event["order_id"]
    amount = event["amount"]

    with database() as db:
        # повтор того же заказа не должен менять баланс
        added = db.execute("INSERT OR IGNORE INTO inbox VALUES (?)", (order_id,))
        if not added.rowcount:
            return

        payment = db.execute(
            "UPDATE accounts SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
            (amount, event["user_id"], amount)
        )
        enqueue(db, {"order_id": order_id, "success": payment.rowcount == 1})


schema = """
    CREATE TABLE IF NOT EXISTS inbox (order_id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS accounts (
        user_id INTEGER PRIMARY KEY,
        balance INTEGER NOT NULL DEFAULT 0 CHECK(typeof(balance) = 'integer' AND balance >= 0)
    );
"""
app = create_app("payments", schema, "payment_requests", "payment_results", pay)


@app.post("/payments/accounts", status_code=201)
def create_account(user_id: int = Query(gt=0, le=10**12)):
    with database() as db:
        created = db.execute("INSERT OR IGNORE INTO accounts (user_id) VALUES (?)", (user_id,))
        if not created.rowcount:
            raise HTTPException(409, "Account already exists")
    return {"user_id": user_id, "balance": 0}


@app.post("/payments/top-up")
def top_up(user_id: int = Query(gt=0, le=10**12), amount: int = Query(gt=0, le=10**12)):
    with database() as db:
        try:
            row = db.execute(
                "UPDATE accounts SET balance = balance + ? WHERE user_id = ? RETURNING user_id, balance",
                (amount, user_id)
            ).fetchone()
        except sqlite3.IntegrityError:
            raise HTTPException(400, "Balance limit exceeded")
        if not row:
            raise HTTPException(404, "Account not found")
        return dict(row)


@app.get("/payments/balance")
def balance(user_id: int = Query(gt=0, le=10**12)):
    with database() as db:
        row = db.execute("SELECT * FROM accounts WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Account not found")
        return dict(row)
