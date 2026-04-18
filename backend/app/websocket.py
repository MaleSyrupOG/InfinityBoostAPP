import logging
from fastapi import WebSocket, WebSocketDisconnect
from typing import Dict, Set
import json

from app.metrics import ACTIVE_WEBSOCKETS

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections for real-time updates."""

    MAX_CONNECTIONS_PER_IP: int = 5
    MAX_CONNECTIONS_PER_USER: int = 3
    MAX_TOTAL_CONNECTIONS: int = 500

    def __init__(self):
        # Map of user_id -> set of websocket connections
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        # Broadcast connections (for admins)
        self.broadcast_connections: Set[WebSocket] = set()
        # Track connections per IP for DoS prevention
        self._ip_connections: Dict[str, int] = {}

    def _total_count(self) -> int:
        count = len(self.broadcast_connections)
        for conns in self.active_connections.values():
            count += len(conns)
        return count

    async def connect(self, websocket: WebSocket, user_id: str | None = None):
        # Enforce global connection cap
        if self._total_count() >= self.MAX_TOTAL_CONNECTIONS:
            await websocket.close(code=1013)  # Try Again Later
            return

        # Enforce per-IP limit
        client_ip = websocket.client.host if websocket.client else "unknown"
        ip_count = self._ip_connections.get(client_ip, 0)
        if ip_count >= self.MAX_CONNECTIONS_PER_IP:
            await websocket.close(code=1008)  # Policy Violation
            return

        # Enforce per-user limit
        if user_id and user_id in self.active_connections:
            if len(self.active_connections[user_id]) >= self.MAX_CONNECTIONS_PER_USER:
                await websocket.close(code=1008)
                return

        # Only accept if not already accepted (WS auth flow accepts before calling connect)
        if websocket.client_state.name != "CONNECTED":
            await websocket.accept()
        self._ip_connections[client_ip] = ip_count + 1

        if user_id:
            if user_id not in self.active_connections:
                self.active_connections[user_id] = set()
            self.active_connections[user_id].add(websocket)
        else:
            self.broadcast_connections.add(websocket)

        ACTIVE_WEBSOCKETS.set(self._total_count())

    def disconnect(self, websocket: WebSocket, user_id: str | None = None):
        # Decrement IP counter
        client_ip = websocket.client.host if websocket.client else "unknown"
        if client_ip in self._ip_connections:
            self._ip_connections[client_ip] = max(0, self._ip_connections[client_ip] - 1)
            if self._ip_connections[client_ip] == 0:
                del self._ip_connections[client_ip]

        if user_id and user_id in self.active_connections:
            self.active_connections[user_id].discard(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
        else:
            self.broadcast_connections.discard(websocket)

        ACTIVE_WEBSOCKETS.set(self._total_count())

    async def send_personal(self, message: dict, user_id: str):
        """Send message to specific user's connections."""
        if user_id in self.active_connections:
            dead_connections = set()
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_json(message)
                except Exception:  # Intentionally broad: any send failure means dead connection
                    dead_connections.add(connection)
            # Clean up dead connections
            self.active_connections[user_id] -= dead_connections

    async def broadcast(self, message: dict):
        """Broadcast message to all connections."""
        dead_connections = set()
        for connection in self.broadcast_connections:
            try:
                await connection.send_json(message)
            except Exception:  # Intentionally broad: any send failure means dead connection
                dead_connections.add(connection)
        self.broadcast_connections -= dead_connections

    async def _resolve_discord_id(self, user_id: str | None) -> str | None:
        """Resolve a user identifier to discord_id for WebSocket delivery.

        Accepts either a discord_id (numeric string) or an internal UUID.
        If the ID looks like a UUID, queries the DB for the discord_id.
        Returns None if the user cannot be resolved.
        """
        if not user_id:
            return None
        # discord_ids are numeric strings (snowflakes), UUIDs contain hyphens
        if "-" not in user_id and user_id.isdigit():
            return user_id  # Already a discord_id
        # Looks like a UUID — resolve from DB
        try:
            from app.database import async_session
            from app.models.user import User
            from sqlalchemy import select
            async with async_session() as session:
                result = await session.execute(
                    select(User.discord_id).where(User.id == user_id)
                )
                discord_id = result.scalar_one_or_none()
                return discord_id
        except Exception:
            return None

    async def notify_order_update(self, order_data: dict, customer_id: str | None = None, booster_id: str | None = None):
        """Notify relevant users about order update.

        Accepts both discord_id and internal UUID for customer_id/booster_id.
        UUIDs are automatically resolved to discord_ids for personal delivery.
        Also broadcasts to all connections (admins, companion app).
        """
        message = {
            "type": "order_update",
            "data": order_data
        }

        # Resolve IDs and notify customer
        resolved_customer = await self._resolve_discord_id(customer_id)
        if resolved_customer:
            await self.send_personal(message, resolved_customer)

        # Notify booster if assigned
        resolved_booster = await self._resolve_discord_id(booster_id)
        if resolved_booster:
            await self.send_personal(message, resolved_booster)

        # Broadcast to all connections (admins, companion app)
        await self.broadcast(message)

    async def notify_step_update(self, order_data: dict, customer_id: str | None = None, booster_id: str | None = None):
        """Notify relevant users about boost step progress update."""
        message = {
            "type": "step_update",
            "data": order_data
        }
        resolved_customer = await self._resolve_discord_id(customer_id)
        if resolved_customer:
            await self.send_personal(message, resolved_customer)
        resolved_booster = await self._resolve_discord_id(booster_id)
        if resolved_booster:
            await self.send_personal(message, resolved_booster)
        # Broadcast to admins
        await self.broadcast(message)

    async def close_all(self) -> int:
        """Close all WebSocket connections gracefully during shutdown.

        Uses close code 1001 (Going Away) per WebSocket protocol spec.
        Returns the total count of connections that were tracked (closed or already disconnected).
        """
        count = 0
        for user_id, connections in self.active_connections.items():
            for ws in connections:
                count += 1
                try:
                    await ws.close(code=1001)
                except Exception:  # Intentionally broad: connection may already be dead during shutdown
                    pass
        self.active_connections.clear()

        for ws in self.broadcast_connections:
            count += 1
            try:
                await ws.close(code=1001)
            except Exception:  # Intentionally broad: connection may already be dead during shutdown
                pass
        self.broadcast_connections.clear()
        self._ip_connections.clear()

        return count

    async def notify_new_order(self, order_data: dict):
        """Broadcast new order to staff."""
        message = {
            "type": "new_order",
            "data": order_data
        }
        await self.broadcast(message)


# Global connection manager
manager = ConnectionManager()
