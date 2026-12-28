import discord
import asyncio
import json
import logging

import aiohttp
from aiohttp import web

from cogs.orders import STATUS_COLORS, STATUS_ICONS, add_how_to_pay, add_payment_deadline
from config import Config
from ticket_access import kind_of_ticket, take_out
from views import FeedbackView, PayoutConfirmView, PayoutShowView, payout_embed, receipt_embed

logger = logging.getLogger(__name__)

_RETRY_MAX = 3
_RETRY_BACKOFF_BASE = 1  # seconds: 1, 2, 4


async def _api_call_with_retry(
    session,
    method: str,
    url: str,
    **kwargs,
):
    """Execute an aiohttp request with exponential-backoff retry on 5xx / connection errors.

    - Max ``_RETRY_MAX`` attempts (initial + retries).
    - Backoff: 1 s, 2 s, 4 s.
    - 4xx responses are returned immediately (no retry).
    - On exhaustion the last response is returned, or the last exception is raised.
    """
    last_exc: BaseException | None = None
    for attempt in range(_RETRY_MAX):
        try:
            resp = await getattr(session, method)(url, **kwargs)
            if resp.status < 500:
                return resp
            # 5xx — worth retrying
            logger.warning(
                "[Retry] %s %s returned %s (attempt %d/%d)",
                method.upper(), url, resp.status, attempt + 1, _RETRY_MAX,
            )
            # Release the response body so the connection can be reused
            await resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            logger.warning(
                "[Retry] %s %s connection error: %s (attempt %d/%d)",
                method.upper(), url, exc, attempt + 1, _RETRY_MAX,
            )
            last_exc = exc
            resp = None  # noqa: F841 — ensure resp is unset for final check

        if attempt < _RETRY_MAX - 1:
            delay = _RETRY_BACKOFF_BASE * (2 ** attempt)
            await asyncio.sleep(delay)

    # Exhausted retries
    if last_exc is not None:
        raise last_exc
    return resp  # type: ignore[possibly-undefined]  # last 5xx response


# Module-level bot reference — set via set_bot() from main.py
_bot = None


def set_bot(bot_instance):
    global _bot
    _bot = bot_instance


def _verify_api_key(api_key: str | None) -> bool:
    """Constant-time comparison of the webhook API key."""
    import secrets
    # compare_digest raises on any other text, and the rate limit asks here before it counts the request.
    if not api_key or not api_key.isascii() or not Config.BOT_API_KEY:
        return False
    return secrets.compare_digest(api_key, Config.BOT_API_KEY)


def _validate_discord_id(value: str | None) -> bool:
    """Return True if value is a valid Discord snowflake (numeric, <=20 chars)."""
    if not value:
        return False
    return value.isdigit() and len(value) <= 20


async def _send_private(discord_id: str, **message) -> bool:
    """A private message. False if it did not arrive: they have them closed, they are not there or Discord failed. The answer
    to the backend says it (`delivered`), and it is in its log."""
    try:
        user = await _bot.fetch_user(int(discord_id))
        await user.send(**message)
        return True
    except discord.Forbidden:
        logger.warning("[Webhook] Cannot DM %s - DMs disabled", discord_id)
    except discord.HTTPException as e:
        logger.error("[Webhook] Failed to DM %s: %s", discord_id, e)
    return False


def _ticket(channel_id: str | None) -> discord.TextChannel | None:
    guild = _bot.get_guild(Config.GUILD_ID) if channel_id and _validate_discord_id(channel_id) else None
    return guild.get_channel(int(channel_id)) if guild else None


def _cut(text: str | None, limit: int) -> str:
    """The text of a dispute, as much as fits: with more, Discord refuses the whole message. The rest is on the web."""
    text = text or ""
    more = f"\u2026\n[Read the rest on the website]({Config.FRONTEND_URL}/disputes)"
    return text if len(text) <= limit else text[:limit - len(more)] + more


