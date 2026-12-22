from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.prompt_preset import PromptPreset
from app.schemas.preset import PresetCreate, PresetUpdate


class PresetNotFoundError(Exception):
    pass


async def get_owned_preset(
    db: AsyncSession,
    user_id: UUID,
    preset_id: UUID,
) -> PromptPreset:
    preset = await db.scalar(
        select(PromptPreset).where(
            PromptPreset.id == preset_id,
            PromptPreset.user_id == user_id,
        )
    )
    if preset is None:
        raise PresetNotFoundError
    return preset


async def create_preset(
    db: AsyncSession,
    user_id: UUID,
    payload: PresetCreate,
) -> PromptPreset:
    preset = PromptPreset(user_id=user_id, **payload.model_dump())
    db.add(preset)
    await db.commit()
    await db.refresh(preset)
    return preset


async def list_presets(db: AsyncSession, user_id: UUID) -> list[PromptPreset]:
    result = await db.scalars(
        select(PromptPreset)
        .where(PromptPreset.user_id == user_id)
        .order_by(PromptPreset.updated_at.desc(), PromptPreset.created_at.desc())
    )
    return list(result.all())


async def update_preset(
    db: AsyncSession,
    user_id: UUID,
    preset_id: UUID,
    payload: PresetUpdate,
) -> PromptPreset:
    preset = await get_owned_preset(db, user_id, preset_id)
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(preset, field_name, value)
    preset.updated_at = func.now()
    await db.commit()
    await db.refresh(preset)
    return preset


async def delete_preset(db: AsyncSession, user_id: UUID, preset_id: UUID) -> None:
    preset = await get_owned_preset(db, user_id, preset_id)
    await db.delete(preset)
    await db.commit()
