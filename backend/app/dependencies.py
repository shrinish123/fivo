import uuid

import jwt
from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.database import get_session
from app.core.exceptions import UnauthorizedError
from app.core.security import decode_token
from app.models.user import User


async def get_current_user(
    authorization: str = Header(..., description="Bearer <token>"),
    # Never a reason to refuse the request: a name the server doesn't know
    # is ignored.
    x_timezone: str | None = Header(
        default=None, description="The device's timezone, e.g. Asia/Kolkata"
    ),
    session: AsyncSession = Depends(get_session),
) -> User:
    if not authorization.startswith("Bearer "):
        raise UnauthorizedError("Invalid authorization header format")

    token = authorization.removeprefix("Bearer ")

    try:
        payload = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise UnauthorizedError("Token has expired") from None
    except jwt.InvalidTokenError:
        raise UnauthorizedError("Invalid token") from None

    if payload.get("type") != "access":
        raise UnauthorizedError("Invalid token type")

    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedError("Invalid token payload")

    result = await session.execute(
        select(User).where(User.id == uuid.UUID(user_id), User.is_active.is_(True))
    )
    user = result.scalar_one_or_none()

    if not user:
        raise UnauthorizedError("User not found or inactive")

    # Before the endpoint runs, so this very request counts days in it.
    await local_time.take_device_timezone(session, user, x_timezone)
    return user
