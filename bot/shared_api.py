"""Shared API client consolidating all bot-to-backend HTTP methods.

Eliminates per-cog APIClient duplication. Each cog uses `self.api = bot.shared_api`
or domain-specific clients like `bot.applications_api`, `bot.advertiser_api`.

All methods delegate to the shared aiohttp session from BackendAPIClient.
"""

import asyncio
import json
import logging
from urllib.parse import urlencode

import aiohttp

from validation import as_text
from wording import percent

logger = logging.getLogger(__name__)


class SharedAPIClient:
    """Consolidated API client for all common bot endpoints."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    # ======================== Orders ========================

    # A command of an admin says who uses it. The API looks at their account on the web, and answers {"error": reason} if it
    # does not have the permission of that page. None if it fails.

    async def order_stats(self, admin_id: int) -> dict | None:
        """GET /bot/stats/orders"""
        return await self._ask("get", f"/bot/stats/orders?admin_discord_id={admin_id}")

    async def top_boosters(self, admin_id: int, limit: int = 5) -> list[dict] | None:
        """GET /bot/stats/boosters: who completed most orders, each one with their own share. None if it fails."""
        answer = await self._ask("get", f"/bot/stats/boosters?limit={limit}&admin_discord_id={admin_id}")
        return answer.get("boosters") if answer else None

    async def staff_orders(self, admin_id: int, status: str = None, limit: int = 50) -> dict | None:
        """GET /bot/orders for an admin: {"orders": [...]}, read in pages like list_orders."""
        orders = []
        while len(orders) < limit:
            size = min(200, limit - len(orders))
            page = await self._ask("get", "/bot/orders?" + urlencode({
                **({"status": status} if status else {}), "limit": size, "offset": len(orders), "admin_discord_id": admin_id,
            }))
            if not page or "error" in page:
                return page
            orders.extend(page["orders"])
            if len(page["orders"]) < size:
                break
        return {"orders": orders}

    async def change_order(self, order_number: str, changes: dict, admin_id: int) -> dict | None:
        """PATCH /bot/orders/{order_number} by an admin. What the bot does by itself goes in update_order."""
        return await self._ask("patch", f"/bot/orders/{order_number}?admin_discord_id={admin_id}", changes)

    async def check_permission(self, admin_id: int, permission: str) -> dict | None:
        """GET /bot/permission, for a command that asks the API for nothing else."""
        return await self._ask("get", "/bot/permission?" + urlencode({"permission": permission, "admin_discord_id": admin_id}))

    # ======================== Customers ========================

    async def get_profile(self, discord_id: int) -> dict | None:
        """GET /bot/users/{discord_id}/profile: the loyalty tier and the figures of the page of the customer."""
        return await self._ask("get", f"/bot/users/{discord_id}/profile")

    @staticmethod
    def _person(user) -> dict:
        """For the account that the API makes if they have none."""
        return {"discord_username": user.name, "discord_avatar": str(user.avatar.url) if user.avatar else None}

    async def get_referral(self, user) -> dict | None:
        """POST /bot/users/{discord_id}/referral: their code, and what it gives now."""
        return await self._ask("post", f"/bot/users/{user.id}/referral", self._person(user))

    async def use_friend_code(self, user, code: str) -> dict | None:
        """POST /bot/users/{discord_id}/referral/apply"""
        return await self._ask("post", f"/bot/users/{user.id}/referral/apply", {**self._person(user), "code": code})

    # ======================== Orders of the bot ========================

    async def list_orders(
        self,
        status: str = None,
        limit: int = None,
        customer_discord_id: str = None,
    ) -> list:
        """Fetch reports in pages within the API's 200-row limit."""
        filters = {}
        if status:
            filters["status"] = status
        if customer_discord_id is not None:
            if not customer_discord_id.strip():
                return []
            filters["customer_discord_id"] = customer_discord_id
        target = limit if limit is not None else 50
        orders = []
        while len(orders) < target:
            size = min(200, target - len(orders))
            params = {**filters, "limit": size, "offset": len(orders)}
            async with self._session.get("/bot/orders", params=params) as resp:
                resp.raise_for_status()
                page = (await resp.json())["orders"]
            orders.extend(page)
            if len(page) < size:
                break
        return orders

    async def newest_orders(self, status: str, limit: int) -> tuple[list[dict], int]:
        """The newest orders with this status, and how many there are with it."""
        async with self._session.get("/bot/orders", params={"status": status, "limit": limit}) as resp:
            resp.raise_for_status()
            page = await resp.json()
        return page["orders"], page["total"]

    async def get_order(self, order_number: str) -> dict | None:
        """GET /bot/orders/{order_number}"""
        try:
            async with self._session.get(f"/bot/orders/{order_number}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_order): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (get_order): %s", e)
            return None

    async def get_payment(self, order_number: str) -> dict | None:
        """GET /bot/orders/{order_number}/payment: what is left to pay, which character receives it and the code of the
        payment, which is only for the ticket where its customer pays. None if the API fails."""
        answer = await self._ask("get", f"/bot/orders/{order_number}/payment")
        return answer if answer and "error" not in answer else None

    async def submit_payment(self, order_number: str, discord_id: str, *, paid_advertiser: bool = False) -> dict | None:
        """POST /bot/orders/{order_number}/submit-payment: its customer says that they sent the gold. {"error": reason} if it is
        not theirs, or if there is nothing to send. `paid_advertiser`: to its advertiser, also if an admin collects it since then or
        it was cancelled. The advertiser says it too, that they have it."""
        return await self._ask("post", f"/bot/orders/{order_number}/submit-payment", {
            "discord_id": discord_id, **({"paid_advertiser": True} if paid_advertiser else {}),
        })

    async def get_hand_over(self, order_number: str, discord_id: str) -> dict | None:
        """GET /bot/orders/{order_number}/hand-over: what its advertiser does with its gold. For anybody else it is not found."""
        return await self._ask("get", f"/bot/orders/{order_number}/hand-over?discord_id={discord_id}")

    async def hand_over(self, order_number: str, discord_id: str) -> dict | None:
        """POST /bot/orders/{order_number}/handed-over: its advertiser says that an admin has the gold."""
        return await self._ask("post", f"/bot/orders/{order_number}/handed-over", {"discord_id": discord_id})

    async def gold_to_hand_over(self, discord_id: str) -> dict | None:
        """GET /bot/advertiser/orders/{discord_id}: only the ones whose gold they have, or have to collect. None if it fails."""
        return await self._ask("get", f"/bot/advertiser/orders/{discord_id}?to_do=true")

    async def get_gold(self, order_number: str, admin_id: int) -> dict | None:
        """GET /bot/orders/{order_number}/gold, for an admin who writes down its gold or gives it back: whose it is, with the code
        of the order."""
        return await self._ask("get", f"/bot/orders/{order_number}/gold?admin_discord_id={admin_id}")

    async def send_refund(self, order_number: str, amount: int, reissue: bool, admin_id: int) -> dict | None:
        """POST /bot/orders/{order_number}/refund/send: an admin returned the gold of a cancelled order in the game, or needs
        another code (`reissue`). The code is only in this answer."""
        return await self._ask("post", f"/bot/orders/{order_number}/refund/send?admin_discord_id={admin_id}", {
            "amount": amount, "reissue": reissue,
        })

    async def confirm_refund(self, number: str, discord_id: str, code: str) -> tuple[int, dict]:
        async with self._session.post(
            f"/bot/orders/{number}/refund/confirm",
            json={"discord_id": discord_id, "code": code},
        ) as resp:
            return resp.status, await resp.json()

    async def get_quote(
        self, discord_id: str, service_id: str, region: str, *, affiliate: bool = False, loyalty: bool = False,
    ) -> dict | None:
        """GET /bot/quote: the balance that this customer has now, and what is left to pay with the one they choose."""
        return await self._ask("get", "/bot/quote?" + urlencode({
            "customer_discord_id": discord_id, "service_id": service_id, "region": region,
            "use_affiliate_balance": str(affiliate).lower(), "use_loyalty_balance": str(loyalty).lower(),
        }))

    async def create_order(self, order_data: dict) -> dict | None:
        """POST /bot/orders. The customer wants to read why it was refused: trying again may not help."""
        try:
            async with self._session.post("/bot/orders", json=order_data) as resp:
                if resp.status != 200:
                    logger.error("API Error: %s - %s", resp.status, await resp.text())
                return await self._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (create_order): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (create_order): %s", e)
            return None

    async def update_order(self, order_number: str, update_data: dict) -> bool:
        """PATCH /bot/orders/{order_number} by the bot itself: the ticket of an order, and starting one that has its
        booster. The API takes nothing else without an admin (change_order)."""
        try:
            async with self._session.patch(
                f"/bot/orders/{order_number}", json=update_data
            ) as resp:
                return resp.status == 200
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (update_order): %s", e)
            return False
        except Exception as e:
            logger.error("API connection error (update_order): %s", e)
            return False

    @staticmethod
    async def _answer_or_reason(resp) -> dict | None:
        """What the API answers, {"error": reason} if it refuses, or None if it fails."""
        if resp.status == 200:
            return await resp.json()
        if resp.status in (400, 403, 404, 409, 413, 422):
            reason = (await resp.json()).get("detail", "Request failed")
            if isinstance(reason, dict):
                reason = reason.get("message")
            elif isinstance(reason, list):
                # One for each wrong field. Only our own rules are for people: the rest is a malformed request.
                reason = "\n".join(
                    field["msg"].removeprefix("Value error, ") for field in reason if field.get("type") == "value_error"
                )
            if isinstance(reason, str) and reason:
                return {"error": as_text(reason)}  # it can name somebody, or say again what was written
        return None

    async def assign_booster(self, order_number: str, discord_id: str, status: str, admin_id: int) -> dict | None:
        """An admin names the booster of an order."""
        return await self.change_order(order_number, {"booster_discord_id": discord_id, "status": status}, admin_id)

    async def no_ticket(self, order_number: str) -> dict | None:
        """POST /bot/orders/{order_number}/no-ticket: the one of its payment, or of its booster, could not be opened. The backend
        tells the admins, and the advertiser who booked an order that nobody can pay."""
        return await self._ask("post", f"/bot/orders/{order_number}/no-ticket")

    async def move_stage(self, order_number: str, discord_id: str, step: str) -> dict | None:
        """PATCH /bot/orders/{order_number}/tracking. The API decides if they move the stages of this order."""
        return await self._ask("patch", f"/bot/orders/{order_number}/tracking", {"step": step, "discord_id": discord_id})

    async def complete_order(self, order_number: str, discord_id: str) -> dict | None:
        """POST /bot/orders/{order_number}/complete, for its booster at the last stage. {"error": reason} if it is not."""
        return await self._ask("post", f"/bot/orders/{order_number}/complete", {"discord_id": discord_id})

    async def post_progress(
        self, order_number: str, discord_id: str, message: str, percent: int | None,
        picture: tuple[str, bytes] | None = None,
    ) -> dict | None:
        """POST /bot/orders/{order_number}/progress, or /progress/picture with the name and the bytes of a picture."""
        path = f"/bot/orders/{order_number}/progress"
        if not picture:
            return await self._ask("post", path, {
                "booster_discord_id": discord_id, "message": message, "progress_percent": percent,
            })
        form = aiohttp.FormData({"booster_discord_id": discord_id, "message": message})
        if percent is not None:
            form.add_field("progress_percent", str(percent))
        name, content = picture
        form.add_field("file", content, filename=name, content_type="application/octet-stream")
        return await self._ask("post", f"{path}/picture", form)

    async def ended_tickets(self, tickets: list[dict]) -> list[dict]:
        """POST /bot/tickets/ended: which of these open tickets are of an order that ended. None of them if it fails."""
        answer = await self._ask("post", "/bot/tickets/ended", {"tickets": tickets})
        return answer.get("tickets", []) if answer else []

    # ======================== Screenshots ========================

    async def screenshots_for_discord(self) -> dict | None:
        """GET /bot/screenshots: the new ones, and the messages of the ones that were deleted. None if it fails."""
        answer = await self._ask("get", "/bot/screenshots")
        return answer if answer and "error" not in answer else None

    async def read_file(self, link: str) -> bytes | None:
        """An uploaded file, with the link that the API signed for it. Empty if the file is gone.

        None if the API fails or the link has ended: ask for the list again. Whoever has the link opens the file, so
        no log gets it.
        """
        try:
            async with self._session.get(link) as resp:
                if resp.status == 200:
                    return await resp.read()
                logger.warning("The API answered %s for a file", resp.status)
                return b"" if resp.status == 404 else None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (read_file): %s", type(e).__name__)
            return None

    async def screenshot_shown(self, screenshot_id: str, channel_id: int | None, message_id: int | None) -> bool | None:
        """POST /bot/screenshots/{id}/message: where it is. False if somebody deleted it meanwhile, None if it fails."""
        answer = await self._ask("post", f"/bot/screenshots/{screenshot_id}/message", {
            "channel_id": channel_id and str(channel_id), "message_id": message_id and str(message_id),
        })
        return None if answer is None else "error" not in answer

    async def screenshot_message_deleted(self, screenshot_id: str) -> None:
        """DELETE /bot/screenshots/{id}/message"""
        await self._ask("delete", f"/bot/screenshots/{screenshot_id}/message")

    async def mark_cancellation_dm_sent(self, order_id: str) -> bool:
        """POST /bot/orders/{order_id}/mark-cancellation-dm-sent"""
        try:
            async with self._session.post(
                f"/bot/orders/{order_id}/mark-cancellation-dm-sent"
            ) as resp:
                return resp.status == 200
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (mark_cancellation_dm_sent): %s", e)
            return False
        except Exception as e:
            logger.error("API connection error (mark_cancellation_dm_sent): %s", e)
            return False

    # ======================== Games & Services ========================

    async def fetch_games(self) -> list:
        """GET /games"""
        try:
            async with self._session.get("/games") as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (fetch_games): %s", e)
            return []
        except Exception as e:
            logger.error("API connection error (fetch_games): %s", e)
            return []

    async def fetch_services(self, game_id: str = None, category: str = None, customer_discord_id: str = None) -> list:
        """GET /bot/services: what is sold now, at the price of an order made now.

        customer_discord_id is for what only this customer reads: it adds what they pay with their loyalty discount.
        """
        try:
            params = {}
            if category:
                params["category"] = category
            if game_id:
                params["game_id"] = game_id
            if customer_discord_id:
                params["customer_discord_id"] = customer_discord_id
            async with self._session.get("/bot/services", params=params) as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (fetch_services): %s", e)
            return []
        except Exception as e:
            logger.error("API connection error (fetch_services): %s", e)
            return []

    async def fetch_categories(self, game_id: str | None = None) -> list[dict] | None:
        """GET /services/categories: the ones of the web, each with its name, its icon and its slug. None if the API fails."""
        answer = await self._ask("get", "/services/categories" + (f"?{urlencode({'game_id': game_id})}" if game_id else ""))
        return answer if isinstance(answer, list) else None

    async def get_raid_runs(self) -> list[dict] | None:
        """GET /bot/raids: the runs that come (`is_listed`), and the ones whose message does not say yet how they ended. None if it fails."""
        answer = await self._ask("get", "/bot/raids")
        return answer if isinstance(answer, list) else None

    async def save_raid_message(self, number: int, message_id: str | None) -> dict | None:
        """PUT /bot/raids/{number}/message: where the message of a run is, or None when it needs no more changes."""
        return await self._ask("put", f"/bot/raids/{number}/message", {"message_id": message_id})

    async def save_run_channel(self, number: int, channel_id: str | None, pinned_id: str | None) -> dict | None:
        """PUT /bot/raids/{number}/channel: its private channel and the message that is pinned there, or None when it was deleted."""
        return await self._ask("put", f"/bot/raids/{number}/channel", {"channel_id": channel_id, "pinned_id": pinned_id})

    async def run_has_no_channel(self, number: int) -> dict | None:
        """POST /bot/raids/{number}/no-channel: Discord did not let the bot open it, and the admins hear it."""
        return await self._ask("post", f"/bot/raids/{number}/no-channel")

    async def get_classes(self) -> list[dict] | None:
        """GET /config/classes: the classes of the game, with their specializations. None if it fails."""
        answer = await self._ask("get", "/config/classes")
        return answer if isinstance(answer, list) else None

    # Who boosts in a run. Each one answers with the run as whoever presses can read it (GET .../crew), {"error": reason} or None.

    async def get_run_crew(self, number: int, discord_id: int) -> dict | None:
        return await self._ask("get", f"/bot/raids/{number}/crew?discord_id={discord_id}")

    async def sign_up_for_run(self, number: int, discord_id: int, written: dict) -> dict | None:
        return await self._ask("put", f"/bot/raids/{number}/signup?discord_id={discord_id}", written)

    async def withdraw_from_run(self, number: int, discord_id: int) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/withdraw?discord_id={discord_id}")

    async def accept_booster(self, number: int, booster_id: str, discord_id: int, instead_of: str | None = None) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/boosters/{booster_id}/accept?discord_id={discord_id}", {"instead_of": instead_of})

    async def decline_booster(self, number: int, booster_id: str, discord_id: int) -> dict | None:
        """Also to take somebody out who was in."""
        return await self._ask("post", f"/bot/raids/{number}/boosters/{booster_id}/decline?discord_id={discord_id}")

    async def change_run_spec(self, number: int, booster_id: str, discord_id: int, spec: str) -> dict | None:
        return await self._ask("put", f"/bot/raids/{number}/boosters/{booster_id}/spec?discord_id={discord_id}", {"spec": spec})

    async def get_seat(self, number: int, discord_id: int) -> dict | None:
        """GET /bot/raids/{number}/seat: the run for whoever wants a seat in it, or has one."""
        return await self._ask("get", f"/bot/raids/{number}/seat?discord_id={discord_id}")

    async def get_seat_price(self, number: int, discord_id: int, choice: dict) -> dict | None:
        """POST /bot/raids/{number}/seat/price: what it costs them now. It takes nothing."""
        return await self._ask("post", f"/bot/raids/{number}/seat/price?discord_id={discord_id}", choice)

    async def buy_seat(self, number: int, user, order: dict) -> dict | None:
        """POST /bot/raids/{number}/seat. None if no answer came: the order may exist, and asking again with its id gives it."""
        return await self._ask("post", f"/bot/raids/{number}/seat?discord_id={user.id}", {**order, **self._person(user)})

    async def cancel_seat(self, number: int, discord_id: int) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/seat/cancel?discord_id={discord_id}")

    async def cannot_come_to_run(self, number: int, discord_id: int) -> dict | None:
        """POST /bot/raids/{number}/seat/absent: it is too late to cancel, and nothing is given back."""
        return await self._ask("post", f"/bot/raids/{number}/seat/absent?discord_id={discord_id}")

    async def set_run_seats(self, number: int, discord_id: int, changes: dict) -> dict | None:
        """An admin of the orders. `changes` has the version of the run that they read, as in the two that follow."""
        return await self._ask("post", f"/bot/raids/{number}/seats?discord_id={discord_id}", changes)

    async def move_run(self, number: int, discord_id: int, changes: dict) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/move?discord_id={discord_id}", changes)

    async def start_run(self, number: int, discord_id: int, sent: dict) -> dict | None:
        """POST /bot/raids/{number}/start: who has not come, and how many payments that nobody checked they read of."""
        return await self._ask("post", f"/bot/raids/{number}/start?discord_id={discord_id}", sent)

    async def report_run(self, number: int, discord_id: int, report: dict) -> dict | None:
        """PUT /bot/raids/{number}/report: how the whole run went. It can be sent again until it is closed."""
        return await self._ask("put", f"/bot/raids/{number}/report?discord_id={discord_id}", report)

    async def report_is_wrong(self, number: int, discord_id: int, objection: str) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/wrong?discord_id={discord_id}", {"objection": objection})

    async def seat_report_is_wrong(self, number: int, discord_id: int, objection: str) -> dict | None:
        """The same for a customer."""
        return await self._ask("post", f"/bot/raids/{number}/seat/wrong?discord_id={discord_id}", {"objection": objection})

    async def read_closing(self, number: int, discord_id: int, returns: list[dict]) -> dict | None:
        """POST /bot/raids/{number}/closing: what closing it does with these amounts. It saves nothing."""
        return await self._ask("post", f"/bot/raids/{number}/closing?discord_id={discord_id}", {"returns": returns})

    async def close_run(self, number: int, discord_id: int, sent: dict) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/close?discord_id={discord_id}", sent)

    async def cancel_run(self, number: int, discord_id: int, version: int) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/cancel?discord_id={discord_id}", {"version": version})

    async def choose_run_leader(self, number: int, discord_id: int, choice: dict) -> dict | None:
        return await self._ask("post", f"/bot/raids/{number}/leader?discord_id={discord_id}", choice)

    # The private messages that the bot did not hear, or could not send

    async def get_unsaid_notices(self) -> list[dict] | None:
        """GET /bot/notices: each one as the webhook brings it. None if it fails."""
        answer = await self._ask("get", "/bot/notices")
        return answer if isinstance(answer, list) else None

    async def notice_said(self, notice_id: str) -> dict | None:
        return await self._ask("post", f"/bot/notices/{notice_id}/said")

    async def _get_config(self, **limits) -> dict:
        """GET /config: the settings that the web shows too. Empty if the API does not say them."""
        try:
            async with self._session.get("/config", **limits) as resp:
                return await resp.json() if resp.status == 200 else {}
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_config): %s", e)
            return {}
        except Exception as e:
            logger.error("API connection error (get_config): %s", e)
            return {}

    async def get_schedule_max_days(self) -> int | None:
        """How many days ahead an order can be asked for. None if the API does not say."""
        return (await self._get_config()).get("schedule_max_days")

    async def get_advertiser_rates(self) -> str:
        """What an advertiser earns in each tier: "Bronze 15%, Silver 20%...". Empty if the API does not say it soon.

        Discord waits three seconds for the first answer to a command, and no message needs the rates to be sent.
        """
        rates = (await self._get_config(timeout=aiohttp.ClientTimeout(total=1.5))).get("advertiser_rates", [])
        return ", ".join(f"{as_text(tier['name'])} {tier['rate_display']}" for tier in rates)

    async def get_booster_rate(self) -> str:
        """What the boosters of an order earn of its price: "65%". Empty if the API does not say it."""
        rate = (await self._get_config()).get("booster_earnings_rate")
        return percent(rate * 100) if rate else ""

    async def get_friend_reward(self) -> str | None:
        """What the code of a friend gives now, in the words of the API. None while it is off, or if the API does not say."""
        return (await self._get_config()).get("friend_reward")

    # ======================== Boosters ========================

    async def toggle_booster_availability(self, discord_id: str) -> dict | None:
        """POST /bot/boosters/{discord_id}/toggle-availability"""
        try:
            async with self._session.post(
                f"/bot/boosters/{discord_id}/toggle-availability"
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (toggle_booster_availability): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (toggle_booster_availability): %s", e)
            return None

    async def get_specialties(self, discord_id: int) -> dict | None:
        """GET /bot/boosters/{discord_id}/specialties: what they say that they boost, or None if nobody has asked them yet."""
        return await self._ask("get", f"/bot/boosters/{discord_id}/specialties")

    async def say_specialties(self, discord_id: int, specialties: list[str]) -> dict | None:
        """PUT /bot/boosters/{discord_id}/specialties: all that they boost, or none if they do not say it."""
        return await self._ask("put", f"/bot/boosters/{discord_id}/specialties", {"specialties": specialties})

    async def get_booster_info(self, discord_id: str) -> dict | None:
        """GET /bot/boosters/{discord_id}"""
        try:
            async with self._session.get(f"/bot/boosters/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_booster_info): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (get_booster_info): %s", e)
            return None

    async def get_booster_orders(self, discord_id: str, status: str = None) -> list:
        """GET /bot/boosters/{discord_id}/orders"""
        try:
            params = {}
            if status:
                params["status"] = status
            async with self._session.get(
                f"/bot/boosters/{discord_id}/orders", params=params
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data if isinstance(data, list) else data.get("orders", [])
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_booster_orders): %s", e)
            return []
        except Exception as e:
            logger.error("API connection error (get_booster_orders): %s", e)
            return []

    # ======================== Transactions ========================

    async def create_transaction(self, data: dict) -> dict | None:
        """POST /bot/transactions. The admin wants to read why it was refused."""
        try:
            async with self._session.post("/bot/transactions", json=data) as resp:
                if resp.status != 200:
                    logger.error("Transaction API Error: %s", await resp.text())
                return await self._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (create_transaction): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (create_transaction): %s", e)
            return None

    async def get_transactions(self, order_number: str, admin_id: int) -> dict | None:
        """GET /bot/transactions/{order_number}, for an admin."""
        return await self._ask("get", f"/bot/transactions/{order_number}?admin_discord_id={admin_id}")

    # ======================== Payments ========================

    async def confirm_booster_payment(self, discord_id: str, payment_code: str) -> dict | None:
        """POST /booster-payments/bot/confirm. {"success": False, "error": reason} if it cannot be confirmed, and why,
        and None if the API fails: that says nothing about the code."""
        try:
            async with self._session.post(
                "/booster-payments/bot/confirm",
                params={"discord_id": discord_id, "payment_code": payment_code},
            ) as resp:
                return await self._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (confirm_booster_payment): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (confirm_booster_payment): %s", e)
            return None

    async def flag_payout(self, discord_id: str, payment_code: str, reason: str) -> dict | None:
        """POST /booster-payments/bot/flag: the amount is wrong. {"error": reason} if the API refuses it."""
        return await self._ask("post", "/booster-payments/bot/flag", {
            "discord_id": discord_id, "payment_code": payment_code, "reason": reason,
        })

    async def get_pending_payments(self, discord_id: str) -> list[dict] | None:
        """GET /booster-payments/bot/pending/{discord_id}: the payouts that wait for this booster, with their codes,
        which only they read. None if the API fails: it is not that there are none."""
        answer = await self._ask("get", f"/booster-payments/bot/pending/{discord_id}")
        return answer.get("pending") if answer else None

    async def get_payout(self, discord_id: str, payment_id: str) -> dict | None:
        """One of them. {} if it does not wait any more, None if the API fails."""
        pending = await self.get_pending_payments(discord_id)
        if pending is None:
            return None
        return next((payment for payment in pending if payment["id"] == payment_id), {})

    async def payouts_to_send(self, order_numbers: list[str], admin_discord_id: str) -> dict | None:
        """GET /booster-payments/bot/to-send: which payouts these orders need, which ones this admin has open already, and what is
        left out and why. The API decides if they manage payments."""
        asked = [*(("orders", number) for number in order_numbers), ("admin_discord_id", admin_discord_id)]
        return await self._ask("get", f"/booster-payments/bot/to-send?{urlencode(asked)}")

    async def open_payouts(self, seen: dict, admin_id: int) -> dict | None:
        """POST /booster-payments/bot/open: what payouts_to_send gave, and the admin said yes to. The list for the addon."""
        return await self._ask("post", f"/booster-payments/bot/open?admin_discord_id={admin_id}", {
            "items": [{name: one[name] for name in ("booster_id", "amount", "order_ids")} for one in seen["to_open"]],
            "open_already": [one["payment_id"] for one in seen["open_already"]],
        })

    # ======================== The addon of the game ========================

    async def hand_overs_by_mail(self, discord_id: str, order_number: str | None = None) -> dict | None:
        """GET /bot/addon/hand-overs: the gold that an advertiser has to hand over, as a list for the addon."""
        which = {"discord_id": discord_id, **({"order": order_number} if order_number else {})}
        return await self._ask("get", f"/bot/addon/hand-overs?{urlencode(which)}")

    async def gold_sent(self, discord_id: str, code: str) -> dict | None:
        """POST /bot/addon/sent: the code that the addon gave once it sent the mails."""
        return await self._ask("post", "/bot/addon/sent", {"discord_id": discord_id, "code": code})

    async def what_arrived(self, code: str, admin_id: int) -> dict | None:
        """POST /bot/addon/arrived: what the addon of an admin saw in their mailbox, and what each mail would do. It writes nothing."""
        return await self._ask("post", f"/bot/addon/arrived?admin_discord_id={admin_id}", {"code": code})

    async def write_arrived(self, character: str, mails: list[dict], admin_id: int) -> dict | None:
        """POST /bot/addon/arrived/write: the ones that the admin chose."""
        return await self._ask("post", f"/bot/addon/arrived/write?admin_discord_id={admin_id}", {"character": character, "mails": mails})

    # ======================== Rolls ========================

    async def start_roll(self, order_number: str, duration_minutes: int = 5) -> dict | None:
        """POST /bot/orders/{order_number}/start-roll"""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/start-roll",
                json={"roll_duration_minutes": duration_minutes},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (start_roll): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (start_roll): %s", e)
            return None

    async def roll_on_order(
        self, order_number: str, discord_id: str, role: str
    ) -> dict | None:
        """POST /bot/orders/{order_number}/roll. The booster wants to read why it was refused."""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/roll", json={"discord_id": discord_id, "role": role}
            ) as resp:
                return await self._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (roll_on_order): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (roll_on_order): %s", e)
            return None

    async def get_order_rolls(self, order_number: str) -> dict | None:
        """GET /bot/orders/{order_number}/rolls"""
        try:
            async with self._session.get(
                f"/bot/orders/{order_number}/rolls"
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_order_rolls): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (get_order_rolls): %s", e)
            return None

    async def _answer_assignment(self, order_number: str, discord_id: str, answer: str) -> dict | None:
        """POST /bot/orders/{order_number}/assignment/{accept|decline}"""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/assignment/{answer}", json={"discord_id": discord_id}
            ) as resp:
                return await self._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (%s assignment): %s", answer, e)
            return None
        except Exception as e:
            logger.error("API connection error (%s assignment): %s", answer, e)
            return None

    async def accept_assignment(self, order_number: str, discord_id: str) -> dict | None:
        """The winner of a solo roll accepts the order."""
        return await self._answer_assignment(order_number, discord_id, "accept")

    async def decline_assignment(self, order_number: str, discord_id: str) -> dict | None:
        """The winner of a solo roll declines the order."""
        return await self._answer_assignment(order_number, discord_id, "decline")

    # ======================== Assembly (Multi-Booster) ========================

    async def _ask(self, method: str, path: str, body: dict | aiohttp.FormData | None = None) -> dict | None:
        """One request: the answer, {"error": reason} if the API refuses, or None if it fails."""
        try:
            sent = {"data": body} if isinstance(body, aiohttp.FormData) else {"json": body}
            async with getattr(self._session, method)(path, **sent) as resp:
                if resp.status != 200:
                    logger.warning("%s %s answered %s: %s", method.upper(), path, resp.status, await resp.text())
                return await self._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (%s): %s", path, e)
            return None
        except Exception as e:
            logger.error("API connection error (%s): %s", path, e)
            return None

    async def invite_boosters(
        self, order_number: str, booster_discord_ids: list[str], invited_by: str, roles: dict[str, str] | None = None,
    ) -> dict | None:
        """POST /bot/orders/{order_number}/invite. The API decides if `invited_by` builds this team."""
        body = {"booster_discord_ids": booster_discord_ids, "invited_by_discord_id": invited_by}
        if roles:
            body["roles"] = roles
        return await self._ask("post", f"/bot/orders/{order_number}/invite", body)

    async def remove_booster(self, order_number: str, booster_discord_id: str, removed_by: str) -> dict | None:
        """POST /bot/orders/{order_number}/remove: somebody of the team, or an invitation."""
        return await self._ask("post", f"/bot/orders/{order_number}/remove", {
            "booster_discord_id": booster_discord_id, "removed_by_discord_id": removed_by,
        })

    async def change_leader(
        self, order_number: str, booster_discord_id: str, role: str | None, changed_by: str,
    ) -> dict | None:
        """POST /bot/orders/{order_number}/leader. The API decides if `changed_by` can, and who can lead."""
        return await self._ask("post", f"/bot/orders/{order_number}/leader", {
            "booster_discord_id": booster_discord_id, "role": role, "changed_by_discord_id": changed_by,
        })

    async def accept_invitation(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/accept/{order_booster_id}"""
        return await self._ask("post", f"/bot/assembly/accept/{order_booster_id}")

    async def decline_invitation(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/decline/{order_booster_id}"""
        return await self._ask("post", f"/bot/assembly/decline/{order_booster_id}")

    async def report_delivery(self, order_booster_id: str, result: str) -> bool:
        """POST /bot/assembly/delivery/{order_booster_id}: how the private message of an invitation ended."""
        answer = await self._ask("post", f"/bot/assembly/delivery/{order_booster_id}", {"result": result})
        return bool(answer) and "error" not in answer

    async def expiry_told(self, order_booster_id: str) -> None:
        """POST /bot/assembly/expiry-told/{order_booster_id}: the leader knows that its time ran out."""
        await self._ask("post", f"/bot/assembly/expiry-told/{order_booster_id}")

    async def get_teams(self) -> list[dict] | None:
        """GET /bot/assembly/teams: every team that is being built or playing. None if the API does not answer."""
        answer = await self._ask("get", "/bot/assembly/teams")
        return answer.get("teams") if answer else None

    async def leave_group(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/leave/{order_booster_id}"""
        return await self._ask("post", f"/bot/assembly/leave/{order_booster_id}")

    async def start_order(self, order_number: str, lead_discord_id: str) -> dict | None:
        """POST /bot/orders/{order_number}/start. The API decides if they lead this team."""
        return await self._ask("post", f"/bot/orders/{order_number}/start", {"lead_discord_id": lead_discord_id})

    async def find_group(self, order_number: str) -> dict | None:
        """GET /bot/orders/{order_number}/group. {"error": reason} if no order has this number, or None if the API fails."""
        return await self._ask("get", f"/bot/orders/{order_number}/group")

    async def get_group(self, order_number: str) -> dict | None:
        """find_group, for an order that exists: None if it could not be read."""
        answer = await self.find_group(order_number)
        return answer if answer and "error" not in answer else None

    async def get_timed_out(self) -> dict | None:
        """GET /bot/assembly/timed-out"""
        try:
            async with self._session.get("/bot/assembly/timed-out") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_timed_out): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (get_timed_out): %s", e)
            return None

    async def mark_timeout_notified(self, order_id: str) -> dict | None:
        """POST /bot/assembly/timeout-notify/{order_id}"""
        try:
            async with self._session.post(f"/bot/assembly/timeout-notify/{order_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                logger.warning("mark_timeout_notified returned %d for order %s", resp.status, order_id)
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (mark_timeout_notified): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (mark_timeout_notified): %s", e)
            return None

    # ======================== Advertiser ========================

    async def get_advertiser_orders(self, discord_id: str) -> list:
        """GET /bot/advertiser/orders/{discord_id}"""
        try:
            async with self._session.get(f"/bot/advertiser/orders/{discord_id}") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("orders", [])
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_advertiser_orders): %s", e)
            return []
        except Exception as e:
            logger.error("API connection error (get_advertiser_orders): %s", e)
            return []

    async def get_advertiser_earnings(self, discord_id: str) -> dict | None:
        """GET /bot/advertiser/earnings/{discord_id}"""
        try:
            async with self._session.get(f"/bot/advertiser/earnings/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (get_advertiser_earnings): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error (get_advertiser_earnings): %s", e)
            return None


class ApplicationsAPIClient:
    """API client for booster and advertiser application endpoints."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def submit_booster_application(self, data: dict) -> tuple[dict | None, str | None]:
        """POST /bot/booster-applications — returns (result, error_message)."""
        return await self._submit("/bot/booster-applications", data)

    async def submit_advertiser_application(self, data: dict) -> tuple[dict | None, str | None]:
        """POST /bot/advertiser-applications — returns (result, error_message)."""
        return await self._submit("/bot/advertiser-applications", data)

    async def _submit(self, path: str, data: dict) -> tuple[dict | None, str | None]:
        try:
            async with self._session.post(path, json=data) as resp:
                if resp.status == 200:
                    return await resp.json(), None
                else:
                    error_text = await resp.text()
                    logger.error("Application API Error: %s - %s", resp.status, error_text)
                    try:
                        error_data = json.loads(error_text)
                        if "detail" in error_data:
                            if isinstance(error_data["detail"], list):
                                errors = [e.get("msg", str(e)) for e in error_data["detail"]]
                                return None, as_text("\n".join(errors))
                            else:
                                return None, as_text(error_data["detail"])
                    except Exception:
                        pass
                    return None, "Failed to submit application"
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error: %s", e)
            return None, "An error occurred. Please try again or contact an admin."
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None, "An error occurred. Please try again or contact an admin."

    async def check_booster_status(self, discord_id: str) -> dict | None:
        """GET /bot/booster-applications/check/{discord_id}"""
        return await self._check(f"/bot/booster-applications/check/{discord_id}")

    async def check_advertiser_status(self, discord_id: str) -> dict | None:
        """GET /bot/advertiser-applications/check/{discord_id}"""
        return await self._check(f"/bot/advertiser-applications/check/{discord_id}")

    async def _check(self, path: str) -> dict | None:
        try:
            async with self._session.get(path) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (check): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def list_applications(self, admin_id: int, status: str = None) -> dict | None:
        """GET /bot/applications, for an admin: {"boosters": {"total", "applications"}, "advertisers": ...}, the newest ones of each.
        {"error": reason} if they cannot see them, None if the API fails."""
        params = {"admin_discord_id": str(admin_id), **({"status": status} if status else {})}
        try:
            async with self._session.get("/bot/applications", params=params) as resp:
                return await SharedAPIClient._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (list_applications): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def review_booster_application(
        self, app_id: str, approved: bool, admin_discord_id: str, admin_notes: str = None
    ) -> dict | None:
        """PATCH /bot/booster-applications/{app_id}/review"""
        return await self._review(f"/bot/booster-applications/{app_id}/review", approved, admin_discord_id, admin_notes)

    async def review_advertiser_application(
        self, app_id: str, approved: bool, admin_discord_id: str, admin_notes: str = None
    ) -> dict | None:
        """PATCH /bot/advertiser-applications/{app_id}/review"""
        return await self._review(f"/bot/advertiser-applications/{app_id}/review", approved, admin_discord_id, admin_notes)

    async def _review(self, path: str, approved: bool, admin_discord_id: str, admin_notes: str = None) -> dict | None:
        """{"error": reason} if the API refuses the answer: the admin has no permission, or somebody answered before."""
        try:
            data = {"approved": approved}
            if admin_notes:
                data["admin_notes"] = admin_notes
            async with self._session.patch(
                path, json=data, params={"admin_discord_id": admin_discord_id}
            ) as resp:
                return await SharedAPIClient._answer_or_reason(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (review): %s", e)
            return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    @staticmethod
    def _path(advertiser: bool) -> str:
        return f"/bot/{'advertiser' if advertiser else 'booster'}-applications"

    async def applications_without_message(self, advertiser: bool) -> list[dict] | None:
        """GET /bot/{kind}-applications/waiting: the ones that the staff has to answer and has not seen in Discord. None if the API
        fails."""
        return await self._check(f"{self._path(advertiser)}/waiting")

    async def application_shown(self, advertiser: bool, app_id: str, message_id: str) -> str | None:
        """PATCH /bot/{kind}-applications/{app_id}/message: where the staff answers it. "saved", "answered" if somebody has done it
        meanwhile, or "unknown" if there is no such application. None: the API fails, and has to be told again."""
        try:
            async with self._session.patch(
                f"{self._path(advertiser)}/{app_id}/message", json={"discord_message_id": message_id},
            ) as resp:
                if answer := {200: "saved", 404: "unknown", 409: "answered"}.get(resp.status):
                    return answer
                logger.error("Message of application %s: the API answered %s", app_id, resp.status)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (message of an application): %s", e)
        return None