# Webhook server for backend notifications
async def handle_order_complete(request):
    """Handle order completion webhook from backend."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        customer_discord_id = data.get("customer_discord_id")
        service_name = data.get("service_name")
        discord_channel_id = data.get("discord_channel_id")
        logger.info("[Webhook] Order completed: %s", order_number)

        # Send DM to customer with feedback button
        delivered = False
        if customer_discord_id:
            if not _validate_discord_id(customer_discord_id):
                logger.warning("[Webhook] Invalid customer_discord_id: %s", customer_discord_id)
                return web.json_response({"error": "Invalid customer_discord_id"}, status=400)
            embed = discord.Embed(
                title="\u2705 Order Completed!",
                description=f"Your order **{order_number}** has been completed successfully!",
                color=STATUS_COLORS["completed"]
            )
            embed.add_field(name="Service", value=service_name or "N/A", inline=True)
            embed.add_field(
                name="Thank You!",
                value="Thank you for using our boosting service. We hope you're satisfied with the results!",
                inline=False
            )
            rate = "rate the team. Your review counts for everybody in it" if data.get("team") else "rate your booster"
            embed.add_field(
                name="\u2b50 Leave Feedback",
                value=f"We'd love to hear about your experience! Click the button below to {rate}.",
                inline=False
            )
            embed.set_footer(text="Your feedback helps us improve!")
            delivered = await _send_private(customer_discord_id, embed=embed, view=FeedbackView(order_number))

        # Transition ticket to payout phase: remove customer, keep channel for booster + admin
        if discord_channel_id:
            for guild in _bot.guilds:
                channel = guild.get_channel(int(discord_channel_id))
                if channel:
                    try:
                        # Remove customer access (payout details are admin + booster only)
                        access = "Customer access has been removed."
                        if customer_discord_id and _validate_discord_id(customer_discord_id):
                            try:
                                await take_out(
                                    _bot, channel, customer_discord_id,
                                    reason="Order completed \u2014 customer access removed for payout phase",
                                )
                                logger.info("[Webhook] Removed customer %s from ticket %s", customer_discord_id, order_number)
                            except discord.HTTPException as e:
                                logger.error("[Webhook] Could not remove the customer from ticket %s: %s", order_number, e)
                                access = "\u26a0\ufe0f The customer can still read this ticket: an admin has to remove them."

                        # Post phase transition embed
                        phase_embed = discord.Embed(
                            title="\u2705 Order Completed \u2014 Payout Phase",
                            description=(
                                f"Order **{order_number}** has been completed.\n\n"
                                f"{access} This ticket will remain open "
                                "for payout coordination between admin and booster(s).\n\n"
                                "The ticket will be deleted once all payouts are confirmed."
                            ),
                            color=discord.Color.green()
                        )
                        await channel.send(embed=phase_embed)
                    except discord.HTTPException as e:
                        logger.error("[Webhook] Error transitioning ticket to payout phase: %s", e)
                    break

        return web.json_response({"success": True, "delivered": delivered})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Order complete bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Order complete error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_order_created(request):
    """Handle new order webhook from backend - creates payment ticket."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        customer_discord_id = data.get("customer_discord_id")
        service_name = data.get("service_name")
        total_gold = data.get("total_gold", 0)
        character_name = data.get("character_name")
        character_realm = data.get("character_realm")
        region = data.get("region", "eu")

        logger.info("[Webhook] New order created: %s", order_number)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Get the orders cog to use its create_payment_ticket method
        orders_cog = _bot.get_cog("OrdersCog")
        if not orders_cog:
            logger.error("[Webhook] OrdersCog not found")
            return web.json_response({"error": "OrdersCog not found"}, status=500)

        # Get customer member
        customer = None
        if customer_discord_id:
            if not _validate_discord_id(customer_discord_id):
                logger.warning("[Webhook] Invalid customer_discord_id: %s", customer_discord_id)
                return web.json_response({"error": "Invalid customer_discord_id"}, status=400)
            try:
                customer = guild.get_member(int(customer_discord_id))
                if not customer:
                    customer = await guild.fetch_member(int(customer_discord_id))
            except discord.HTTPException as e:
                logger.warning("[Webhook] Could not find customer %s: %s", customer_discord_id, e)

        if not customer:
            logger.warning("[Webhook] Customer not found in guild: %s", customer_discord_id)
            return web.json_response({"error": "Customer not in guild"}, status=400)

        # Create payment ticket
        payment_channel = await orders_cog.create_payment_ticket(
            guild=guild,
            order_number=order_number,
            customer=customer,
            service_name=service_name,
            total_gold=total_gold,
            character_name=character_name,
            character_realm=character_realm,
            region=region
        )

        if payment_channel:
            logger.info("[Webhook] Created payment ticket for %s: %s", order_number, payment_channel.id)
            return web.json_response({"success": True, "channel_id": str(payment_channel.id)})
        else:
            return web.json_response({"error": "Failed to create payment ticket"}, status=500)

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Order created bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except discord.HTTPException as e:
        logger.error("[Webhook] Order created Discord error: %s", e, exc_info=True)
        return web.json_response({"error": "Discord API error"}, status=500)
    except Exception as e:
        logger.error("[Webhook] Error creating payment ticket: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_booster_payout(request):
    """Handle booster payout webhook from backend - sends DM to booster."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        booster_discord_id = data.get("booster_discord_id")
        order_number = data.get("order_number")
        gold_amount = data.get("gold_amount", 0)
        character_received = data.get("character_received")
        realm_received = data.get("realm_received")
        service_name = data.get("service_name")

        logger.info("[Webhook] Booster payout: %s - %sg to %s", order_number, gold_amount, booster_discord_id)

        if not _validate_discord_id(booster_discord_id):
            logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            return web.json_response({"error": "Invalid booster_discord_id"}, status=400)
        embed = discord.Embed(
            title="Payout Received!",
            description=f"You've been paid for order **{order_number}**",
            color=discord.Color.gold()
        )
        embed.add_field(name="Amount", value=f"{gold_amount:,}g", inline=True)
        embed.add_field(name="Sent To", value=f"{character_received}-{realm_received}", inline=True)
        if service_name:
            embed.add_field(name="Service", value=service_name, inline=True)
        embed.add_field(
            name="View Earnings",
            value=f"[Earnings Dashboard]({Config.FRONTEND_URL}/booster/earnings)",
            inline=False,
        )
        embed.set_footer(text="Thank you for boosting with Infinity Boost!")
        return web.json_response({"success": True, "delivered": await _send_private(booster_discord_id, embed=embed)})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Booster payout bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Booster payout error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


# The look of the notices that are not a change of the status of an order: `status` in send_discord_notification.
NOTICE_LOOKS = {
    "price_set": ("\U0001f4b0", discord.Color.gold()),
    "payment_received": ("\U0001f4b0", discord.Color.green()),
    "payment_rejected": ("\u26a0\ufe0f", discord.Color.red()),
    "no_ticket": ("\u26a0\ufe0f", discord.Color.red()),
    "booster_assigned": ("\U0001f464", discord.Color.teal()),
    "assigned": ("\U0001f3af", discord.Color.teal()),
    "reassigned": ("\U0001f501", discord.Color.greyple()),
    "progress_update": ("\U0001f4ca", discord.Color.blue()),
    "milestone_achieved": ("\U0001f3c6", discord.Color.gold()),
    "referral_reward": ("\U0001f381", discord.Color.gold()),
    "payout_started": ("\U0001f4b0", discord.Color.gold()),
    "payout_confirmed": ("\u2705", discord.Color.green()),
    "payout_cancelled": ("\u274c", discord.Color.red()),
    "receivers_changed": ("\u26a0\ufe0f", discord.Color.gold()),
}


async def handle_notification(request):
    """What the backend tells one person: a change of their order, or anything else that is theirs."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_id = data.get("discord_id")
        title = data.get("title")
        message = data.get("message")
        order_number = data.get("order_number")
        status = data.get("status")
        service_name = data.get("service_name")

        logger.info("[Webhook] Notification for %s: %s", discord_id, title)

        if not discord_id:
            return web.json_response({"error": "No discord_id provided"}, status=400)

        if not _validate_discord_id(discord_id):
            logger.warning("[Webhook] Invalid discord_id: %s", discord_id)
            return web.json_response({"error": "Invalid discord_id"}, status=400)

        if status in STATUS_COLORS:
            icon, color = STATUS_ICONS[status], STATUS_COLORS[status]
        else:
            icon, color = NOTICE_LOOKS.get(status, ("\U0001f514", discord.Color.blue()))
        embed = discord.Embed(title=f"{icon} {title}", description=message[:4096], color=color)
        if order_number:
            embed.add_field(name="Order", value=order_number, inline=True)
        if service_name:
            embed.add_field(name="Service", value=service_name[:1024], inline=True)
        if data.get("url"):
            embed.add_field(name="Website", value=f"[View on website]({Config.FRONTEND_URL}{data['url']})", inline=False)
        embed.set_footer(text="Infinity Boost")
        return web.json_response({"success": True, "delivered": await _send_private(discord_id, embed=embed)})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Notification bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Notification error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_new_application(request):
    """Handle new booster application webhook from backend - posts to admin channel."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        application_id = data.get("application_id")
        discord_id = data.get("discord_id")
        discord_username = data.get("discord_username")
        character_name = data.get("character_name")
        character_realm = data.get("character_realm")
        region = data.get("region")
        specialties = data.get("specialties", [])
        hours_per_week = data.get("hours_per_week")
        raiderio_url = data.get("raiderio_url")
        warcraftlogs_url = data.get("warcraftlogs_url")

        logger.info("[Webhook] New application: %s", discord_username)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Post to applications channel
        if Config.BOOSTER_APPLICATIONS_CHANNEL_ID:
            channel = guild.get_channel(Config.BOOSTER_APPLICATIONS_CHANNEL_ID)
            if channel:
                # Get member for avatar
                member = None
                if discord_id and _validate_discord_id(discord_id):
                    member = guild.get_member(int(discord_id))

                embed = discord.Embed(
                    title="New Booster Application",
                    description=f"**{discord_username}** has applied to become a booster.",
                    color=discord.Color.blue()
                )
                if member:
                    embed.set_thumbnail(url=member.display_avatar.url)

                embed.add_field(name="Discord", value=f"<@{discord_id}>\n`{discord_id}`", inline=True)
                embed.add_field(name="Character", value=f"{character_name}-{character_realm}", inline=True)
                embed.add_field(name="Region", value=region, inline=True)
                embed.add_field(name="Hours/Week", value=str(hours_per_week), inline=True)
                embed.add_field(name="Specialties", value=", ".join(specialties) if specialties else "None", inline=True)

                if raiderio_url:
                    embed.add_field(name="Raider.io", value=raiderio_url, inline=False)
                if warcraftlogs_url:
                    embed.add_field(name="Warcraftlogs", value=warcraftlogs_url, inline=False)

                embed.set_footer(text=f"Application ID: {application_id}")

                # Create review buttons using the applications cog
                applications_cog = _bot.get_cog("ApplicationsCog")
                if applications_cog:
                    from cogs.applications import ApplicationReviewView
                    view = ApplicationReviewView(application_id)
                    message = await channel.send(embed=embed, view=view)

                    # Save message ID for later deletion when reviewed
                    await _bot.applications_api.update_booster_message_id(application_id, str(message.id))
                    logger.info("[Webhook] Saved message ID %s for application %s", message.id, application_id)
                else:
                    await channel.send(embed=embed)

                logger.info("[Webhook] Posted application to channel %s", Config.BOOSTER_APPLICATIONS_CHANNEL_ID)

        return web.json_response({"success": True})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] New application bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except discord.HTTPException as e:
        logger.error("[Webhook] New application Discord error: %s", e, exc_info=True)
        return web.json_response({"error": "Discord API error"}, status=500)
    except Exception as e:
        logger.error("[Webhook] New application error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_application_result(request):
    """Handle booster application approval/rejection webhook from backend."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_id = data.get("discord_id")
        approved = data.get("approved", False)
        admin_notes = data.get("admin_notes")
        discord_message_id = data.get("discord_message_id")

        logger.info("[Webhook] Application result: %s - %s", discord_id, "approved" if approved else "rejected")

        if discord_id and not _validate_discord_id(discord_id):
            logger.warning("[Webhook] Invalid discord_id: %s", discord_id)
            return web.json_response({"error": "Invalid discord_id"}, status=400)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Delete the Discord message from applications channel
        if discord_message_id and Config.BOOSTER_APPLICATIONS_CHANNEL_ID:
            if not _validate_discord_id(discord_message_id):
                logger.warning("[Webhook] Invalid discord_message_id: %s", discord_message_id)
            else:
                try:
                    channel = guild.get_channel(Config.BOOSTER_APPLICATIONS_CHANNEL_ID)
                    if channel:
                        message = await channel.fetch_message(int(discord_message_id))
                        await message.delete()
                        logger.info("[Webhook] Deleted application message %s", discord_message_id)
                except discord.NotFound:
                    logger.info("[Webhook] Application message %s not found (already deleted)", discord_message_id)
                except discord.HTTPException as e:
                    logger.error("[Webhook] Failed to delete application message: %s", e)

        # Get the member
        member, delivered = None, False
        if discord_id:
            try:
                member = guild.get_member(int(discord_id))
                if not member:
                    member = await guild.fetch_member(int(discord_id))
            except discord.HTTPException as e:
                logger.warning("[Webhook] Could not find member %s: %s", discord_id, e)

        if approved and member:
            # Assign booster role
            if Config.BOOSTER_ROLE_ID:
                booster_role = guild.get_role(Config.BOOSTER_ROLE_ID)
                if booster_role:
                    try:
                        await member.add_roles(booster_role, reason="Booster application approved")
                        logger.info("[Webhook] Added booster role to %s", member)
                    except discord.Forbidden:
                        logger.error("[Webhook] Failed to add booster role - insufficient permissions")
                    except discord.HTTPException as e:
                        logger.error("[Webhook] Failed to add booster role: %s", e)

            # Send welcome DM
            welcome_embed = discord.Embed(
                title="Welcome to the Infinity Boost Team!",
                description="Congratulations! Your booster application has been approved.",
                color=discord.Color.gold()
            )
            welcome_embed.add_field(
                name="Getting Started",
                value=(
                    "1. **Toggle availability**: `/booster available`\n"
                    "2. **Watch for orders**: Check the orders channel\n"
                    "3. **Claim orders**: Click your role on orders you want\n"
                    "4. **Complete orders**: A ticket is created for you and the customer\n"
                    "5. **Get paid**: You earn gold for every order you complete"
                ),
                inline=False
            )
            welcome_embed.add_field(
                name="Useful Commands",
                value=(
                    "`/booster my-orders` - View your assigned orders\n"
                    "`/booster earnings` - Check your earnings\n"
                    "`/booster progress` - Update customer on progress"
                ),
                inline=False
            )
            welcome_embed.add_field(
                name="Need Help?",
                value="Use `/ticket` to open a support ticket if you have questions.",
                inline=False
            )
            welcome_embed.set_footer(text="Happy boosting!")

            delivered = await _send_private(discord_id, embed=welcome_embed)

        elif not approved and discord_id:
            from cogs.applications import tell_rejected
            delivered = await tell_rejected(_bot, discord_id, admin_notes, advertiser=False)

        return web.json_response({"success": True, "delivered": delivered})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Application result bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Application result error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_new_advertiser_application(request):
    """Handle new advertiser application webhook from backend - posts to admin channel."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        application_id = data.get("application_id")
        discord_id = data.get("discord_id")
        discord_username = data.get("discord_username")
        character_name = data.get("character_name")
        character_realm = data.get("character_realm")
        region = data.get("region")
        experience_level = data.get("experience_level")
        languages = data.get("languages", [])
        availability = data.get("availability")

        logger.info("[Webhook] New advertiser application: %s", discord_username)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Post to advertiser applications channel
        if Config.ADVERTISER_APPLICATIONS_CHANNEL_ID:
            channel = guild.get_channel(Config.ADVERTISER_APPLICATIONS_CHANNEL_ID)
            if channel:
                # Get member for avatar
                member = None
                if discord_id and _validate_discord_id(discord_id):
                    member = guild.get_member(int(discord_id))

                embed = discord.Embed(
                    title="New Advertiser Application",
                    description=f"**{discord_username}** has applied to become an advertiser.",
                    color=discord.Color.purple()
                )
                if member:
                    embed.set_thumbnail(url=member.display_avatar.url)

                # The answer of the staff reads the second line: it says who gets the role and the welcome
                embed.add_field(name="Discord", value=f"<@{discord_id}>\n`{discord_id}`", inline=True)
                embed.add_field(name="Character", value=f"{character_name}-{character_realm}", inline=True)
                embed.add_field(name="Region", value=region.upper(), inline=True)
                embed.add_field(name="Experience", value=(experience_level or "Unknown").replace('_', ' ').title(), inline=True)
                embed.add_field(name="Availability", value=f"{availability} hrs/week", inline=True)
                embed.add_field(name="Languages", value=", ".join(languages) if languages else "Not specified", inline=True)

                embed.set_footer(text=f"Application ID: {application_id}")
                embed.timestamp = discord.utils.utcnow()

                from cogs.applications import AdvertiserApplicationReviewView
                message = await channel.send(embed=embed, view=AdvertiserApplicationReviewView(application_id))

                # Save message ID for later deletion when reviewed
                try:
                    resp = await _api_call_with_retry(
                        _bot.api_client.session,
                        "patch",
                        f"/bot/advertiser-applications/{application_id}/message",
                        json={"discord_message_id": str(message.id)},
                    )
                    if resp.status == 200:
                        logger.info("[Webhook] Saved message ID %s for advertiser application %s", message.id, application_id)
                    else:
                        logger.warning("[Webhook] Failed to save message ID: HTTP %s", resp.status)
                except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                    logger.warning("[Webhook] Failed to save message ID (connection): %s", e)
                except Exception as e:
                    logger.error("[Webhook] Failed to save message ID: %s", e)

                logger.info("[Webhook] Posted advertiser application to channel %s", Config.ADVERTISER_APPLICATIONS_CHANNEL_ID)

        return web.json_response({"success": True})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] New advertiser application bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except discord.HTTPException as e:
        logger.error("[Webhook] New advertiser application Discord error: %s", e, exc_info=True)
        return web.json_response({"error": "Discord API error"}, status=500)
    except Exception as e:
        logger.error("[Webhook] New advertiser application error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_advertiser_application_result(request):
    """Handle advertiser application approval/rejection webhook from backend."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_id = data.get("discord_id")
        approved = data.get("approved", False)
        admin_notes = data.get("admin_notes")
        discord_message_id = data.get("discord_message_id")

        logger.info("[Webhook] Advertiser application result: %s - %s", discord_id, "approved" if approved else "rejected")

        if discord_id and not _validate_discord_id(discord_id):
            logger.warning("[Webhook] Invalid discord_id: %s", discord_id)
            return web.json_response({"error": "Invalid discord_id"}, status=400)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Delete the Discord message from applications channel
        if discord_message_id and Config.ADVERTISER_APPLICATIONS_CHANNEL_ID:
            if not _validate_discord_id(discord_message_id):
                logger.warning("[Webhook] Invalid discord_message_id: %s", discord_message_id)
            else:
                try:
                    channel = guild.get_channel(Config.ADVERTISER_APPLICATIONS_CHANNEL_ID)
                    if channel:
                        message = await channel.fetch_message(int(discord_message_id))
                        await message.delete()
                        logger.info("[Webhook] Deleted advertiser application message %s", discord_message_id)
                except discord.NotFound:
                    logger.info("[Webhook] Advertiser application message %s not found (already deleted)", discord_message_id)
                except discord.HTTPException as e:
                    logger.error("[Webhook] Failed to delete advertiser application message: %s", e)

        # Get the member
        member, delivered = None, False
        if discord_id:
            try:
                member = guild.get_member(int(discord_id))
                if not member:
                    member = await guild.fetch_member(int(discord_id))
            except discord.HTTPException as e:
                logger.warning("[Webhook] Could not find member %s: %s", discord_id, e)

        if approved and member:
            # Assign advertiser role
            if Config.ADVERTISER_ROLE_ID:
                advertiser_role = guild.get_role(Config.ADVERTISER_ROLE_ID)
                if advertiser_role:
                    try:
                        await member.add_roles(advertiser_role, reason="Advertiser application approved")
                        logger.info("[Webhook] Added advertiser role to %s", member)
                    except discord.Forbidden:
                        logger.error("[Webhook] Failed to add advertiser role - insufficient permissions")
                    except discord.HTTPException as e:
                        logger.error("[Webhook] Failed to add advertiser role: %s", e)

            # Send welcome DM
            welcome_embed = discord.Embed(
                title="Welcome to the Infinity Boost Advertiser Team!",
                description="Congratulations! Your advertiser application has been approved.",
                color=discord.Color.purple()
            )
            welcome_embed.add_field(
                name="Your Role",
                value=(
                    "As an advertiser, you bring customers to our boosting service. "
                    "You earn **gold commission** on all orders from customers you refer!"
                ),
                inline=False
            )
            welcome_embed.add_field(
                name="Getting Started",
                value=(
                    "1. **Share your referral**: Give customers your Discord name as referral\n"
                    "2. **Track orders**: Customers mention you when ordering\n"
                    "3. **Get paid**: You earn gold from referred orders"
                ),
                inline=False
            )
            welcome_embed.add_field(
                name="Useful Commands",
                value=(
                    "`/my-ad-orders` - View orders from your referrals\n"
                    "`/advertiser earnings` - Check your earnings"
                ),
                inline=False
            )
            welcome_embed.add_field(
                name="Need Help?",
                value="Use `/ticket` to open a support ticket if you have questions.",
                inline=False
            )
            welcome_embed.set_footer(text="Happy advertising!")

            delivered = await _send_private(discord_id, embed=welcome_embed)

        elif not approved and discord_id:
            from cogs.applications import tell_rejected
            delivered = await tell_rejected(_bot, discord_id, admin_notes, advertiser=True)

        return web.json_response({"success": True, "delivered": delivered})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Advertiser application result bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Advertiser application result error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_new_review(request):
    """Handle new review webhook from backend - notifies booster of feedback."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        booster_discord_id = data.get("booster_discord_id")
        order_number = data.get("order_number")
        service_name = data.get("service_name")
        rating = data.get("rating", 0)
        communication_rating = data.get("communication_rating")
        speed_rating = data.get("speed_rating")
        skill_rating = data.get("skill_rating")
        would_recommend = data.get("would_recommend")
        comment = data.get("comment")
        customer_name = data.get("customer_name")

        logger.info("[Webhook] New review for booster %s: %s/5 stars", booster_discord_id, rating)

        if not booster_discord_id:
            return web.json_response({"success": True, "message": "No booster to notify"})

        if not _validate_discord_id(booster_discord_id):
            logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            return web.json_response({"error": "Invalid booster_discord_id"}, status=400)

        # Create stars display (use text stars — ⭐ renders as green squares in embeds)
        stars = "\u2605" * rating + "\u2606" * (5 - rating)

        embed = discord.Embed(
            title="New Review Received!",
            description=f"Your team received a review for order **{order_number}**. It counts for each of you."
            if data.get("team") else f"You received a review for order **{order_number}**",
            color=discord.Color.gold() if rating >= 4 else discord.Color.orange() if rating >= 3 else discord.Color.red()
        )
        embed.add_field(name="Overall Rating", value=stars, inline=True)
        embed.add_field(name="Service", value=service_name or "N/A", inline=True)

        # Add detailed ratings if available
        if communication_rating or speed_rating or skill_rating:
            details = []
            if communication_rating:
                details.append(f"Communication: {communication_rating}/5")
            if speed_rating:
                details.append(f"Speed: {speed_rating}/5")
            if skill_rating:
                details.append(f"Skill: {skill_rating}/5")
            embed.add_field(name="Detailed Ratings", value="\n".join(details), inline=False)

        if would_recommend is not None:
            embed.add_field(
                name="Would Recommend",
                value="Yes" if would_recommend else "No",
                inline=True
            )

        if comment:
            embed.add_field(name="Comment", value=f'"{comment}"', inline=False)

        embed.set_footer(text=f"From: {customer_name or 'Anonymous'}")
        return web.json_response({"success": True, "delivered": await _send_private(booster_discord_id, embed=embed)})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] New review bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] New review error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_screenshots_changed(request):
    """A picture of an order was uploaded or deleted on the web. What there is to do is read from the API."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        return web.json_response({"error": "Unauthorized"}, status=401)
    cog = _bot.get_cog("ScreenshotsCog")
    if not cog or not cog.follow_soon():
        return web.json_response({"error": "Discord is not available"}, status=503)
    return web.json_response({"success": True})


async def handle_tracking_update(request):
    """Handle tracking step update webhook from backend - notifies customer."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        customer_discord_id = data.get("customer_discord_id")
        order_number = data.get("order_number")
        step_name = data.get("step_name")
        step_order = data.get("step_order", 0)
        total_steps = data.get("total_steps", 7)

        logger.info("[Webhook] Tracking update for order %s: %s", order_number, step_name)

        # First its ticket: it shows every stage, also when the customer cannot be told.
        channel = _ticket(data.get("channel_id"))
        if channel:
            track_embed = discord.Embed(
                title="\U0001f4cd Tracking Update", description="Order status has been updated!", color=discord.Color.blue(),
            )
            track_embed.add_field(name="Order", value=order_number, inline=True)
            track_embed.add_field(name="Current Step", value=step_name, inline=True)
            track_embed.set_footer(text=f"Updated by {data.get('moved_by') or 'an admin'}")
            try:
                await channel.send(embed=track_embed)
            except discord.HTTPException as e:
                logger.error("[Webhook] Could not write the stage in the ticket of %s: %s", order_number, e)

        if not customer_discord_id:
            return web.json_response({"success": True, "message": "No customer to notify"})

        if not _validate_discord_id(customer_discord_id):
            logger.warning("[Webhook] Invalid customer_discord_id: %s", customer_discord_id)
            return web.json_response({"error": "Invalid customer_discord_id"}, status=400)

        embed = discord.Embed(
            title="Order Progress Update",
            description=f"Your order **{order_number}** has been updated!",
            color=discord.Color.blue()
        )
        embed.add_field(name="Service", value=data.get("service_name") or "N/A", inline=True)
        embed.add_field(name="Booster", value=data.get("booster_name") or "N/A", inline=True)
        embed.add_field(name="Current Step", value=step_name, inline=False)
        if data.get("step_description"):
            embed.add_field(name="Status", value=data["step_description"], inline=False)
        embed.add_field(
            name=f"Progress ({step_order}/{total_steps})",
            value=f"`{chr(0x2593) * step_order}{chr(0x2591) * (total_steps - step_order)}`",
            inline=False
        )
        embed.set_footer(text="Track live progress on your order page!")
        return web.json_response({"success": True, "delivered": await _send_private(customer_discord_id, embed=embed)})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Tracking update bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Tracking update error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_ticket_message(request):
    """Write something of the backend in the ticket of an order, and call the admins into it if they have to do something."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        return web.json_response({"error": "Unauthorized"}, status=401)
    try:
        data = await request.json()
        channel = _ticket(data["channel_id"])
        embed = discord.Embed(title=data["title"], description=data["message"], color=discord.Color.gold())
        call = f"<@&{Config.ADMIN_ROLE_ID}>" if data.get("call_admins") and Config.ADMIN_ROLE_ID else None
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        logger.warning("[Webhook] Ticket message bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    if channel is None:
        return web.json_response({"success": True, "delivered": False})  # it has no ticket any more
    try:
        await channel.send(call, embed=embed)
    except discord.HTTPException as e:
        logger.error("[Webhook] Could not write in the ticket of %s: %s", data.get("order_number"), e)
        return web.json_response({"success": True, "delivered": False})
    return web.json_response({"success": True, "delivered": True})


async def handle_payment_details(request):
    """The ticket of a payment said to wait for an admin, because no character received the gold of its region and faction.
    Now there is one: say it, and call the customer."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        return web.json_response({"error": "Unauthorized"}, status=401)
    try:
        number = (await request.json())["order_number"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        logger.warning("[Webhook] Payment details bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    order, payment = await _bot.shared_api.get_order(number), await _bot.shared_api.get_payment(number)
    if not order or not payment:
        return web.json_response({"error": "The order could not be read"}, status=503)
    channel = _ticket(order.get("discord_channel_id"))
    if not payment.get("pay_to") or channel is None or kind_of_ticket(channel, number) != "payment":
        return web.json_response({"success": True, "delivered": False})  # it was paid, or nobody pays there any more
    embed = discord.Embed(
        title="Where to Send Your Gold", description=f"You can pay order **{number}** now.", color=discord.Color.gold(),
    )
    add_how_to_pay(embed, number, payment)
    add_payment_deadline(embed, order)
    try:
        await channel.send(f"<@{order['customer_discord_id']}>", embed=embed)
    except discord.HTTPException as e:
        logger.error("[Webhook] Could not write how to pay in the ticket of %s: %s", number, e)
        return web.json_response({"success": True, "delivered": False})
    return web.json_response({"success": True, "delivered": True})


async def handle_dispute_created(request):
    """Handle dispute creation webhook from backend - creates dispute ticket channel."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        dispute_id = data.get("dispute_id")
        customer_discord_id = data.get("customer_discord_id")
        customer_name = data.get("customer_name")
        booster_discord_ids = data.get("booster_discord_ids") or []  # one, or a team with its leader first
        order_number = data.get("order_number")
        service_name = data.get("service_name")
        category = data.get("category")
        subject = data.get("subject")
        description = data.get("description")
        priority = data.get("priority", 1)

        logger.info("[Webhook] Creating dispute ticket for %s: %s", order_number, subject)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Get dispute category
        dispute_category = None
        if Config.DISPUTE_CATEGORY_ID:
            dispute_category = guild.get_channel(Config.DISPUTE_CATEGORY_ID)

        # Get customer member
        customer = None
        if customer_discord_id:
            if not _validate_discord_id(customer_discord_id):
                logger.warning("[Webhook] Invalid customer_discord_id: %s", customer_discord_id)
                return web.json_response({"error": "Invalid customer_discord_id"}, status=400)
            try:
                customer = guild.get_member(int(customer_discord_id))
                if not customer:
                    customer = await guild.fetch_member(int(customer_discord_id))
            except discord.HTTPException as e:
                logger.warning("[Webhook] Could not find customer %s: %s", customer_discord_id, e)

        # Whoever cannot be found is only logged: the others and the customer need their channel
        async def find(booster_discord_id):
            if not _validate_discord_id(booster_discord_id):
                logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
                return None
            try:
                return guild.get_member(int(booster_discord_id)) or await guild.fetch_member(int(booster_discord_id))
            except discord.HTTPException as e:
                logger.warning("[Webhook] Could not find booster %s: %s", booster_discord_id, e)
                return None

        boosters = [one for one in await asyncio.gather(*map(find, booster_discord_ids)) if one]

        # Set up channel permissions
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            )
        }

        if customer:
            overwrites[customer] = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

        for booster in boosters:
            overwrites[booster] = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

        # Add admin role permissions
        if Config.ADMIN_ROLE_ID:
            admin_role = guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        # Create channel name
        channel_name = f"dispute-{order_number.lower()}"[:100]

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=dispute_category,
                overwrites=overwrites,
                reason=f"Dispute ticket for order {order_number}"
            )

            # Priority colors and labels
            priority_info = {
                1: {"label": "Low", "color": discord.Color.blue()},
                2: {"label": "Medium", "color": discord.Color.orange()},
                3: {"label": "High", "color": discord.Color.red()}
            }
            p_info = priority_info.get(priority, priority_info[1])

            # Create welcome embed
            embed = discord.Embed(
                title=f"\U0001f3ab Dispute: {subject}",
                description=_cut(description, 4096),
                color=p_info["color"]
            )
            embed.add_field(name="Order", value=order_number, inline=True)
            embed.add_field(name="Category", value=category.replace("_", " ").title(), inline=True)
            embed.add_field(name="Priority", value=p_info["label"], inline=True)

            if service_name:
                embed.add_field(name="Service", value=service_name, inline=True)

            customer_mention = customer.mention if customer else f"Customer ({customer_name})"
            embed.add_field(name="Customer", value=customer_mention, inline=True)

            if len(booster_discord_ids) > 1:
                team = [
                    f"{one.mention} (leader)" if str(one.id) == booster_discord_ids[0] else one.mention for one in boosters
                ]
                if team:
                    embed.add_field(name="Team", value=", ".join(team), inline=False)
            elif boosters:
                embed.add_field(name="Booster", value=boosters[0].mention, inline=True)

            embed.set_footer(text=f"Dispute ID: {dispute_id}")

            await channel.send(embed=embed)

            # Ping admin and participants
            ping_parts = []
            if Config.ADMIN_ROLE_ID:
                ping_parts.append(f"<@&{Config.ADMIN_ROLE_ID}>")
            if customer:
                ping_parts.append(customer.mention)
            ping_parts += [booster.mention for booster in boosters]

            if ping_parts:
                await channel.send(
                    f"{' '.join(ping_parts)}\n\n"
                    "A new dispute has been opened. An admin will review this shortly.\n"
                    "Please provide any additional information or evidence that may help resolve this issue."
                )

            logger.info("[Webhook] Created dispute ticket for %s: %s", order_number, channel.id)
            return web.json_response({"success": True, "channel_id": str(channel.id)})

        except discord.Forbidden:
            logger.error("[Webhook] Failed to create dispute channel - insufficient permissions")
            return web.json_response({"error": "Insufficient permissions"}, status=500)
        except discord.HTTPException as e:
            logger.error("[Webhook] Error creating dispute channel: %s", e)
            return web.json_response({"error": "Internal server error"}, status=500)

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Dispute creation bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Dispute creation error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_user_ban(request):
    """Handle user ban webhook from backend - bans user from Discord server."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_id = data.get("discord_id")
        discord_username = data.get("discord_username")
        ban = data.get("ban", True)  # True to ban, False to unban
        reason = data.get("reason", "Banned via web admin panel")

        logger.info("[Webhook] %s user: %s (%s)", "Ban" if ban else "Unban", discord_username, discord_id)

        if not _validate_discord_id(discord_id):
            logger.warning("[Webhook] Invalid discord_id: %s", discord_id)
            return web.json_response({"error": "Invalid discord_id"}, status=400)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        if ban:
            # Ban the user from the Discord server
            try:
                # Try to get member first
                member = guild.get_member(int(discord_id))
                if member:
                    await member.ban(reason=reason, delete_message_days=0)
                    logger.info("[Webhook] Banned member %s from server", discord_username)
                else:
                    # User not in server, ban by ID anyway (prevents rejoin)
                    user = await _bot.fetch_user(int(discord_id))
                    await guild.ban(user, reason=reason, delete_message_days=0)
                    logger.info("[Webhook] Banned user %s from server (was not a member)", discord_username)
            except discord.NotFound:
                logger.warning("[Webhook] User %s not found", discord_id)
                return web.json_response({"success": True, "message": "User not found in Discord"})
            except discord.Forbidden:
                logger.error("[Webhook] Cannot ban %s - insufficient permissions", discord_username)
                return web.json_response({"error": "Insufficient permissions to ban"}, status=403)
        else:
            # Unban the user
            try:
                user = await _bot.fetch_user(int(discord_id))
                await guild.unban(user, reason="Unbanned via web admin panel")
                logger.info("[Webhook] Unbanned user %s", discord_username)
            except discord.NotFound:
                logger.info("[Webhook] User %s was not banned", discord_id)
                return web.json_response({"success": True, "message": "User was not banned"})
            except discord.Forbidden:
                logger.error("[Webhook] Cannot unban %s - insufficient permissions", discord_username)
                return web.json_response({"error": "Insufficient permissions to unban"}, status=403)

        return web.json_response({"success": True})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] User ban bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] User ban error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_user_kick(request):
    """Handle user kick webhook from backend - kicks user from Discord server."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_id = data.get("discord_id")
        discord_username = data.get("discord_username")
        reason = data.get("reason", "Removed via web admin panel")

        logger.info("[Webhook] Kick user: %s (%s)", discord_username, discord_id)

        if not _validate_discord_id(discord_id):
            logger.warning("[Webhook] Invalid discord_id: %s", discord_id)
            return web.json_response({"error": "Invalid discord_id"}, status=400)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        try:
            member = guild.get_member(int(discord_id))
            if not member:
                member = await guild.fetch_member(int(discord_id))

            if member:
                await member.kick(reason=reason)
                logger.info("[Webhook] Kicked member %s from server", discord_username)
            else:
                logger.info("[Webhook] User %s is not a member of the server", discord_id)
                return web.json_response({"success": True, "message": "User not in server"})
        except discord.NotFound:
            logger.info("[Webhook] User %s not found in server", discord_id)
            return web.json_response({"success": True, "message": "User not in server"})
        except discord.Forbidden:
            logger.error("[Webhook] Cannot kick %s - insufficient permissions", discord_username)
            return web.json_response({"error": "Insufficient permissions to kick"}, status=403)

        return web.json_response({"success": True})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] User kick bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] User kick error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


