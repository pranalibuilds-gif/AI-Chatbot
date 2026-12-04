from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from starlette.concurrency import run_in_threadpool

from app.core.security import CurrentUser, SupabaseJWTVerifier, get_token_verifier
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    verifier: Annotated[SupabaseJWTVerifier, Depends(get_token_verifier)],
) -> CurrentUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        current_user = await run_in_threadpool(verifier.verify, credentials.credentials)
        request.state.current_user_id = current_user.id
        return current_user
    except (PyJWTError, ValueError, TypeError) as error:
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error


__all__ = ["get_current_user", "get_db"]
__all__ = ["get_db"]
