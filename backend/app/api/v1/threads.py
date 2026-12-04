from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.security import CurrentUser
from app.models.thread import Thread
from app.schemas.thread import (
    ThreadCreate,
    ThreadDetailResponse,
    ThreadResponse,
    ThreadUpdate,
)
from app.services.thread_service import (
    ThreadNotFoundError,
    create_thread,
    delete_thread,
    get_thread_detail,
    list_threads,
    update_thread,
)

router = APIRouter(prefix="/threads", tags=["threads"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Thread not found")


@router.post("", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
async def post_thread(
    payload: ThreadCreate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Thread:
    return await create_thread(db, current_user.id, payload)


@router.get("", response_model=list[ThreadResponse])
async def get_threads(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Thread]:
    return await list_threads(db, current_user.id, limit=limit, offset=offset)


@router.get("/{thread_id}", response_model=ThreadDetailResponse)
async def get_thread(
    thread_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ThreadDetailResponse:
    try:
        return await get_thread_detail(db, current_user.id, thread_id)
    except ThreadNotFoundError as error:
        raise _not_found() from error


@router.patch("/{thread_id}", response_model=ThreadResponse)
async def patch_thread(
    thread_id: UUID,
    payload: ThreadUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Thread:
    try:
        return await update_thread(db, current_user.id, thread_id, payload)
    except ThreadNotFoundError as error:
        raise _not_found() from error


@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_thread(
    thread_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    try:
        await delete_thread(db, current_user.id, thread_id)
    except ThreadNotFoundError as error:
        raise _not_found() from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