# Channels of disputes that wait to be deleted: asyncio only keeps a weak reference to a task.
_closing: set[asyncio.Task] = set()


async def handle_dispute_resolved(request):
    """Handle dispute resolution webhook - notifies users and deletes ticket channel."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_channel_id = data.get("discord_channel_id")
        customer_discord_id = data.get("customer_discord_id")
        booster_discord_id = data.get("booster_discord_id")
        order_number = data.get("order_number")
        resolution_type = data.get("resolution_type")
        resolution_notes = data.get("resolution_notes")
        refund_amount = data.get("refund_amount")

        logger.info("[Webhook] Resolving dispute for order %s: %s", order_number, resolution_type)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Resolution type labels and colors
        resolution_info = {
            "full_refund": {"label": "Full Refund", "color": discord.Color.green(), "is_penalty": False},
            "partial_refund": {"label": "Partial Refund", "color": discord.Color.gold(), "is_penalty": False},
            "redo_service": {"label": "Redo Service", "color": discord.Color.blue(), "is_penalty": False},
            "booster_warning": {"label": "Booster Warning", "color": discord.Color.orange(), "is_penalty": True},
            "booster_suspended": {"label": "Booster Suspended", "color": discord.Color.red(), "is_penalty": True},
            "no_action": {"label": "No Action Needed", "color": discord.Color.greyple(), "is_penalty": False},
            "customer_banned": {"label": "Customer Banned", "color": discord.Color.dark_red(), "is_penalty": False},
        }
        r_info = resolution_info.get(resolution_type, {"label": resolution_type, "color": discord.Color.greyple(), "is_penalty": False})

        def told(title: str, what: str, *, refund: bool = True) -> discord.Embed:
            """The end of the dispute for one of them. The explanation is in the description: a field takes a quarter of it."""
            embed = discord.Embed(title=title, description=_cut(f"{what}\n\n{resolution_notes}", 4096), color=r_info["color"])
            embed.add_field(name="Resolution" if refund else "Action", value=r_info["label"], inline=True)
            if refund and refund_amount:
                embed.add_field(name="Refund Amount", value=f"{refund_amount:,}g", inline=True)
            return embed

        delivered = True
        if customer_discord_id:
            if not _validate_discord_id(customer_discord_id):
                logger.warning("[Webhook] Invalid customer_discord_id: %s", customer_discord_id)
                return web.json_response({"error": "Invalid customer_discord_id"}, status=400)
            customer_embed = told("Dispute Resolved", f"Your dispute for order **{order_number}** has been resolved.")
            customer_embed.set_footer(text="Thank you for your patience.")
            delivered = await _send_private(customer_discord_id, embed=customer_embed)

        # The booster only if there is a penalty
        if booster_discord_id and r_info["is_penalty"]:
            if not _validate_discord_id(booster_discord_id):
                logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            else:
                booster_embed = told(
                    "Dispute Resolution - Action Taken",
                    f"A dispute for order **{order_number}** has resulted in action against your account.", refund=False,
                )
                booster_embed.set_footer(
                    text="Please review our guidelines to avoid future issues." if resolution_type == "booster_warning"
                    else "Contact an admin if you wish to appeal this decision."
                )
                delivered = await _send_private(booster_discord_id, embed=booster_embed) and delivered

        # Handle the ticket channel
        if discord_channel_id:
            if not _validate_discord_id(discord_channel_id):
                logger.warning("[Webhook] Invalid discord_channel_id: %s", discord_channel_id)
            else:
                try:
                    channel = guild.get_channel(int(discord_channel_id)) or await _bot.fetch_channel(int(discord_channel_id))
                except discord.HTTPException as e:
                    logger.error("[Webhook] Error finding dispute channel: %s", e)
                    channel = None
                if channel:
                    # Its end does not depend on its message: Discord can refuse that one.
                    async def delete_channel_after_delay():
                        await asyncio.sleep(60)
                        try:
                            await channel.delete(reason=f"Dispute resolved for order {order_number}")
                            logger.info("[Webhook] Deleted dispute channel %s", discord_channel_id)
                        except discord.HTTPException as e:
                            logger.warning("[Webhook] Error deleting channel: %s", e)

                    task = asyncio.create_task(delete_channel_after_delay())
                    _closing.add(task)
                    task.add_done_callback(_closing.discard)
                    resolve_embed = told("Dispute Resolved", "This dispute has been resolved by an administrator.")
                    resolve_embed.set_footer(text="This channel will be deleted in 60 seconds.")
                    try:
                        await channel.send(embed=resolve_embed)
                    except discord.HTTPException as e:
                        logger.error("[Webhook] Could not write the end of dispute %s: %s", order_number, e)

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Dispute resolution bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Dispute resolution error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_payment_initiated(request):
    """The gold of a payout was sent, or its receipt has another code: the ticket and the booster get it, to confirm it."""
    try:
        api_key = request.headers.get("X-Bot-Key", "")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        booster_discord_id = data.get("booster_discord_id")
        amount = data.get("amount", 0)
        payment_code = data.get("payment_code")
        order_numbers = data.get("order_numbers", [])
        team_orders = data.get("team_orders", [])

        logger.info("[Webhook] Payout sent: %sg for booster %s", amount, booster_discord_id)

        if not booster_discord_id:
            return web.json_response({"error": "No booster_discord_id provided"}, status=400)

        if not _validate_discord_id(booster_discord_id):
            logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            return web.json_response({"error": "Invalid booster_discord_id"}, status=400)

        # Build payout embed (shared between the DM and the ticket of an order for one booster)
        embed = payout_embed("The gold of your payout has been sent.", amount, payment_code, order_numbers)

        # Post in order ticket channel(s) with confirm button (pinned to Config.GUILD_ID)
        guild = _bot.get_guild(Config.GUILD_ID) if Config.GUILD_ID else None
        if not order_numbers:
            logger.warning("[Webhook] A payout for %s has no order_numbers \u2014 button not posted", booster_discord_id)
        for order_num in order_numbers:
            if not guild:
                logger.warning("[Webhook] No guild configured \u2014 cannot post payout in ticket %s", order_num)
                break
            channel = discord.utils.get(guild.text_channels, name=f"order-{order_num.lower()}")
            if channel and order_num in team_orders:
                # The whole team reads it: neither how much nor the code
                try:
                    await channel.send(
                        f"<@{booster_discord_id}>",
                        embed=discord.Embed(
                            title="\U0001f4b0 Payout Sent",
                            description=f"The gold of your payout has been sent, <@{booster_discord_id}>. "
                                        "Only you can see its amount and its code: they are in your private messages and here.",
                            color=0xFFD700,
                        ),
                        view=PayoutShowView(data["payment_id"], booster_discord_id),
                    )
                except discord.HTTPException as e:
                    logger.error("[Webhook] Failed to post in ticket %s: %s", order_num, e)
            elif channel:
                try:
                    ticket_embed = embed.copy()
                    ticket_embed.add_field(
                        name="Confirm Receipt",
                        value=f"<@{booster_discord_id}> \u2014 Click the button below or use `/confirm-payout {payment_code}` after receiving gold.",
                        inline=False,
                    )
                    view = PayoutConfirmView(payment_code, booster_discord_id)
                    await channel.send(embed=ticket_embed, view=view)
                    logger.info("[Webhook] Posted payout info in ticket %s", order_num)
                except discord.HTTPException as e:
                    logger.error("[Webhook] Failed to post in ticket %s: %s", order_num, e)
            else:
                logger.warning("[Webhook] No ticket channel found for order %s", order_num)

        # Also send DM to booster
        dm_embed = embed.copy()
        dm_embed.add_field(
            name="Confirm Receipt",
            value=f"After receiving the gold, use `/confirm-payout {payment_code}` in Discord or confirm it in "
                  f"[Payments]({Config.FRONTEND_URL}/booster/earnings).",
            inline=False,
        )
        return web.json_response({"success": True, "delivered": await _send_private(booster_discord_id, embed=dm_embed)})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Payment initiated bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Payment initiated error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_payment_confirmed(request):
    """Handle payment confirmation webhook from backend - updates ticket + notifies booster."""
    try:
        api_key = request.headers.get("X-Bot-Key", "")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        booster_discord_id = data.get("booster_discord_id")
        amount = data.get("amount", 0)
        order_numbers = data.get("order_numbers", [])
        team_orders = data.get("team_orders", [])
        payment_code = data.get("payment_code")

        logger.info("[Webhook] Payment confirmed: %s - %sg for booster %s", payment_code, amount, booster_discord_id)

        if not booster_discord_id:
            return web.json_response({"error": "No booster_discord_id provided"}, status=400)

        if not _validate_discord_id(booster_discord_id):
            logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            return web.json_response({"error": "Invalid booster_discord_id"}, status=400)

        # Update order ticket(s) with confirmation embed (pinned to Config.GUILD_ID)
        guild = _bot.get_guild(Config.GUILD_ID) if Config.GUILD_ID else None
        for order_num in order_numbers:
            if not guild:
                logger.warning("[Webhook] No guild configured \u2014 cannot update ticket %s", order_num)
                break
            channel = discord.utils.get(guild.text_channels, name=f"order-{order_num.lower()}")
            if channel:
                try:
                    await channel.send(embed=receipt_embed(
                        booster_discord_id, amount, payment_code, team=order_num in team_orders,
                    ))
                    logger.info("[Webhook] Updated ticket %s with payment confirmation", order_num)
                except discord.HTTPException as e:
                    logger.error("[Webhook] Failed to update ticket %s: %s", order_num, e)
            else:
                logger.warning("[Webhook] No ticket channel found for order %s (confirmation)", order_num)

        # Send DM to booster
        embed = discord.Embed(
            title="\u2705 Payment Confirmed!",
            description="Your payment has been verified and recorded.",
            color=discord.Color.green()
        )
        embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
        embed.add_field(name="Code", value=payment_code, inline=True)
        if order_numbers:
            embed.add_field(
                name="Orders",
                value=", ".join(order_numbers) if len(order_numbers) <= 5 else f"{len(order_numbers)} orders",
                inline=False
            )
        embed.set_footer(text="Thank you for boosting with Infinity Boost!")
        delivered = await _send_private(booster_discord_id, embed=embed)

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Payment confirmed bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Payment confirmed error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_payout_confirmed_admin(request):
    """Handle payout confirmation admin notification - notifies admin that booster confirmed receipt."""
    try:
        api_key = request.headers.get("X-Bot-Key", "")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        admin_discord_id = data.get("admin_discord_id")
        booster_name = data.get("booster_name", "Unknown")
        amount = data.get("amount", 0)
        payment_code = data.get("payment_code")
        orders_updated = data.get("orders_updated", 0)

        logger.info("[Webhook] Payout confirmed by booster, notifying admin %s: %s", admin_discord_id, payment_code)

        if not admin_discord_id:
            return web.json_response({"error": "No admin_discord_id provided"}, status=400)

        if not _validate_discord_id(admin_discord_id):
            logger.warning("[Webhook] Invalid admin_discord_id: %s", admin_discord_id)
            return web.json_response({"error": "Invalid admin_discord_id"}, status=400)

        embed = discord.Embed(
            title="Payout Confirmed by Booster",
            description="A booster has confirmed receipt of their payout.",
            color=discord.Color.green(),
        )
        embed.add_field(name="Booster", value=booster_name, inline=True)
        embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
        embed.add_field(name="Code", value=f"`{payment_code}`", inline=True)
        embed.add_field(name="Orders Updated", value=str(orders_updated), inline=True)
        delivered = await _send_private(admin_discord_id, embed=embed)

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Payout confirmed admin bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Payout confirmed admin error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_payment_stale(request):
    """Handle stale payment alert -- remind booster and alert admin."""
    try:
        api_key = request.headers.get("X-Bot-Key", "")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        booster_discord_id = data.get("booster_discord_id")
        admin_discord_id = data.get("admin_discord_id")
        amount = data.get("amount", 0)
        payment_code = data.get("payment_code")
        hours_stale = data.get("hours_stale", 0)
        booster_name = data.get("booster_name", "Unknown")

        logger.info("[Webhook] Stale payment alert: %s - %sg (%sh)", payment_code, amount, hours_stale)

        # DM booster reminder
        delivered = True
        if booster_discord_id:
            if not _validate_discord_id(booster_discord_id):
                logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
                return web.json_response({"error": "Invalid booster_discord_id"}, status=400)
            embed = discord.Embed(
                title="Payment Awaiting Confirmation",
                description="You have a payment waiting for confirmation.",
                color=0xFFA500,
            )
            embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
            embed.add_field(name="Code", value=f"`{payment_code}`", inline=True)
            embed.add_field(name="Waiting", value=f"{hours_stale:.0f} hours", inline=True)
            embed.add_field(
                name="Action Required",
                value="Use `/confirm-payout` in Discord or visit your Earnings page at infinityboost.me",
                inline=False,
            )
            delivered = await _send_private(booster_discord_id, embed=embed)

        # DM admin alert
        if admin_discord_id:
            if not _validate_discord_id(admin_discord_id):
                logger.warning("[Webhook] Invalid admin_discord_id: %s", admin_discord_id)
            else:
                embed = discord.Embed(
                    title="Stale Payment Alert",
                    description="A payment has been awaiting booster confirmation.",
                    color=0xFFA500,
                )
                embed.add_field(name="Booster", value=booster_name, inline=True)
                embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
                embed.add_field(name="Code", value=f"`{payment_code}`", inline=True)
                embed.add_field(name="Waiting", value=f"{hours_stale:.0f} hours", inline=True)
                delivered = await _send_private(admin_discord_id, embed=embed) and delivered

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Stale payment bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Stale payment error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_payment_flagged(request):
    """Handle payment amount flagged by booster -- notify admin."""
    try:
        api_key = request.headers.get("X-Bot-Key", "")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        admin_discord_id = data.get("admin_discord_id")
        booster_name = data.get("booster_name", "Unknown")
        amount = data.get("amount", 0)
        payment_code = data.get("payment_code")
        reason = data.get("reason", "No reason given")

        logger.info("[Webhook] Payment flagged: %s by %s - reason: %s", payment_code, booster_name, reason)

        delivered = False
        if admin_discord_id:
            if not _validate_discord_id(admin_discord_id):
                logger.warning("[Webhook] Invalid admin_discord_id: %s", admin_discord_id)
                return web.json_response({"error": "Invalid admin_discord_id"}, status=400)
            embed = discord.Embed(
                title="Payment Amount Disputed",
                description="A booster has flagged a payment amount as incorrect.",
                color=discord.Color.red(),
            )
            embed.add_field(name="Booster", value=booster_name, inline=True)
            embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
            embed.add_field(name="Code", value=f"`{payment_code}`", inline=True)
            embed.add_field(name="Reason", value=reason, inline=False)
            embed.add_field(
                name="Action",
                value=(
                    "The gold was sent, so the payout cannot be cancelled any more: talk to the booster and, if gold is "
                    "missing, send the difference. They confirm it when it is right. "
                    f"It is marked in [Booster Pays]({Config.FRONTEND_URL}/admin/payments/booster)."
                ),
                inline=False,
            )
            delivered = await _send_private(admin_discord_id, embed=embed)

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Payment flagged bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Payment flagged error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_team_update(request):
    """Apply a committed web change to the matching Discord ticket."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        raise web.HTTPUnauthorized()
    data = await request.json()
    number, action = data.get("order_number"), data.get("action")
    if not number or not action:
        raise web.HTTPBadRequest()
    cog = _bot.get_cog("RecruitmentCog")
    if cog is None or _bot.get_guild(Config.GUILD_ID) is None:
        # Nothing can be shown right now: a 200 would hide that the change was lost.
        return web.json_response({"error": "Discord is not available"}, status=503)
    await cog.apply_web_change(number, action, data)
    return web.json_response({"success": True})


