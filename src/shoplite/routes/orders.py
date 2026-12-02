import sqlite3

from fastapi import APIRouter, Depends, Request

from ..auth import User, current_user
from ..errors import AppError

router = APIRouter(prefix="/api/orders")


def order_summary(row: dict) -> dict:
    return {"id": row["id"], "status": row["status"], "total_cents": row["total_cents"], "created_at": row["created_at"]}


def load_order(conn: sqlite3.Connection, order_id: int) -> dict | None:
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order is None:
        return None
    items = conn.execute(
        """SELECT order_items.product_id, products.name, order_items.quantity, order_items.price_cents
             FROM order_items JOIN products ON products.id = order_items.product_id
            WHERE order_items.order_id = ?
            ORDER BY order_items.id""",
        (order_id,),
    ).fetchall()
    return {**order_summary(dict(order)), "items": [dict(item) for item in items]}


@router.get("")
async def list_orders(request: Request, user: User = Depends(current_user), page: int = 1, limit: int = 10):
    db = request.app.state.services.db
    if page < 1:
        page = 1
    if limit < 1:
        limit = 10

    total_row = db.fetch_one("SELECT COUNT(*) AS total FROM orders WHERE user_id = ?", (user.id,))
    total = total_row["total"] if total_row else 0
    rows = db.fetch_all(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (user.id, limit, (page - 1) * limit),
    )
    return {
        "page": page,
        "limit": limit,
        "total": total,
        "items": [order_summary(row) for row in rows],
    }


@router.get("/{order_id}")
async def get_order(order_id: int, request: Request, user: User = Depends(current_user)):
    conn = request.app.state.services.db.connect()
    try:
        owner = conn.execute("SELECT user_id FROM orders WHERE id = ?", (order_id,)).fetchone()
        if owner is None or owner["user_id"] != user.id:
            order = None
        else:
            order = load_order(conn, order_id)
    finally:
        conn.close()
    if order is None:
        raise AppError(404, "NOT_FOUND", "Order not found")
    return order


@router.get("")
async def list_orders(request: Request, user: User = Depends(current_user), page: int = 1, limit: int = 10):
    db = request.app.state.services.db
    if page < 1:
        page = 1
    if limit < 1:
        limit = 10
    if limit > 50:
        limit = 50

    total_row = db.fetch_one("SELECT COUNT(*) AS total FROM orders WHERE user_id = ?", (user.id,))
    total = total_row["total"] if total_row else 0
    rows = db.fetch_all(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (user.id, limit, (page - 1) * limit),
    )
    return {
        "page": page,
        "limit": limit,
        "total": total,
        "items": [order_summary(row) for row in rows],
    }
