import logging
from fastapi import WebSocket, WebSocketDisconnect
from typing import Dict, Set
import json

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections for real-time updates."""

    def __init__(self):
        # Map of user_id -> set of websocket connections
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        # Broadcast connections (for admins)
        self.broadcast_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket, user_id: str | None = None):
        await websocket.accept()
        if user_id:
            if user_id not in self.active_connections:
                self.active_connections[user_id] = set()
            self.active_connections[user_id].add(websocket)
        else:
            self.broadcast_connections.add(websocket)

    def disconnect(self, websocket: WebSocket, user_id: str | None = None):
        if user_id and user_id in self.active_connections:
            self.active_connections[user_id].discard(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
        else:
            self.broadcast_connections.discard(websocket)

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

    async def notify_order_update(self, order_data: dict, customer_id: str, booster_id: str | None = None):
        """Notify relevant users about order update."""
        message = {
            "type": "order_update",
            "data": order_data
        }

        # Notify customer
        await self.send_personal(message, customer_id)

        # Notify booster if assigned
        if booster_id:
            await self.send_personal(message, booster_id)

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