async def _show_round(number: str, show) -> web.Response:
    """Answer 503 or 500 when the round could not be read, or its end could not be shown.

    The backend does not repeat the notice. The order check reads again a closure, a round
    without a message and a first roll. A later roll shows with the next state.
    """
    booster_cog = _bot.get_cog("BoosterCog")
    if booster_cog is None or _bot.get_guild(Config.GUILD_ID) is None:
        return web.json_response({"error": "Discord is not available"}, status=503)
    try:
        shown = await show(booster_cog)
    except Exception as e:
        logger.error("[Webhook] Roll state error for %s: %s", number, e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)
    if shown is False:
        return web.json_response({"error": "The order could not be read"}, status=503)
    return web.json_response({"success": True})


async def handle_roll_state(request):
    """Show the round the backend sends: the database decides, Discord follows."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        return web.json_response({"error": "Unauthorized"}, status=401)
    try:
        state = await request.json()
    except json.JSONDecodeError:
        state = None
    if not isinstance(state, dict) or not {"order_number", "status", "closed", "roll_ends_at", "rolls"} <= state.keys():
        return web.json_response({"error": "Invalid request payload"}, status=400)
    return await _show_round(state["order_number"], lambda cog: cog.apply_roll_state(state))


async def handle_roll_started(request):
    """The web opened a round: read it and publish it in the orders channel."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        return web.json_response({"error": "Unauthorized"}, status=401)
    try:
        data = await request.json()
    except json.JSONDecodeError:
        data = None
    number = data.get("order_number") if isinstance(data, dict) else None
    if not number:
        return web.json_response({"error": "Invalid request payload"}, status=400)
    return await _show_round(number, lambda cog: cog.sync_roll(number))


