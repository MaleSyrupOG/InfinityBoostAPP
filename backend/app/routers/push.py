"""
Push Notification API Endpoints

Handles push subscription management and VAPID public key retrieval.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from pydantic import BaseModel, ConfigDict, Field, field_validator
from uuid import UUID

from app.config import get_settings
from app.database import get_db
from app.models.user import User
from app.models.notification import PushSubscription
from app.services.auth import get_current_user
from app.services.push_service import is_push_service

router = APIRouter(prefix="/push", tags=["Push Notifications"])

# Of each person. A notice goes to all of them, one after another, and with a new one the oldest goes.
MOST_BROWSERS = 10


async def _forget_old_browsers(db: AsyncSession, user: User, this_one: PushSubscription) -> None:
    """With the subscription of now, which stays however old it is. Whoever it is of is locked: two at once count each other."""
    await db.flush()
    await db.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    others = select(PushSubscription.id).where(PushSubscription.user_id == user.id, PushSubscription.id != this_one.id)
    await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(
        others.order_by(PushSubscription.created_at.desc(), PushSubscription.id).offset(MOST_BROWSERS - 1)
    )))


class PushSubscriptionCreate(BaseModel):
    """Schema for creating a push subscription."""
    model_config = ConfigDict(strict=True)

    endpoint: str = Field(..., max_length=2048)
    p256dh_key: str = Field(..., max_length=200)
    auth_key: str = Field(..., max_length=50)
    user_agent: str | None = Field(None, max_length=500)
    device_name: str | None = Field(None, max_length=100)

    @field_validator('endpoint')
    @classmethod
    def validate_endpoint(cls, v):
        if not is_push_service(v):
            raise ValueError("This address is not of the push service of a browser")
        return v


class PushSubscriptionUpdate(BaseModel):
    """Schema for updating subscription preferences."""
    model_config = ConfigDict(strict=True)

    notify_orders: bool | None = None
    notify_messages: bool | None = None
    notify_promotions: bool | None = None
    device_name: str | None = Field(None, max_length=100)


class PushSubscriptionResponse(BaseModel):
    """Response schema for push subscription."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    endpoint: str
    device_name: str | None
    notify_orders: bool
    notify_messages: bool
    notify_promotions: bool
    created_at: str


@router.get("/vapid-public-key")
async def get_vapid_public_key():
    """
    Get the VAPID public key for push subscription.
    This is needed by the frontend to subscribe to push notifications.
    """
    public_key = get_settings().vapid_public_key
    if not public_key:
        raise HTTPException(status_code=503, detail="Push notifications not configured")

    return {"publicKey": public_key}


@router.post("/subscribe", response_model=PushSubscriptionResponse)
async def subscribe_to_push(
    subscription: PushSubscriptionCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Subscribe to push notifications.
    Creates or updates a push subscription for the current user.
    """
    # Check if subscription already exists (by endpoint)
    result = await db.execute(
        select(PushSubscription).where(PushSubscription.endpoint == subscription.endpoint)
    )
    existing = result.scalar_one_or_none()

    if existing:
        # Two people can use one browser, and it sends the same keys for both. With others it is another browser
        if existing.user_id != user.id and (existing.p256dh_key, existing.auth_key) != (subscription.p256dh_key, subscription.auth_key):
            raise HTTPException(status_code=409, detail="The notices of this address are of somebody else")
        # Update existing subscription
        existing.p256dh_key = subscription.p256dh_key
        existing.auth_key = subscription.auth_key
        existing.user_agent = subscription.user_agent
        existing.user_id = user.id  # In case user changed

        if subscription.device_name:
            existing.device_name = subscription.device_name

        await _forget_old_browsers(db, user, existing)
        await db.commit()
        await db.refresh(existing)

        return PushSubscriptionResponse(
            id=existing.id,
            endpoint=existing.endpoint,
            device_name=existing.device_name,
            notify_orders=existing.notify_orders,
            notify_messages=existing.notify_messages,
            notify_promotions=existing.notify_promotions,
            created_at=existing.created_at.isoformat()
        )

    # Create new subscription
    new_subscription = PushSubscription(
        user_id=user.id,
        endpoint=subscription.endpoint,
        p256dh_key=subscription.p256dh_key,
        auth_key=subscription.auth_key,
        user_agent=subscription.user_agent,
        device_name=subscription.device_name
    )
    db.add(new_subscription)
    await _forget_old_browsers(db, user, new_subscription)
    await db.commit()
    await db.refresh(new_subscription)

    return PushSubscriptionResponse(
        id=new_subscription.id,
        endpoint=new_subscription.endpoint,
        device_name=new_subscription.device_name,
        notify_orders=new_subscription.notify_orders,
        notify_messages=new_subscription.notify_messages,
        notify_promotions=new_subscription.notify_promotions,
        created_at=new_subscription.created_at.isoformat()
    )


@router.delete("/unsubscribe")
async def unsubscribe_from_push(
    endpoint: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Unsubscribe from push notifications.
    Removes the subscription matching the given endpoint.
    """
    result = await db.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == endpoint,
            PushSubscription.user_id == user.id
        )
    )

    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Subscription not found")

    await db.commit()

    return {"message": "Successfully unsubscribed from push notifications"}


@router.get("/subscriptions", response_model=list[PushSubscriptionResponse])
async def list_subscriptions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    List all push subscriptions for the current user.
    Useful for managing notifications across multiple devices.
    """
    result = await db.execute(
        select(PushSubscription).where(PushSubscription.user_id == user.id)
    )
    subscriptions = result.scalars().all()

    return [
        PushSubscriptionResponse(
            id=sub.id,
            endpoint=sub.endpoint,
            device_name=sub.device_name,
            notify_orders=sub.notify_orders,
            notify_messages=sub.notify_messages,
            notify_promotions=sub.notify_promotions,
            created_at=sub.created_at.isoformat()
        )
        for sub in subscriptions
    ]


@router.patch("/subscriptions/{subscription_id}", response_model=PushSubscriptionResponse)
async def update_subscription(
    subscription_id: UUID,
    updates: PushSubscriptionUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Update push subscription preferences.
    Allows users to toggle notification types on/off.
    """
    result = await db.execute(
        select(PushSubscription).where(
            PushSubscription.id == subscription_id,
            PushSubscription.user_id == user.id
        )
    )
    subscription = result.scalar_one_or_none()

    if not subscription:
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Update preferences
    if updates.notify_orders is not None:
        subscription.notify_orders = updates.notify_orders
    if updates.notify_messages is not None:
        subscription.notify_messages = updates.notify_messages
    if updates.notify_promotions is not None:
        subscription.notify_promotions = updates.notify_promotions
    if updates.device_name is not None:
        subscription.device_name = updates.device_name

    await db.commit()
    await db.refresh(subscription)

    return PushSubscriptionResponse(
        id=subscription.id,
        endpoint=subscription.endpoint,
        device_name=subscription.device_name,
        notify_orders=subscription.notify_orders,
        notify_messages=subscription.notify_messages,
        notify_promotions=subscription.notify_promotions,
        created_at=subscription.created_at.isoformat()
    )


@router.delete("/subscriptions/{subscription_id}")
async def delete_subscription(
    subscription_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Delete a specific push subscription.
    """
    result = await db.execute(
        delete(PushSubscription).where(
            PushSubscription.id == subscription_id,
            PushSubscription.user_id == user.id
        )
    )

    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Subscription not found")

    await db.commit()

    return {"message": "Subscription deleted successfully"}
