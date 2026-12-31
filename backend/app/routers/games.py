import logging
import uuid as uuid_lib
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID

from app.database import get_db
from app.redis import redis_client
from app.upload_validation import validate_image_upload
from app.models.game import Game
from app.models.service import Service
from app.schemas.game import GameCreate, GameUpdate, GameResponse
from app.services.auth import get_admin_user
from app.permissions import require_permission, MANAGE_CATALOG
from app.models.user import User
from app.wording import counted

logger = logging.getLogger(__name__)

UPLOAD_DIR = Path("/app/uploads/games")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

router = APIRouter(prefix="/games", tags=["Games"])


def _game_to_response(game: Game, service_count: int = 0) -> GameResponse:
    return GameResponse(
        id=game.id,
        name=game.name,
        slug=game.slug,
        subtitle=game.subtitle,
        description=game.description,
        image_url=game.image_url,
        is_active=game.is_active,
        sort_order=game.sort_order,
        categories=game.categories,
        currency_name=game.currency_name or "Gold",
        regions=game.regions,
        created_at=game.created_at,
        service_count=service_count,
    )


@router.get("", response_model=list[GameResponse])
async def list_games(db: AsyncSession = Depends(get_db)):
    """List active games (public). Sorted by sort_order."""
    cache_key = "games:list:active"
    
    # Try cache first (gracefully degrade if Redis unavailable)
    try:
        cached = await redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.error("Redis cache read failed for games: %s", e)

    result = await db.execute(
        select(Game)
        .where(Game.is_active == True)
        .order_by(Game.sort_order, Game.name)
        .limit(50)
    )
    games = result.scalars().all()

    # Get service counts
    count_result = await db.execute(
        select(Service.game_id, func.count(Service.id))
        .where(Service.is_active == True)
        .group_by(Service.game_id)
    )
    counts = dict(count_result.all())

    response_data = [_game_to_response(g, counts.get(g.id, 0)) for g in games]
    
    # Cache for 1 hour (3600 seconds)
    try:
        data_to_cache = [r.model_dump(mode="json") for r in response_data]
        await redis_client.setex(cache_key, 3600, json.dumps(data_to_cache))
    except Exception as e:
        logger.error(f"Failed to cache games: {e}")
    
    return response_data


@router.get("/all", response_model=list[GameResponse])
async def list_all_games(
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """List all games including inactive (admin only)."""
    result = await db.execute(
        select(Game).order_by(Game.sort_order, Game.name).limit(50)
    )
    games = result.scalars().all()

    count_result = await db.execute(
        select(Service.game_id, func.count(Service.id))
        .group_by(Service.game_id)
    )
    counts = dict(count_result.all())

    return [_game_to_response(g, counts.get(g.id, 0)) for g in games]


@router.get("/{game_id}", response_model=GameResponse)
async def get_game(game_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a specific game by ID."""
    result = await db.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    count_result = await db.execute(
        select(func.count(Service.id)).where(Service.game_id == game_id)
    )
    service_count = count_result.scalar() or 0

    return _game_to_response(game, service_count)


@router.post("", response_model=GameResponse)
async def create_game(
    data: GameCreate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Create a new game (admin only)."""
    existing = await db.execute(select(Game).where(Game.slug == data.slug))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Game with this slug already exists")

    game = Game(
        name=data.name,
        slug=data.slug,
        subtitle=data.subtitle,
        description=data.description,
        image_url=data.image_url,
        is_active=data.is_active,
        sort_order=data.sort_order,
        categories=data.categories,
        currency_name=data.currency_name,
        regions=data.regions,
    )
    db.add(game)
    await db.commit()
    await db.refresh(game)
    await redis_client.delete("games:list:active")

    return _game_to_response(game, 0)


@router.put("/{game_id}", response_model=GameResponse)
async def update_game(
    game_id: UUID,
    data: GameUpdate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Update a game (admin only)."""
    result = await db.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    update_data = data.model_dump(exclude_unset=True)

    # If slug is being changed, check uniqueness
    if "slug" in update_data and update_data["slug"] != game.slug:
        dup = await db.execute(select(Game).where(Game.slug == update_data["slug"]))
        if dup.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Game with this slug already exists")

    _GAME_ALLOWED_FIELDS = {
        "name", "slug", "subtitle", "description", "image_url",
        "is_active", "sort_order", "categories", "currency_name", "regions",
    }
    for field, value in update_data.items():
        if field in _GAME_ALLOWED_FIELDS:
            setattr(game, field, value)

    await db.commit()
    await db.refresh(game)
    await redis_client.delete("games:list:active")

    count_result = await db.execute(
        select(func.count(Service.id)).where(Service.game_id == game_id)
    )
    service_count = count_result.scalar() or 0

    return _game_to_response(game, service_count)


@router.delete("/{game_id}")
async def delete_game(
    game_id: UUID,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Delete a game (admin only). Fails if services are assigned to it."""
    result = await db.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    count_result = await db.execute(
        select(func.count(Service.id)).where(Service.game_id == game_id)
    )
    service_count = count_result.scalar() or 0
    if service_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete game: {counted(service_count, 'service is', 'services are')} assigned to it. Reassign or remove them first.",
        )

    await db.delete(game)
    await db.commit()
    await redis_client.delete("games:list:active")

    return {"message": "Game deleted successfully"}


@router.post("/{game_id}/image")
async def upload_game_image(
    game_id: UUID,
    file: UploadFile = File(...),
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Upload an image for a game (admin only)."""
    result = await db.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    # Read file content in chunks with a 5 MB hard limit
    max_size = 5 * 1024 * 1024  # 5 MB
    chunk_size = 1024 * 1024    # 1 MB
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_size:
            raise HTTPException(
                status_code=413,
                detail=f"Image exceeds maximum allowed size of {max_size // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    try:
        content, ext = validate_image_upload(content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    filename = f"{uuid_lib.uuid4()}.{ext}"
    filepath = UPLOAD_DIR / filename

    with open(filepath, "wb") as f:
        f.write(content)

    game.image_url = f"/uploads/games/{filename}"
    await db.commit()
    await redis_client.delete("games:list:active")

    return {"image_url": game.image_url}


@router.delete("/{game_id}/image")
async def delete_game_image(
    game_id: UUID,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Delete the image for a game (admin only)."""
    result = await db.execute(select(Game).where(Game.id == game_id))
    game = result.scalar_one_or_none()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    if game.image_url and game.image_url.startswith("/uploads/"):
        filename = game.image_url.split("/")[-1]
        filepath = UPLOAD_DIR / filename
        if filepath.resolve().is_relative_to(UPLOAD_DIR.resolve()) and filepath.exists():
            filepath.unlink()

    game.image_url = None
    await db.commit()
    await redis_client.delete("games:list:active")

    return {"message": "Image deleted"}
