import asyncio
import logging
from fastapi import WebSocket
from typing import Dict, Iterable, Set

from app.config import get_settings
from app.metrics import ACTIVE_WEBSOCKETS
from app.middleware import RouteRateLimiter, counted_as

logger = logging.getLogger(__name__)

# Who a broadcast reaches unless the caller narrows it. Customers only get the
# messages addressed to them.
STAFF_ROLES = frozenset({"admin", "booster", "advertiser"})

# How many times each page of an address can come in a minute. One that comes back by itself after a restart waits longer each time, and tries
# seven times in the first minute (LONGEST_WAIT_MS in useWebSocket.ts). The rest is for whoever loads it again and again.
TIMES_A_MINUTE = 12


class ConnectionManager:
    """Manages WebSocket connections for real-time updates."""

    MAX_TOTAL_CONNECTIONS: int = 500  # of people who have said who they are
    MAX_UNKNOWN_CONNECTIONS: int = 100  # and apart, of the ones that have just opened

    def __init__(self):
        settings = get_settings()
        self.MAX_CONNECTIONS_PER_IP: int = settings.live_pages_per_address
        self.MAX_CONNECTIONS_PER_USER: int = settings.live_pages_per_person
        # The ones that each address has opened in the last minute, as every other limit counts them
        self.opened = RouteRateLimiter(requests_per_minute=TIMES_A_MINUTE * settings.live_pages_per_address)
        # How many were refused since the last line about them in the log, and what writes the next one
        self.refused = 0
        self.says_refused: asyncio.TimerHandle | None = None
        # Map of Discord id -> set of websocket connections
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        # Connections that have not said yet who they are. They have places of their
        # own, count for their address and receive nothing.
        self.broadcast_connections: Set[WebSocket] = set()
        # Roles of each authenticated connection: this is what a broadcast is addressed by.
        self._roles: Dict[WebSocket, frozenset[str]] = {}
        # What the token of each one says: its session can end while it is open.
        self.tokens: Dict[WebSocket, dict] = {}
        # The ones that are being closed: asyncio only keeps a weak reference to a task.
        self._closing: Set[asyncio.Task] = set()
        # Internal user id -> Discord id, for the users connected right now.
        self._discord_ids: Dict[str, str] = {}
        # Track connections per IP for DoS prevention
        self._ip_connections: Dict[str, int] = {}
        # The address that each open connection was counted at, the first one that opened first
        self._counted: Dict[WebSocket, str] = {}
        self._leaving: Set[asyncio.Task] = set()

    def _total_count(self) -> int:
        count = len(self.broadcast_connections)
        for conns in self.active_connections.values():
            count += len(conns)
        return count

    async def open(self, websocket: WebSocket) -> bool:
        """Count a connection that opens, before anybody accepts it or knows whose it is.

        False if its address has too many, or has opened too many in a minute:
        it is closed, and one that was not accepted never opens. Whoever opens
        one also calls `disconnect`. With no
        place left for the ones that nobody knows, the one that has waited
        longest leaves its own: a page says who it is as soon as it opens
        (`is_of_somebody`).
        """
        # Enforce per-IP limits, as the limits of the requests count it
        client_ip = counted_as(websocket)
        ip_count = self._ip_connections.get(client_ip, 0)
        if ip_count >= self.MAX_CONNECTIONS_PER_IP or self.opened.seconds_to_wait(client_ip):
            self._count_as_refused()
            await websocket.close(code=1008)  # Policy Violation
            return False

        self.opened.count(client_ip)
        self._ip_connections[client_ip] = ip_count + 1
        self._counted[websocket] = client_ip
        self.broadcast_connections.add(websocket)
        while len(self.broadcast_connections) > self.MAX_UNKNOWN_CONNECTIONS:
            oldest = next(one for one in self._counted if one in self.broadcast_connections)
            self.disconnect(oldest)
            # Whoever comes does not wait until the other one says goodbye
            leaves = asyncio.create_task(self._close_to_come_back(oldest))
            self._leaving.add(leaves)
            leaves.add_done_callback(self._leaving.discard)
        ACTIVE_WEBSOCKETS.set(self._total_count())
        return True

    def _count_as_refused(self) -> None:
        """The log does not have them one by one (logging_config.leave_out_refused): a minute after the first one, it says how many."""
        self.refused += 1
        if not self.says_refused:
            self.says_refused = asyncio.get_running_loop().call_later(60, self._say_how_many_were_refused)

    def _say_how_many_were_refused(self) -> None:
        logger.info("Live connections refused in a minute: %d. Their address has too many open, or has opened too many", self.refused)
        self.refused, self.says_refused = 0, None

    def is_of_somebody(self, websocket: WebSocket) -> bool:
        """A connection has brought a good token. It is not of nobody any more, so no other one takes its place while its account is looked
        for: after a restart all of them come at once. False if one has taken it already, and it is closed.
        """
        self.broadcast_connections.discard(websocket)
        return websocket in self._counted

    @staticmethod
    async def _close_to_come_back(websocket: WebSocket) -> None:
        try:
            await websocket.close(code=1013)  # Try Again Later
        except Exception:  # Intentionally broad: it can have gone already
            pass

    async def connect(
        self,
        websocket: WebSocket,
        user_id: str,
        roles: Iterable[str] = (),
        account_id=None,
        token: dict | None = None,
    ) -> bool:
        """Register a connection that has said whose it is. False if they have too many, and it is closed.

        `user_id` is the Discord id the token carries. `roles` decides which
        broadcasts the connection receives, and `account_id` (the internal user
        id) lets callers address the user by either identifier. `token` is what
        the token says, for whoever looks later if it has ended.
        """
        if websocket not in self._counted and not await self.open(websocket):
            return False

        # Enforce per-user limit
        if len(self.active_connections.get(user_id, ())) >= self.MAX_CONNECTIONS_PER_USER:
            await websocket.close(code=1008)
            return False

        # Enforce global connection cap
        if self._total_count() - len(self.broadcast_connections) >= self.MAX_TOTAL_CONNECTIONS:
            await websocket.close(code=1013)  # Try Again Later
            return False

        self.broadcast_connections.discard(websocket)
        self.active_connections.setdefault(user_id, set()).add(websocket)
        self._roles[websocket] = frozenset(roles)
        if token:
            self.tokens[websocket] = token
        if account_id:
            self._discord_ids[str(account_id)] = user_id
        return True

    def disconnect(self, websocket: WebSocket, user_id: str | None = None):
        # Decrement IP counter, once for each connection that was counted
        client_ip = self._counted.pop(websocket, None)
        if client_ip in self._ip_connections:
            self._ip_connections[client_ip] = max(0, self._ip_connections[client_ip] - 1)
            if self._ip_connections[client_ip] == 0:
                del self._ip_connections[client_ip]

        self._roles.pop(websocket, None)
        self.tokens.pop(websocket, None)
        self.broadcast_connections.discard(websocket)
        if user_id and user_id in self.active_connections:
            self.active_connections[user_id].discard(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
                for account_id in [a for a, d in self._discord_ids.items() if d == user_id]:
                    del self._discord_ids[account_id]

        ACTIVE_WEBSOCKETS.set(self._total_count())

    async def send_personal(self, message: dict, user_id) -> Set[WebSocket]:
        """Send a message to one user's connections.

        `user_id` may be the Discord id or the internal user id. Returns the
        connections reached; a user who is not connected is skipped.
        """
        key = str(user_id)
        if key not in self.active_connections:
            key = self._discord_ids.get(key)
        connections = self.active_connections.get(key) if key else None
        if not connections:
            return set()
        reached: Set[WebSocket] = set()
        # Sending yields, and a connect or disconnect may change the set meanwhile.
        for connection in list(connections):
            try:
                await connection.send_json(message)
                reached.add(connection)
            except Exception:  # Intentionally broad: any send failure means dead connection
                connections.discard(connection)
                self._roles.pop(connection, None)
        return reached

    async def broadcast(
        self,
        message: dict,
        audience: Iterable[str] = STAFF_ROLES,
        skip: Iterable[WebSocket] = (),
    ):
        """Send a message to every connected user that holds one of the `audience` roles.

        Messages carry identifiers, not order details: each client then asks the
        API for what it is allowed to see. `skip` leaves out connections that
        already got the message personally.
        """
        wanted = frozenset(audience)
        skipped = set(skip)
        for connection, roles in list(self._roles.items()):
            if connection in skipped or not roles & wanted:
                continue
            try:
                await connection.send_json(message)
            except Exception:  # Intentionally broad: any send failure means dead connection
                self._roles.pop(connection, None)

    async def _notify_parties(self, message: dict, *user_ids: str | None):
        """Send to the given users, then to the rest of the staff, once each."""
        reached: Set[WebSocket] = set()
        for user_id in user_ids:
            if user_id:
                reached |= await self.send_personal(message, user_id)
        await self.broadcast(message, skip=reached)

    async def notify_order_update(self, order_data: dict, customer_id: str | None = None, booster_id: str | None = None):
        """Tell the customer, the booster and the staff that an order changed.

        `customer_id` and `booster_id` may be Discord ids or internal user ids.
        """
        await self._notify_parties({"type": "order_update", "data": order_data}, customer_id, booster_id)

    async def notify_step_update(self, order_data: dict, customer_id: str | None = None, booster_id: str | None = None):
        """Tell the customer, the booster and the staff about boost step progress."""
        await self._notify_parties({"type": "step_update", "data": order_data}, customer_id, booster_id)

    def give_roles(self, discord_id: str, roles: Iterable[str]) -> None:
        """Their open pages hear what is of these roles from now on. They had the ones of when they opened."""
        for connection in self.active_connections.get(discord_id, ()):
            self._roles[connection] = frozenset(roles)

    def close_user(self, discord_id: str, code: int = 4001) -> None:
        """The open pages of somebody whose account is gone, or who is not signed in any more, hear nothing more. Their token does not open
        another one."""
        for connection in list(self.active_connections.get(discord_id, ())):
            self.close_page(connection, discord_id, code)

    def close_page(self, connection: WebSocket, discord_id: str, code: int = 4001) -> None:
        """It hears nothing from now on. Nobody waits until it is closed: one that does not answer, as on a computer that sleeps, takes many
        seconds."""
        self.disconnect(connection, discord_id)
        closing = asyncio.create_task(self._close(connection, code))
        self._closing.add(closing)
        closing.add_done_callback(self._closing.discard)

    async def _close(self, connection: WebSocket, code: int) -> None:
        try:
            await connection.close(code=code)
        except Exception:  # Intentionally broad: the page can have gone already
            pass

    async def close_all(self) -> int:
        """Close all WebSocket connections gracefully during shutdown.

        Uses close code 1001 (Going Away) per WebSocket protocol spec.
        Returns the total count of connections that were tracked (closed or already disconnected).
        """
        # Closing yields, and each page that goes takes itself out of these sets meanwhile.
        pages = [*self._counted]
        for ws in pages:
            try:
                await ws.close(code=1001)
            except Exception:  # Intentionally broad: connection may already be dead during shutdown
                pass
        self.active_connections.clear()
        self.broadcast_connections.clear()
        self._ip_connections.clear()
        self._counted.clear()
        self._roles.clear()
        self.tokens.clear()
        self._discord_ids.clear()

        return len(pages)

    async def notify_new_order(self, order_data: dict, audience: Iterable[str] = STAFF_ROLES):
        """Broadcast new order to staff."""
        message = {
            "type": "new_order",
            "data": order_data
        }
        await self.broadcast(message, audience=audience)


# Global connection manager
manager = ConnectionManager()
