from fastapi import APIRouter, Depends, Request

from ..auth import User, create_session, current_user, verify_password
from ..errors import AppError
from ..schemas import LoginRequest

router = APIRouter(prefix="/api/auth")


@router.post("/login")
async def login(body: LoginRequest, request: Request):
    services = request.app.state.services
    email = body.email.strip().lower()
    retry_after = services.login_limiter.blocked_for(email)
    if retry_after:
        raise AppError(429, "RATE_LIMITED", "Too many login attempts", headers={"Retry-After": str(retry_after)})

    user = services.db.fetch_one("SELECT * FROM users WHERE email = ?", (email,))
    if user is None or not verify_password(body.password, user["password_hash"]):
        services.login_limiter.failure(email)
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password")

    services.login_limiter.success(email)
    token = create_session(request, user["id"])
    return {"token": token, "user": {"id": user["id"], "email": user["email"], "name": user["name"]}}


@router.post("/logout", status_code=204)
async def logout(request: Request, user: User = Depends(current_user)):
    token = request.headers["Authorization"].removeprefix("Bearer ")
    request.app.state.services.db.execute("DELETE FROM sessions WHERE token = ? AND user_id = ?", (token, user.id))
