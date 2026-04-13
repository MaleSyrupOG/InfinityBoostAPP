"""Admin walkthrough self-service endpoints."""

from pydantic import BaseModel
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.services.auth import get_admin_user

router = APIRouter()


class WalkthroughResponse(BaseModel):
    status: str
    has_seen_walkthrough: bool


@router.patch("/me/walkthrough", response_model=WalkthroughResponse)
async def mark_walkthrough_seen(
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark the admin walkthrough as seen for the current user."""
    admin.has_seen_walkthrough = True
    await db.commit()
    return WalkthroughResponse(status="ok", has_seen_walkthrough=True)


@router.post("/me/walkthrough/reset", response_model=WalkthroughResponse)
async def reset_walkthrough(
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Reset the walkthrough flag so it triggers again on next dashboard load."""
    admin.has_seen_walkthrough = False
    await db.commit()
    return WalkthroughResponse(status="ok", has_seen_walkthrough=False)
