from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.security import CurrentUser
from app.models.prompt_preset import PromptPreset
from app.schemas.preset import PresetCreate, PresetResponse, PresetUpdate
from app.services.preset_service import (
    PresetNotFoundError,
    create_preset,
    delete_preset,
    list_presets,
    update_preset,
)

router = APIRouter(prefix="/presets", tags=["presets"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Preset not found")


@router.post("", response_model=PresetResponse, status_code=status.HTTP_201_CREATED)
async def post_preset(
    payload: PresetCreate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PromptPreset:
    return await create_preset(db, current_user.id, payload)


@router.get("", response_model=list[PresetResponse])
async def get_presets(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[PromptPreset]:
    return await list_presets(db, current_user.id)


@router.patch("/{preset_id}", response_model=PresetResponse)
async def patch_preset(
    preset_id: UUID,
    payload: PresetUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PromptPreset:
    try:
        return await update_preset(db, current_user.id, preset_id, payload)
    except PresetNotFoundError as error:
        raise _not_found() from error


@router.delete("/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_preset(
    preset_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    try:
        await delete_preset(db, current_user.id, preset_id)
    except PresetNotFoundError as error:
        raise _not_found() from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