async def handle_assignment_update(request):
    """Handle who has an order for one booster: what the winner of its roll answered, on the web or in Discord, or that they
    did not, and whoever an admin gave it to."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        action = data.get("action")
        booster_discord_id, former_discord_id = data.get("booster_discord_id"), data.get("former_discord_id")

        logger.info("[Webhook] Assignment %s: %s", action, order_number)

        if not order_number or action not in ("accepted", "declined", "expired", "assigned"):
            return web.json_response({"error": "Missing order_number or unknown action"}, status=400)

        for discord_id in (booster_discord_id, former_discord_id):
            if discord_id and not _validate_discord_id(discord_id):
                logger.warning("[Webhook] Invalid Discord id of a booster: %s", discord_id)
                return web.json_response({"error": "Invalid booster_discord_id"}, status=400)

        booster_cog = _bot.get_cog("BoosterCog")
        if not booster_cog or await booster_cog.on_assignment_update(
            order_number, action, booster_discord_id, former_discord_id,
        ) is False:
            # The backend repeats on a 503 what opens a ticket: a 200 would leave the order without it. The order check
            # finds the rest by itself.
            logger.warning("[Webhook] Cannot attend assignment %s of %s yet", action, order_number)
            return web.json_response({"error": "Discord is not available"}, status=503)

        return web.json_response({"success": True})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Assignment update bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Assignment update error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_sla_alert(request):
    """Handle SLA alert webhook - DM booster and post to admin channel."""
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        booster_discord_id = data.get("booster_discord_id")
        booster_name = data.get("booster_name") or "Unknown"
        service_name = data.get("service_name") or "Unknown Service"
        breach_type = data.get("breach_type")  # assignment, start, completion
        alert_status = data.get("alert_status")  # warning, critical, breached
        percentage = data.get("percentage")
        minutes_over = data.get("minutes_over")
        elapsed_minutes = data.get("elapsed_minutes")
        expected_minutes = data.get("expected_minutes")
        frontend_url = data.get("frontend_url")  # deep link to admin order page
        idempotency_key = data.get("idempotency_key")

        # Dedup retried alerts by idempotency key
        if idempotency_key:
            if not hasattr(_bot, "_sla_alert_seen"):
                _bot._sla_alert_seen = {}
            if idempotency_key in _bot._sla_alert_seen:
                logger.info("[SLA] Skipping duplicate alert (idempotency_key=%s)", idempotency_key)
                return web.json_response({"success": True, "duplicate": True})
            _bot._sla_alert_seen[idempotency_key] = True
            # Limit cache size to prevent unbounded growth
            if len(_bot._sla_alert_seen) > 1000:
                # Remove oldest half
                keys = list(_bot._sla_alert_seen.keys())
                for k in keys[:500]:
                    del _bot._sla_alert_seen[k]

        logger.info("[SLA] Alert for %s: %s - %s", order_number, breach_type, alert_status)

        # Determine alert color and emoji
        if alert_status == "breached":
            color = discord.Color.red()
            emoji = "\U0001f6a8"
            title = "SLA BREACHED"
        elif alert_status == "critical":
            color = discord.Color.orange()
            emoji = "\u26a0\ufe0f"
            title = "SLA Critical Warning"
        else:  # warning
            color = discord.Color.gold()
            emoji = "\u23f0"
            title = "SLA Warning"

        # Create message based on breach type
        breach_messages = {
            "assignment": {
                "booster": None,  # No booster assigned yet
                "admin": f"Order **{order_number}** needs a booster assigned!"
            },
            "start": {
                "booster": f"Please start working on order **{order_number}** ({service_name}) soon!",
                "admin": f"Booster **{booster_name}** hasn't started order **{order_number}** yet."
            },
            "completion": {
                "booster": f"Order **{order_number}** ({service_name}) is taking longer than expected. Please complete it soon!",
                "admin": f"Order **{order_number}** completion is delayed."
            }
        }

        # DM the booster (if assigned and not assignment breach)
        delivered = True
        if booster_discord_id and breach_type != "assignment":
            if not _validate_discord_id(booster_discord_id):
                logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            else:
                embed = discord.Embed(
                    title=f"{emoji} {title}",
                    description=breach_messages.get(breach_type, {}).get("booster", "Please check your order."),
                    color=color
                )
                embed.add_field(name="Order", value=order_number, inline=True)
                embed.add_field(name="Service", value=service_name, inline=True)

                if alert_status == "breached" and minutes_over is not None:
                    embed.add_field(name="Time Over", value=f"{minutes_over} minutes", inline=True)
                elif percentage is not None:
                    embed.add_field(name="SLA Usage", value=f"{percentage:.0f}%", inline=True)

                if elapsed_minutes is not None and expected_minutes is not None:
                    elapsed_h, elapsed_m = divmod(int(elapsed_minutes), 60)
                    expected_h, expected_m = divmod(int(expected_minutes), 60)
                    embed.add_field(
                        name="Time",
                        value=f"{elapsed_h}h {elapsed_m:02d}m / {expected_h}h {expected_m:02d}m",
                        inline=True,
                    )

                embed.set_footer(text="Please complete the order to maintain your rating")
                delivered = await _send_private(booster_discord_id, embed=embed)

        # Post to admin SLA alert channel
        sla_channel_id = Config.SLA_ALERT_CHANNEL_ID
        if not sla_channel_id:
            logger.warning("[SLA] SLA_ALERT_CHANNEL_ID not configured, skipping channel post")
        else:
            try:
                channel = _bot.get_channel(sla_channel_id)
                if not channel:
                    logger.error("[SLA] Channel %s not found in cache", sla_channel_id)
                else:
                    embed = discord.Embed(
                        title=f"{emoji} {title}: {breach_type.capitalize() if breach_type else 'Unknown'}",
                        description=breach_messages.get(breach_type, {}).get("admin", f"SLA issue with order {order_number}"),
                        color=color
                    )
                    embed.add_field(name="Order", value=order_number, inline=True)
                    embed.add_field(name="Service", value=service_name, inline=True)

                    if booster_name and booster_name != "Unknown":
                        embed.add_field(name="Booster", value=booster_name, inline=True)
                    else:
                        embed.add_field(name="Booster", value="Not assigned", inline=True)

                    if alert_status == "breached" and minutes_over is not None:
                        embed.add_field(name="Time Over", value=f"{minutes_over} minutes", inline=True)
                    elif percentage is not None:
                        embed.add_field(name="SLA Usage", value=f"{percentage:.0f}%", inline=True)

                    if elapsed_minutes is not None and expected_minutes is not None:
                        elapsed_h, elapsed_m = divmod(int(elapsed_minutes), 60)
                        expected_h, expected_m = divmod(int(expected_minutes), 60)
                        embed.add_field(
                            name="Time",
                            value=f"{elapsed_h}h {elapsed_m:02d}m / {expected_h}h {expected_m:02d}m",
                            inline=True,
                        )

                    if frontend_url:
                        embed.add_field(
                            name="Dashboard",
                            value=f"[View Order]({frontend_url})",
                            inline=False,
                        )

                    # Mention admin role for visibility
                    admin_mention = ""
                    if Config.ADMIN_ROLE_ID:
                        admin_mention = f"<@&{Config.ADMIN_ROLE_ID}>"

                    await channel.send(
                        content=admin_mention or None,
                        embed=embed,
                    )
                    logger.info("[SLA] Alert posted to channel")
            except discord.HTTPException as e:
                logger.error("[SLA] Failed to post to channel: %s", e)

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] SLA alert bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] SLA alert error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_stuck_order(request):
    """Handle stuck order alert webhook - DM booster and post to admin channel."""
    try:
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        booster_discord_id = data.get("booster_discord_id")
        booster_name = data.get("booster_name")
        service_name = data.get("service_name")
        hours_stuck = data.get("hours_stuck", 0)
        status = data.get("status")
        reason = data.get("reason", "Order stuck")

        if not order_number or not status:
            return web.json_response({"error": "Missing required fields: order_number, status"}, status=400)

        logger.info("[STUCK] Alert for %s: %s (%.1fh)", order_number, status, hours_stuck)

        embed = discord.Embed(
            title="Stuck Order Detected",
            description=f"Order **{order_number}** appears stuck in **{status}** status.",
            color=discord.Color.red(),
        )
        embed.add_field(name="Service", value=service_name or "Unknown", inline=True)
        embed.add_field(name="Status", value=status or "Unknown", inline=True)
        embed.add_field(name="Time Stuck", value=f"{hours_stuck:.1f} hours", inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        if booster_name:
            embed.add_field(name="Booster", value=booster_name, inline=True)

        # Post to admin SLA alert channel
        sla_channel_id = Config.SLA_ALERT_CHANNEL_ID
        try:
            channel = _bot.get_channel(sla_channel_id)
            if not channel:
                channel = await _bot.fetch_channel(sla_channel_id)
            if channel:
                await channel.send(embed=embed)
        except discord.HTTPException as e:
            logger.error("[STUCK] Failed to post to admin channel: %s", e)

        # DM the assigned booster
        delivered = True
        if booster_discord_id:
            if not _validate_discord_id(booster_discord_id):
                logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
                return web.json_response({"error": "Invalid booster_discord_id"}, status=400)
            dm_embed = discord.Embed(
                title="Order Needs Attention",
                description=f"Your order **{order_number}** ({service_name}) hasn't had progress updates. Please check in.",
                color=discord.Color.orange(),
            )
            dm_embed.add_field(name="Time Since Update", value=f"{hours_stuck:.1f} hours", inline=True)
            delivered = await _send_private(booster_discord_id, embed=dm_embed)

        return web.json_response({"success": True, "delivered": delivered})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Stuck order alert bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Stuck order alert error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_recovery_scan(request):
    """Handle recovery scan webhook - post summary to admin channel."""
    try:
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        flagged_count = data.get("flagged_count", 0)
        breakdown = data.get("breakdown", {})
        message = data.get("message", "Recovery scan completed.")

        logger.info("[RECOVERY] Scan results: %d flagged orders", flagged_count)

        if flagged_count == 0:
            return web.json_response({"success": True, "message": "No issues found"})

        embed = discord.Embed(
            title="Startup Recovery Scan",
            description=message,
            color=discord.Color.dark_orange(),
        )
        embed.add_field(name="Total Flagged", value=str(flagged_count), inline=True)
        for status_name, count in breakdown.items():
            if count > 0:
                embed.add_field(name=status_name.replace("_", " ").title(), value=str(count), inline=True)
        embed.set_footer(text="Review flagged orders in the admin dashboard")

        sla_channel_id = Config.SLA_ALERT_CHANNEL_ID
        try:
            channel = _bot.get_channel(sla_channel_id)
            if not channel:
                channel = await _bot.fetch_channel(sla_channel_id)
            if channel:
                await channel.send(embed=embed)
        except discord.HTTPException as e:
            logger.error("[RECOVERY] Failed to post to admin channel: %s", e)

        return web.json_response({"success": True})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Recovery scan bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Recovery scan error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_review_reminder(request):
    """Handle review reminder webhook -- send follow-up DM to customer."""
    try:
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        customer_discord_id = data.get("customer_discord_id")
        order_number = data.get("order_number")
        service_name = data.get("service_name", "N/A")

        delivered = False
        if _validate_discord_id(customer_discord_id):
            embed = discord.Embed(
                title="How was your boost?",
                description=f"Your order **{order_number}** was completed recently. We'd love to hear your feedback!",
                color=discord.Color.blue()
            )
            embed.add_field(name="Service", value=service_name, inline=True)
            embed.add_field(
                name="Share Your Experience",
                value="Your review helps other customers and our boosters improve.",
                inline=False
            )
            embed.set_footer(text="This is a one-time reminder. No further messages will be sent about this order.")
            delivered = await _send_private(customer_discord_id, embed=embed, view=FeedbackView(order_number))

        return web.json_response({"success": True, "delivered": delivered})
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Review reminder bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Review reminder error: %s", e)
        return web.json_response({"error": "Internal server error"}, status=500)


async def handle_role_change(request):
    """Handle user role change webhook -- sync Discord roles."""
    try:
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        discord_id = data.get("discord_id")
        old_roles = data.get("old_roles") or []
        new_roles = data.get("new_roles") or []
        if not isinstance(old_roles, list) or not isinstance(new_roles, list):
            return web.json_response({"error": "old_roles and new_roles must be arrays"}, status=400)

        logger.info("[Webhook] Role change for %s: %s \u2192 %s", discord_id, old_roles, new_roles)

        if not discord_id or not _validate_discord_id(discord_id):
            return web.json_response({"error": "Invalid discord_id"}, status=400)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            return web.json_response({"error": "Guild not found"}, status=500)

        try:
            member = guild.get_member(int(discord_id))
            if not member:
                member = await guild.fetch_member(int(discord_id))
        except discord.HTTPException:
            logger.warning("[Webhook] Could not find member %s", discord_id)
            return web.json_response({"success": False, "reason": "member not found"})

        # Role ID mapping -- admin excluded: too high in hierarchy for bot to manage.
        # Admin role changes must be done manually in Discord.
        role_map = {
            "booster": Config.BOOSTER_ROLE_ID,
            "advertiser": Config.ADVERTISER_ROLE_ID,
        }

        # Compute roles to remove (were in old, not in new) and add (in new, not in old)
        roles_to_remove = set(old_roles) - set(new_roles) - {"customer", "admin"}
        roles_to_add = set(new_roles) - set(old_roles) - {"customer", "admin"}
        failed = []  # the backend says it to whoever changed them: the server decides, and takes them back

        for role_name in sorted(roles_to_remove | roles_to_add):
            adds = role_name in roles_to_add
            discord_role = guild.get_role(role_map[role_name]) if role_map.get(role_name) else None
            if not discord_role:
                logger.error("[Webhook] The server has no role for %s", role_name)
                failed.append(role_name)
                continue
            if adds == (discord_role in member.roles):
                continue
            try:
                change = member.add_roles if adds else member.remove_roles
                await change(discord_role, reason=f"Role '{role_name}' {'added' if adds else 'removed'} via admin panel")
            except discord.HTTPException as e:
                logger.error("[Webhook] Failed to %s role %s: %s", "add" if adds else "remove", role_name, e)
                failed.append(role_name)

        logger.info("[Webhook] Discord roles of %s: %s \u2192 %s, failed: %s", discord_id, old_roles, new_roles, failed or "none")
        return web.json_response({"success": not failed, "failed": failed})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Role change bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Role change error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)
