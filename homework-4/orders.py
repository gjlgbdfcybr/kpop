from fastapi import HTTPException, Path, Query

from common import create_app, database, enqueue


def finish_order(event):
    status = "FINISHED" if event["success"] else "CANCELLED"
    with database() as db:
        db.execute("UPDATE orders SET status = ? WHERE id = ? AND status = 'NEW'",
                   (status, event["order_id"]))


schema = """
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        amount INTEGER NOT NULL,
        description TEXT NOT NULL,
        status TEXT DEFAULT 'NEW'
    );
"""
app = create_app("orders", schema, "payment_results", "payment_requests", finish_order)


@app.post("/orders", status_code=201)
def create_order(user_id: int = Query(gt=0, le=10**12),
                 amount: int = Query(gt=0, le=10**12),
                 description: str = Query(min_length=1, max_length=200)):
    with database() as db:
        order_id = db.execute(
            "INSERT INTO orders (user_id, amount, description) VALUES (?, ?, ?)",
            (user_id, amount, description)
        ).lastrowid

        enqueue(db, {"order_id": order_id, "user_id": user_id, "amount": amount})
    return {"id": order_id, "status": "NEW"}


@app.get("/orders")
def list_orders(user_id: int = Query(gt=0, le=10**12)):
    with database() as db:
        rows = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id", (user_id,))
        return [dict(row) for row in rows]


@app.get("/orders/{order_id}")
def get_order(order_id: int = Path(gt=0, le=2**63 - 1), user_id: int = Query(gt=0, le=10**12)):
    with database() as db:
        row = db.execute("SELECT * FROM orders WHERE id = ? AND user_id = ?",
                         (order_id, user_id)).fetchone()
        if not row:
            raise HTTPException(404, "Order not found")
        return dict(row)
