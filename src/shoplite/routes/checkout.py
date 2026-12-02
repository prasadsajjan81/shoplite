import asyncio
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..auth import User, current_user
from ..errors import AppError
from ..money import to_cents
from ..payments import PaymentDeclinedError
from .orders import load_order

router = APIRouter(prefix="/api")


@router.post("/checkout", status_code=201)
async def checkout(request: Request, user: User = Depends(current_user)):
    services = request.app.state.services
    retry_after = services.checkout_limiter.retry_after(str(user.id))
    if retry_after:
        raise AppError(429, "RATE_LIMITED", "Too many checkout requests", headers={"Retry-After": str(retry_after)})

    cart = services.carts.get(user.id)
    with cart.lock:
        snapshot = dict(cart.items)

    fingerprint = json.dumps(sorted((int(k), int(v)) for k, v in snapshot.items()), separators=(",", ":"))
    idempotency_key = request.headers.get("Idempotency-Key")

    if idempotency_key:
        repeated = None
        conflict = False
        now = services.clock()
        with services.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM checkout_keys WHERE user_id = ? AND key = ?",
                (user.id, idempotency_key),
            ).fetchone()
            if row:
                if row["processing"]:
                    conflict = True
                elif row["status_code"] is not None:
                    if snapshot and row["fingerprint"] != fingerprint:
                        raise AppError(422, "IDEMPOTENCY_KEY_REUSED", "The idempotency key was used with different cart items")
                    repeated = (row["status_code"], json.loads(row["response_json"]))
            if not conflict and repeated is None:
                if row:
                    conn.execute(
                        "UPDATE checkout_keys SET fingerprint=?, processing=1, status_code=NULL, response_json=NULL, order_id=NULL WHERE user_id=? AND key=?",
                        (fingerprint, user.id, idempotency_key),
                    )
                else:
                    conn.execute(
                        "INSERT INTO checkout_keys (user_id, key, fingerprint, processing, created_at) VALUES (?, ?, ?, 1, ?)",
                        (user.id, idempotency_key, fingerprint, now),
                    )
        if conflict:
            raise AppError(409, "CHECKOUT_IN_PROGRESS", "A checkout with this idempotency key is already in progress")
        if repeated:
            status_code, body = repeated
            return JSONResponse(status_code=status_code, content=body)

    if len(snapshot) > 20:
        raise AppError(400, "VALIDATION_ERROR", "Request validation failed", fields={"cart": "must contain at most 20 distinct products"})
    if not snapshot:
        raise AppError(400, "EMPTY_CART", "Your cart is empty")

    lines = []
    total_cents = 0
    try:
        with services.db.transaction() as conn:
            for product_id, quantity in sorted(snapshot.items(), key=lambda item: int(item[0])):
                product = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
                if product is None:
                    raise AppError(400, "VALIDATION_ERROR", "Request validation failed", fields={"cart": "contains a product that no longer exists"})
                if product["stock"] < quantity:
                    raise AppError(409, "OUT_OF_STOCK", f"{product['name']} does not have enough stock")
                price_cents = to_cents(product["price"])
                lines.append((dict(product), quantity, price_cents))
                total_cents += price_cents * quantity

            for product, quantity, _ in lines:
                conn.execute("UPDATE products SET stock=? WHERE id=?", (product["stock"] - quantity, product["id"]))
    except AppError:
        if idempotency_key:
            services.db.execute("DELETE FROM checkout_keys WHERE user_id=? AND key=?", (user.id, idempotency_key))
        raise

    try:
        await services.payments.charge(total_cents, reference="order-pending")
    except PaymentDeclinedError:
        with services.db.transaction() as conn:
            for product, quantity, _ in lines:
                conn.execute("UPDATE products SET stock=stock+? WHERE id=?", (quantity, product["id"]))
        if idempotency_key:
            services.db.execute("DELETE FROM checkout_keys WHERE user_id=? AND key=?", (user.id, idempotency_key))
        raise AppError(402, "PAYMENT_DECLINED", "Your card was declined")

    now = services.clock()
    with services.db.transaction() as conn:
        order_id = conn.execute(
            "INSERT INTO orders (user_id, status, total_cents, created_at) VALUES (?, 'paid', ?, ?)",
            (user.id, total_cents, now),
        ).lastrowid
        for product, quantity, price_cents in lines:
            conn.execute(
                "INSERT INTO order_items (order_id, product_id, quantity, price_cents) VALUES (?, ?, ?, ?)",
                (order_id, product["id"], quantity, price_cents),
            )
        conn.execute("INSERT INTO invoices (order_id, amount_cents, created_at) VALUES (?, ?, ?)", (order_id, total_cents, now))
        conn.execute(
            "INSERT INTO emails (user_id, order_id, template, created_at) VALUES (?, ?, 'order_confirmation', ?)",
            (user.id, order_id, now),
        )

    with cart.lock:
        cart.items.clear()
    services.product_cache.clear()

    await asyncio.to_thread(
        services.email.send,
        user.email,
        f"Your ShopLite order #{order_id}",
        "Thanks for your order!",
    )

    conn = services.db.connect()
    try:
        body = load_order(conn, order_id)
    finally:
        conn.close()

    if idempotency_key:
        services.db.execute(
            "UPDATE checkout_keys SET processing=0, status_code=201, response_json=?, order_id=? WHERE user_id=? AND key=?",
            (json.dumps(body), order_id, user.id, idempotency_key),
        )
    return body
