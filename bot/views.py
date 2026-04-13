import discord
import asyncio
import logging
import re

import aiohttp

from config import Config

_PAYMENT_CODE_RE = re.compile(r"^PAY-[A-Z0-9]{6,20}$")

logger = logging.getLogger(__name__)

# Module-level bot reference — set via set_bot() from main.py
_bot = None


def set_bot(bot_instance):
    global _bot
    _bot = bot_instance


# Feedback button view for order completion
class FeedbackView(discord.ui.View):
    def __init__(self, order_number: str):
        super().__init__(timeout=None)  # Persistent view
        self.order_number = order_number
        # Add link button to leave feedback on web app
        feedback_url = f"{Config.FRONTEND_URL}/lookup?order={order_number}"
        self.add_item(discord.ui.Button(
            label="Leave Feedback",
            style=discord.ButtonStyle.primary,
            emoji="\u2b50",
            url=feedback_url
        ))


# Payout confirmation button for order tickets (DynamicItem survives restarts)
class PayoutConfirmButton(discord.ui.DynamicItem[discord.ui.Button],
                          template=r"payout:confirm:(?P<payment_code>[A-Z0-9\-]+):(?P<uid>\d+)"):
    """Persistent button for boosters to confirm payout receipt in ticket channels."""

    def __init__(self, payment_code: str, booster_discord_id: str = "0"):
        super().__init__(discord.ui.Button(
            label="Confirm Payment Received",
            style=discord.ButtonStyle.success,
            emoji="\u2705",
            custom_id=f"payout:confirm:{payment_code}:{booster_discord_id}",
        ))
        self.payment_code = payment_code
        self.booster_discord_id = booster_discord_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: __import__('re').Match):
        return cls(payment_code=match.group("payment_code"), booster_discord_id=match.group("uid"))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        discord_id = str(interaction.user.id)

        # Client-side auth: only the target booster can confirm
        if discord_id != self.booster_discord_id:
            await interaction.followup.send("This confirmation button is not for you.", ephemeral=True)
            return

        # Validate payment code format before making API call
        if not _PAYMENT_CODE_RE.match(self.payment_code):
            logger.warning("[Payout] Invalid payment code format: %s", self.payment_code)
            await interaction.followup.send(
                "Invalid payment code format. Expected PAY-XXXXXX. Please try `/confirm-payout` instead.",
                ephemeral=True,
            )
            return

        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with _bot.api_client.session.post(
                "/booster-payments/bot/confirm",
                params={"discord_id": discord_id, "payment_code": self.payment_code},
                timeout=timeout,
            ) as resp:
                if resp.status == 429:
                    retry_after = resp.headers.get("Retry-After", "a few seconds")
                    logger.warning("[Payout] Rate limited on confirm for %s (retry-after: %s)", self.payment_code, retry_after)
                    await interaction.followup.send(
                        f"Too many requests. Please wait {retry_after} and try again.",
                        ephemeral=True,
                    )
                    return

                result = await resp.json()
                if resp.status == 200 and result.get("success"):
                    amount = result.get("amount", 0)

                    # Post confirmation embed in ticket
                    confirmed_embed = discord.Embed(
                        title="\u2705 Payout Confirmed",
                        description=f"<@{discord_id}> confirmed receipt of **{amount:,}g** (code: `{self.payment_code}`).",
                        color=discord.Color.green(),
                    )
                    await interaction.channel.send(embed=confirmed_embed)

                    # Disable the button — reconstruct view for DynamicItem compatibility
                    self.item.disabled = True
                    self.item.label = "Payment Confirmed"
                    self.item.emoji = None
                    new_view = discord.ui.View(timeout=None)
                    new_view.add_item(self.item)
                    await interaction.message.edit(view=new_view)

                    await interaction.followup.send("Payment confirmed successfully!", ephemeral=True)
                    logger.info("[Payout] Booster %s confirmed payout %s in ticket", discord_id, self.payment_code)

                    # Check if all payouts for this ticket's orders are confirmed
                    # If so, auto-delete the ticket after 30 seconds (fire-and-forget)
                    all_confirmed = result.get("all_confirmed", False)
                    if all_confirmed:
                        channel = interaction.channel
                        code = self.payment_code

                        async def _deferred_delete():
                            try:
                                close_embed = discord.Embed(
                                    title="\U0001f512 All Payouts Confirmed",
                                    description="All payouts for this order have been confirmed. This ticket will be deleted in 30 seconds.",
                                    color=discord.Color.blue(),
                                )
                                await channel.send(embed=close_embed)
                                await asyncio.sleep(30)
                                await channel.delete(reason="All payouts confirmed")
                                logger.info("[Payout] Auto-deleted ticket after all payouts confirmed for %s", code)
                            except discord.NotFound:
                                logger.info("[Payout] Ticket already deleted for %s", code)
                            except Exception as e:
                                logger.warning("[Payout] Failed to auto-delete ticket: %s", e)

                        asyncio.create_task(_deferred_delete())
                else:
                    error_msg = result.get("error") or result.get("detail") or "Unknown error"
                    await interaction.followup.send(f"Confirmation failed: {error_msg}", ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("[Payout] Confirm button API error: %s", e)
            await interaction.followup.send("Could not reach the server. Please try `/confirm-payout` instead.", ephemeral=True)
        except discord.HTTPException as e:
            logger.error("[Payout] Confirm button Discord error: %s", e, exc_info=True)
            await interaction.followup.send("An error occurred. Please try `/confirm-payout` instead.", ephemeral=True)
        except Exception as e:
            logger.error("[Payout] Confirm button error: %s", e, exc_info=True)
            await interaction.followup.send("An error occurred. Please try `/confirm-payout` instead.", ephemeral=True)


class PayoutConfirmView(discord.ui.View):
    """Wrapper view to attach the DynamicItem PayoutConfirmButton."""
    def __init__(self, payment_code: str, booster_discord_id: str = "0"):
        super().__init__(timeout=None)
        self.add_item(PayoutConfirmButton(payment_code, booster_discord_id))
