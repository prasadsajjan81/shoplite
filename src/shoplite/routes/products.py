from fastapi import APIRouter, Request

from ..money import to_cents
from ..errors import AppError

router = APIRouter(prefix="/api")


def product_out(row: dict) -> dict:
    return {"id": row["id"], "name": row["name"], "price_cents": to_cents(row["price"]), "stock": row["stock"]}


@router.get("/products")
async def list_products(request: Request, q: str | None = None):
    services = request.app.state.services
    client_ip = request.client.host if request.client else "unknown"
    retry_after = services.product_limiter.retry_after(client_ip)
    if retry_after:
        raise AppError(429, "RATE_LIMITED", "Too many requests", headers={"Retry-After": str(retry_after)})

    if q is not None and len(q) > 100:
        raise AppError(400, "VALIDATION_ERROR", "Request validation failed", fields={"q": "must be at most 100 characters"})

    q = (q or "").strip()
    cached = services.product_cache.get(q)
    if cached is not None:
        if isinstance(cached, dict):
            return cached

    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = services.db.fetch_all(
            "SELECT * FROM products WHERE name LIKE ? ESCAPE '\\' ORDER BY id",
            (f"%{escaped}%",),
        )
    else:
        rows = services.db.fetch_all("SELECT * FROM products ORDER BY id")
    body = {"items": [product_out(row) for row in rows]}
    services.product_cache.set(q, body)
    return body
