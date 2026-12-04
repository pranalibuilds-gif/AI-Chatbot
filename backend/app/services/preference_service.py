from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user_preference import UserPreference
from app.schemas.preference import PreferenceUpdate


async def get_or_create_preferences(db: AsyncSession, user_id: UUID) -> UserPreference:
    preference = await db.get(UserPreference, user_id)
    if preference is not None:
        return preference

    preference = UserPreference(user_id=user_id)
    db.add(preference)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        preference = await db.scalar(
            select(UserPreference).where(UserPreference.user_id == user_id)
        )
        if preference is None:
            raise
        return preference

    await db.refresh(preference)
    return preference


async def update_preferences(
    db: AsyncSession, user_id: UUID, payload: PreferenceUpdate
) -> UserPreference:
    preference = await get_or_create_preferences(db, user_id)
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(preference, field_name, value)

    await db.commit()
    await db.refresh(preference)
    return preference
