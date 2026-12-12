from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.exceptions import ConflictError, ForbiddenError
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.user import UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserResponse)
async def get_me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    data: UserUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    update_data = data.model_dump(exclude_unset=True)
    if user.is_demo and (
        update_data.get("phone_number")
        or update_data.get("daily_call_enabled")
        or update_data.get("weekly_review_enabled")
        or update_data.get("call_retry_enabled")
    ):
        raise ForbiddenError("Phone calls are off in the demo. Try Talk to Fivo instead.")
    phone = update_data.get("phone_number")
    if phone and phone != user.phone_number:
        # Unique: an inbound call is matched to its account by number.
        taken = await session.scalar(
            select(User.id).where(User.phone_number == phone, User.id != user.id)
        )
        if taken is not None:
            raise ConflictError("That number is already linked to another Fivo account")
    for field, value in update_data.items():
        setattr(user, field, value)
    if update_data.get("timezone"):
        # Chosen by hand: no device changes it after this, UTC included.
        user.timezone_set = True
    await session.flush()
    # Refresh inside the active greenlet so model_validate doesn't trigger an
    # implicit lazy-load after the session context closes.
    await session.refresh(user)
    return UserResponse.model_validate(user)
