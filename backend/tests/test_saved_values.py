"""What the API takes has to fit where it is saved: a longer text, a larger number or a null ended in a 500 that said
nothing.

Every text and number of a request that writes is compared with its column. A new one has to say where it is saved.
"""

from __future__ import annotations

import hashlib
import types
import typing
import uuid

import pytest
from fastapi import params
from fastapi.routing import APIRoute
from pydantic import BaseModel, ValidationError
from sqlalchemy import BigInteger, Column, DateTime, Enum, Integer, String, Text, TypeDecorator, Uuid

from app.database import Base
from app.main import app
from app.models.partner import ApiPartner
from tests.test_application_reviews import PARTS, WHO, asks
from tests.test_order_price import CHARACTER, _order
from tests.test_request_bodies import _models

# The table of each body. Its columns have the names of the fields, except the ones in ELSEWHERE.
TABLES = {
    "AdminLinkRequest": "BoosterCharacter", "AdminOrderCreate": "Order", "AdminUserUpdate": "User",
    "AdvertiserApplicationMessageUpdate": "AdvertiserApplication", "AdvertiserApplicationReview": "AdvertiserApplication",
    "AffiliateCreate": "Affiliate",
    # What both ask is saved in the two, whose columns are the same
    "AdvertiserPart": "AdvertiserApplication", "ApplicationForm": "BoosterApplication", "BoosterPart": "BoosterApplication",
    "DiscordApplicationForm": "BoosterApplication", "BoosterApplicationMessageUpdate": "BoosterApplication",
    "BoosterApplicationReview": "BoosterApplication", "BoosterCapacityUpdate": "BoosterCapacity",
    "BotOrderCreate": "Order", "BotOrderUpdate": "Order", "BotProgressCreate": "OrderProgress",
    "BotTransactionCreate": "Transaction", "BundleCreate": "Bundle", "BundleItemCreate": "BundleItem",
    "BundleUpdate": "Bundle", "CharacterLinkRequest": "BoosterCharacter", "CreateOrderRequest": "Order",
    "CreatePartnerRequest": "ApiPartner", "DisputeCreate": "Dispute", "DisputeMessageCreate": "DisputeMessage",
    "DisputeResolve": "Dispute", "EventCreate": "SeasonalEvent", "EventRewardCreate": "EventReward",
    "FlashSaleCreate": "FlashSale", "FlashSaleUpdate": "FlashSale", "GameCreate": "Game", "GameUpdate": "Game",
    "InitiatePaymentRequest": "BoosterPayment",  # and the one of AdvertiserPayment, with the same columns
    "LoyaltyTierConfigUpdateRequest": "CustomerLoyaltyTierConfig", "LoyaltyTierOverrideRequest": "CustomerTierHistory",
    "MilestoneConfigUpdateRequest": "CustomerMilestoneConfig", "OrderCreate": "Order", "PaidBackRequest": "AdvertiserPayment",
    "OrderFavoriteCreate": "OrderFavorite", "OrderTeam": "Order", "OrderUpdate": "Order",
    "OverrideStatusRequest": "Order", "PartialCompletionReviewRequest": "Order", "PartnerCreateOrder": "Order",
    "PushSubscriptionCreate": "PushSubscription", "PushSubscriptionUpdate": "PushSubscription",
    "ReassignBoosterRequest": "Order", "ReceiverCreate": "GoldReceiver", "ReceiverUpdate": "GoldReceiver",
    "ReferralRewardUpdateRequest": "ReferralRewardConfig",
    "ReviewCreate": "Review", "ReviewUpdate": "Review",
    "RaidPriceWrite": "RaidPrice", "RunEdit": "RaidRun", "RunLeader": "RaidSignup", "RunMessage": "RaidRun", "RunMove": "RaidRun",
    "RunSells": "RaidRunPrice", "RunVersion": "RaidRun", "RunWrite": "RaidRun",
    "SeatBuy": "Order", "SeatBuyInDiscord": "Order", "RunSeats": "RaidRun", "RunReport": "RaidRun",
    "RunClose": "RaidRun",
    "ChannelIds": "RaidRun", "LeaderChoice": "RaidSignup", "SignupWrite": "RaidSignup", "SpecChange": "RaidSignup",
    "SLAConfigCreate": "SLAConfig", "SLAConfigUpdate": "SLAConfig", "SavedCharacterCreate": "SavedCharacter",
    "SavedCharacterUpdate": "SavedCharacter", "ServiceCapacityUpdate": "ServiceCapacity", "ServiceCreate": "Service",
    "ServiceOptionCreate": "ServiceOption", "ServiceUpdate": "Service",
    "TierConfigUpdateRequest": "TierConfig", "TierOverrideRequest": "TierHistory",
    "TransactionCreate": "Transaction", "UpdatePartnerRequest": "ApiPartner", "UserSelfUpdate": "User",
}
ELSEWHERE = {
    "MailTicked.sender": "Transaction.mail_sender",
    **{f"{model}.{field}": column for model in ("SeatBuy", "SeatBuyInDiscord") for field, column in (
        ("expected_price", "Order.total_gold"), ("expected_to_pay", "Order.total_gold"), ("referral_code", "AffiliateReferral.referral_code_used"),
    )},
    "SeatBuyInDiscord.discord_username": "User.discord_username", "SeatBuyInDiscord.discord_avatar": "User.discord_avatar",
    "/bot/raids/{number}/seat?discord_id": "User.discord_id",  # their first seat makes their account
    "Objection.objection": "RaidSeat.objection", "SeatReturn.gold": "RaidSeat.to_return", "RunReport.note": "RaidRun.report_note",
    "BotOrderCreate.discord_username": "User.discord_username", "BotOrderCreate.discord_avatar": "User.discord_avatar",
    "BotOrderCreate.discord_id": "User.discord_id", "BotOrderCreate.advertiser_discord_id": "User.discord_id",
    "BotOrderCreate.affiliate_balance": "Order.affiliate_balance_used",
    "BotOrderCreate.loyalty_balance": "Order.loyalty_balance_used", "BotOrderCreate.order_id": "Order.id",
    "BotOrderCreate.service_name": "Order.notes", "BotOrderUpdate.reason": "OrderTransitionHistory.reason",
    "BotTransactionCreate.total_gold": "Order.total_gold", "BotPerson.discord_username": "User.discord_username",
    "BotPerson.discord_avatar": "User.discord_avatar", "BotFriendCode.discord_username": "User.discord_username",
    "BotFriendCode.discord_avatar": "User.discord_avatar",
    "AdminOrderCreate.customer_discord_id": "User.discord_id", "CreateOrderRequest.customer_discord_id": "User.discord_id",
    "CreateOrderRequest.service_name": "Order.notes", "FlagPaymentRequest.reason": "BoosterPayment.notes",
    "BotFlagRequest.reason": "BoosterPayment.notes",
    "OrderCreate.affiliate_balance_amount": "Order.affiliate_balance_used",
    "OrderCreate.loyalty_balance_amount": "Order.loyalty_balance_used",
    "OrderCreate.referral_code": "AffiliateReferral.referral_code_used",
    "OrderUpdate.reason": "OrderTransitionHistory.reason", "OverrideStatusRequest.reason": "OrderTransitionHistory.reason",
    "PartialCompletionReviewRequest.reason": "OrderTransitionHistory.reason",
    "ReassignBoosterRequest.reason": "OrderTransitionHistory.reason",
    "PaymentAltRequest.character_name": "BoosterCharacter.payment_character_name",
    "PaymentAltRequest.character_realm": "BoosterCharacter.payment_character_realm",
    "RejectPaymentRequest.reason": "Order.payment_rejection_reason", "Decision.reason": "Order.payment_rejection_reason",
    "SetCustomCodeRequest.code": "Affiliate.custom_code",
    "ScreenshotMessage.channel_id": "OrderScreenshot.discord_channel_id",
    "ScreenshotMessage.message_id": "OrderScreenshot.discord_message_id",
    "TrackReferralRequest.source": "AffiliateReferral.referral_source", "TransactionCreate.total_gold": "Order.total_gold",
    # What comes in the address of the route, or with a file.
    "/admin/orders/{order_id}/assign?version": "Order.version", "/admin/users/{user_id}/ban?reason": "User.ban_reason",
    "/bot/orders/{order_number}/progress/picture?booster_discord_id": "User.discord_id",
    "/bot/orders/{order_number}/progress/picture?message": "OrderProgress.message",
    "/bot/orders/{order_number}/progress/picture?progress_percent": "OrderProgress.progress_percent",
    "/customer/favorites/{favorite_id}/reorder?notes": "Order.notes",
    "/operations/disputes/{dispute_id}/evidence?description": "DisputeEvidence.description",
    "/orders/{order_id}/screenshots?caption": "OrderScreenshot.caption",
}
NOT_SAVED = {
    # They say who or what to look for.
    "BotOrderUpdate.booster_discord_id", "BotFriendCode.code", "/customer/referral/apply?code",
    "/bot/orders/{order_number}?admin_discord_id", "BotTransactionCreate.booster_discord_id", "TransactionCreate.booster_discord_id",
    "AssignmentBotRequest.discord_id", "PaidFromDiscord.discord_id", "BotProgressCreate.booster_discord_id", "BotReceipt.code", "BotReceipt.discord_id",
    "BotFlagRequest.discord_id", "BotFlagRequest.payment_code",
    "BotTrackingUpdate.discord_id", "BotTransactionCreate.order_number", "CharacterVerifyRequest.character_name",
    "CharacterVerifyRequest.character_realm", "CharacterVerifyRequest.discord_id", "CharacterVerifyRequest.faction",
    "CharacterVerifyRequest.region", "ConfirmPaymentRequest.payment_code", "InviteBoostersBody.invited_by_discord_id",
    "LogoutRequest.refresh_token", "LogoutRequest.push_endpoint", "NewLeaderBody.booster_discord_id", "NewLeaderBody.changed_by_discord_id",
    "PartnerCreateOrder.customer_discord_id", "PaymentAltRequest.discord_id", "Receipt.code", "RefreshRequest.refresh_token",
    "RemoveBoosterBody.booster_discord_id", "RemoveBoosterBody.removed_by_discord_id", "RollBotRequest.discord_id",
    "StartOrderBody.lead_discord_id", "TrackReferralRequest.code", "TransactionCreate.order_number",
    "/auth/discord?code", "/auth/discord?redirect_uri", "/auth/discord?state",
    "/booster-payments/bot/confirm?discord_id", "/booster-payments/bot/confirm?payment_code",
    "/bot/advertiser-applications/{app_id}/review?admin_discord_id",
    "/bot/booster-applications/{app_id}/review?admin_discord_id", "/push/unsubscribe?endpoint",
    "OpenTicket.channel_id", "OpenTicket.order_number", "PastedInDiscord.discord_id", "LeaderChoice.discord_id",
    *(f"/bot/raids/{{number}}/{what}?discord_id" for what in (
        "signup", "withdraw", "leader", "boosters/{booster_id}/accept", "boosters/{booster_id}/decline", "boosters/{booster_id}/spec",
        "seats", "move", "cancel", "seat/price", "seat/cancel", "seat/absent", "seat/wrong", "start", "report", "wrong", "closing", "close",
    )),
    # A code of the addon, which is not saved: what is inside is looked at one by one (test_addon_codes.py)
    "Pasted.code", "PastedInDiscord.code", "MailTicked.code", "MailTicked.at", "MailTicked.arrived_before", "MailTicked.copper",
    "ArrivedTicked.character",
    # They are compared with what is saved, and another one is refused or changes nothing.
    "OrderCreate.expected_price", "OrderCreate.expected_to_pay", "BotOrderCreate.expected_to_pay", "SendRefund.amount",
    "BotOrderUpdate.deleted_channel_id", "RunStart.payments_seen", "ConfirmPayment.payment_code", "TransactionCreate.payment_code",
    "BotTransactionCreate.payment_code", "BotTransactionCreate.arrived_before", "TransactionCreate.arrived_before",
    "ConfirmPayment.left", "CreateOrderRequest.expected_price", "PaidBackRequest.had",
    # A step is one of a list, which their routes look at.
    "BotTrackingUpdate.step", "LiveTrackingUpdate.step",
    # How many minutes from now.
    "ExtendTimeoutRequest.minutes", "StartRollBotRequest.roll_duration_minutes", "StartRollRequest.roll_duration_minutes",
}
# Their column only takes some values, and the route looks at them: test_what_the_routes_look_at asks for them.
CHECKED_BY_THE_ROUTE = {
    "BotOrderCreate.faction": "horse", "BotOrderCreate.region": "moon", "BotOrderCreate.scheduled_for": "tomorrow",
    "BotOrderCreate.service_id": "no-id", "BotOrderCreate.total_gold": -(2**63) - 1, "BotOrderUpdate.status": "lost",
    "BotTransactionCreate.payment_method": "owed", "BotTransactionCreate.type": "gift",
}
# A null of these bodies never reaches a column that needs a value: their routes read it as something that was not sent,
# or refuse it. The others save what they are sent.
NULL_IS_NOT_SAVED = {
    "AdminOrderCreate", "BotOrderCreate", "BotOrderUpdate", "BotTransactionCreate", "BundleUpdate",
    "FlashSaleUpdate", "LoyaltyTierConfigUpdateRequest", "MilestoneConfigUpdateRequest", "OrderCreate", "OrderUpdate",
    "OverrideStatusRequest", "PartialCompletionReviewRequest", "PushSubscriptionUpdate", "RaidPriceWrite", "ReassignBoosterRequest",
    "RunEdit", "RunSells", "RunWrite", "RunReport", "LeaderChoice", "SeatBuy", "SeatBuyInDiscord",
    "ReviewUpdate", "SLAConfigUpdate", "TierConfigUpdateRequest", "TransactionCreate", "UpdatePartnerRequest",
    "UserSelfUpdate",
}

MAPPED = {mapper.class_.__name__: mapper.class_.__table__.columns for mapper in Base.registry.mappers}
# The beginning of what each text can be: a word, a number, or the address of a page or of a push service.
STARTS = ("a", "1", "https://raider.io/", "https://www.warcraftlogs.com/", "https://example.com/",
          "https://fcm.googleapis.com/fcm/send/")


def _taken_as(annotation) -> set[type]:
    """What a field can be, without what is inside of a list or an object."""
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _taken_as(typing.get_args(annotation)[0])
    if origin in (typing.Union, types.UnionType):
        return set().union(*map(_taken_as, typing.get_args(annotation)))
    return {origin or annotation}


def _kept_in_body(model: type[BaseModel], field: str, value) -> list:
    """What this body keeps of the value, cut or as it came. Nothing if it refuses it."""
    body = model.model_construct()
    body.__dict__.clear()  # a rule of the whole body only sees this field
    body.__dict__[field] = model  # anything that no request can bring
    try:
        model.__pydantic_validator__.validate_assignment(body, field, value)
    except (ValidationError, AttributeError):
        pass  # it is refused, and the field is left as it was, or a rule of the whole body looks for the others
    kept = getattr(body, field)
    return [] if kept is model else [kept]


def _kept_in_address(parameter, value) -> list:
    kept, refused = parameter.validate(value, {}, loc=("query",))
    return [] if refused else [kept]


WRITING = [route for route in app.routes if isinstance(route, APIRoute) and route.methods - {"GET", "HEAD"}]
BODIES = {
    model.__name__: model
    for route in WRITING for body in route.dependant.body_params for model in _models(body.field_info.annotation)
}


def _form_fields(route: APIRoute) -> list:
    """The texts and numbers that come with a file."""
    return [field for field in route.dependant.body_params if isinstance(field.field_info, params.Form)]


def _inputs() -> dict[str, typing.Callable]:
    """Each text and number that a request can write, with what is kept of a value."""
    found = {}
    for model in BODIES.values():
        for name, field in model.model_fields.items():
            if _taken_as(field.annotation) & {str, int}:
                found[f"{model.__name__}.{name}"] = lambda value, model=model, name=name: _kept_in_body(model, name, value)
    for route in WRITING:
        for parameter in (*route.dependant.query_params, *_form_fields(route)):
            if _taken_as(parameter.field_info.annotation) & {str, int}:
                found[f"{route.path}?{parameter.name}"] = lambda value, parameter=parameter: _kept_in_address(parameter, value)
    return found


INPUTS = _inputs()


def _column(name: str) -> Column | None:
    if name in ELSEWHERE:
        table, _, column = ELSEWHERE[name].partition(".")
        return MAPPED[table][column]
    model, _, field = name.partition(".")
    return MAPPED[TABLES[model]].get(field) if model in TABLES else None


def test_every_text_and_number_says_where_it_is_saved():
    assert len(INPUTS) > 250  # it does look at them, and takes what is right
    assert INPUTS["SavedCharacterUpdate.name"]("Thrall") == INPUTS["ServiceCreate.name"]("Thrall") == ["Thrall"]
    assert [name for name in INPUTS if name not in NOT_SAVED and _column(name) is None] == []


@pytest.mark.parametrize("name", [name for name in INPUTS if name not in NOT_SAVED])
def test_what_is_taken_fits_where_it_is_saved(name):
    column, take = _column(name), INPUTS[name]
    kept_as = column.type.impl if isinstance(column.type, TypeDecorator) else column.type  # what the database has

    if isinstance(kept_as, (DateTime, Enum, Uuid)):
        assert take("nothing") == [] or name in CHECKED_BY_THE_ROUTE, f"{column} does not take any text"
    elif isinstance(kept_as, String) and not isinstance(kept_as, Text):
        longest = kept_as.length
        kept = [text for start in STARTS for text in take(start + start[-1] * longest)]
        assert [len(text) for text in kept if len(text) > longest] == [], f"{column} takes {longest} characters"
    elif isinstance(kept_as, Integer):
        limit = 2 ** (63 if isinstance(kept_as, BigInteger) else 31)
        assert take(limit) == [], f"{column} takes less than {limit}"
        assert take(-limit - 1) == [] or name in CHECKED_BY_THE_ROUTE, f"{column} takes {-limit} or more"
    else:
        assert isinstance(kept_as, Text), kept_as  # it has no limit


def test_a_null_is_refused_where_a_value_is_needed():
    taken = [
        f"{name}.{field}" for name, model in BODIES.items() if name not in NULL_IS_NOT_SAVED for field in model.model_fields
        if (column := _column(f"{name}.{field}")) is not None and not column.nullable
        and _kept_in_body(model, field, None) == [None]
    ]
    assert taken == []


@pytest.mark.parametrize("name, value", CHECKED_BY_THE_ROUTE.items())
async def test_what_the_routes_look_at(name, value, bot_client, customer_client, db_session, test_service):
    model, _, field = name.partition(".")
    bought = (await _order(customer_client, test_service)).json()["order_number"]
    method, path, body = {
        "BotOrderCreate": ("POST", "/bot/orders", {
            **CHARACTER, "discord_id": "900000000000000777", "discord_username": "New", "service_name": "Nobody sells this",
            "total_gold": 1000,
        }),
        "BotOrderUpdate": ("PATCH", f"/bot/orders/{bought}", {}),
        "BotTransactionCreate": ("POST", "/bot/transactions", {
            "order_number": bought, "gold_amount": 1, "character_received": "Tester", "realm_received": "Silvermoon",
            "confirmed_by_discord_id": "900000000000100003",
        }),
    }[model]

    refused = await bot_client.request(method, path, json={**body, field: value})

    assert refused.status_code in (400, 422) and refused.json()["detail"], refused.text


# --------------------------------------------------------------------- what somebody reads instead of the 500


async def test_the_form_of_a_bundle_says_what_does_not_fit(admin_client, test_service):
    bundle = {
        "name": "Weekly pack", "description": "Two runs", "discount_type": "flat", "discount_value": 10, "price_eu": 500,
        "service_items": [{"service_id": str(test_service.id), "quantity": 3}],
    }
    saved = await admin_client.post("/marketing/bundles", json=bundle)
    assert saved.status_code == 200, saved.text
    path = f"/marketing/bundles/{saved.json()['id']}"

    for wrong, field, reason in (
        ({"name": "x" * 101}, "name", "String should have at most 100 characters"),
        ({"price_eu": 10**10}, "price_eu", "Input should be less than or equal to 999999999"),
        ({"discount_value": 10**10}, "discount_value", "Input should be less than or equal to 999999999"),
    ):
        for refused in (
            await admin_client.post("/marketing/bundles", json={**bundle, **wrong}), await admin_client.put(path, json=wrong),
        ):
            [problem] = refused.json()["detail"]
            assert (refused.status_code, problem["loc"][-1], problem["msg"]) == (422, field, reason)


async def test_a_bundle_only_has_services_and_a_game_that_exist(admin_client, test_service):
    """Somebody can delete one while the form is open."""
    bundle = {
        "name": "Weekly pack", "description": "Two runs", "discount_type": "flat", "discount_value": 10,
        "service_items": [{"service_id": str(test_service.id)}],
    }
    path = f"/marketing/bundles/{(await admin_client.post('/marketing/bundles', json=bundle)).json()['id']}"
    gone = str(uuid.uuid4())

    for wrong, reason in (
        ({"service_items": [{"service_id": str(test_service.id)}, {"service_id": gone}]},
         "A service of this bundle no longer exists. Load the page again to see the ones that do"),
        ({"game_id": gone}, "The game of this bundle no longer exists. Load the page again to see the ones that do"),
    ):
        for refused in (
            await admin_client.post("/marketing/bundles", json={**bundle, **wrong}), await admin_client.put(path, json=wrong),
        ):
            assert (refused.status_code, refused.json()["detail"]) == (400, reason)


@pytest.mark.parametrize("path, body, fields", [
    ("/services", {"name": "Key", "category": "MYTHIC_PLUS", "description": "In time", "price_eu": 100}, (
        "name", "category", "description", "price_eu", "price_us", "price_kr", "price_tw", "is_active", "sort_order",
    )),
    ("/games", {"name": "Retail", "slug": "retail-two"}, ("name", "slug", "is_active", "sort_order", "currency_name")),
    ("/customer/characters", {"name": "Thrall", "realm": "Illidan", "region": "eu", "faction": "horde"}, (
        "name", "realm", "region", "faction", "is_default",
    )),
], ids=lambda value: value if isinstance(value, str) else "")
async def test_an_edit_says_what_cannot_be_empty(admin_client, path, body, fields):
    created = await admin_client.post(path, json=body)
    assert created.status_code in (200, 201), created.text
    path = f"{path}/{created.json()['id']}"
    method = "PUT" if path.startswith(("/services", "/games")) else "PATCH"

    for field in fields:
        refused = await admin_client.request(method, path, json={field: None})
        assert (refused.status_code, refused.json()["detail"][0]["loc"]) == (422, ["body", field])
    assert (await admin_client.request(method, path, json={"name": "Another"})).json()["name"] == "Another"


async def test_an_admin_cannot_leave_a_user_without_what_they_need(admin_client, customer_user):
    path = f"/admin/users/{customer_user.id}"

    for field in ("role", "is_available", "advertiser_tier", "email_order_updates"):
        refused = await admin_client.patch(path, json={field: None})
        assert (refused.status_code, refused.json()["detail"][0]["loc"]) == (422, ["body", field])
    assert (await admin_client.patch(path, json={"battle_tag": None})).status_code == 200


async def test_a_partner_has_to_say_the_faction(client, db_session, customer_user, test_service):
    db_session.add(ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"a-partner").hexdigest(), permissions=["orders:create"],
    ))
    await db_session.commit()
    order = {
        **CHARACTER, "customer_discord_id": customer_user.discord_id, "service_id": str(test_service.id),
    }

    async def send(body):
        return await client.post("/partner/orders", headers={"X-Partner-Key": "a-partner"}, json=body)

    for faction in ({}, {"faction": None}):
        refused = await send({**{name: value for name, value in order.items() if name != "faction"}, **faction})
        assert (refused.status_code, refused.json()["detail"][0]["loc"]) == (422, ["body", "faction"])
    assert (await send(order)).status_code == 201


async def test_a_roll_does_not_last_for_centuries(admin_client):
    refused = await admin_client.post(f"/orders/{uuid.uuid4()}/start-roll", json={"roll_duration_minutes": 10**12})

    assert refused.status_code == 422


# ------------------------------------------------------------------------------------------ the links of an application


@pytest.mark.parametrize("field, link", [
    ("raiderio_url", "https://raider.io/characters/eu/malganis/Thrall?a=1&b=2"), ("raiderio_url", "HTTPS://www.Raider.io:443/x"),
    ("warcraftlogs_url", "https://classic.warcraftlogs.com/character/id/1"), ("raiderio_url", None), ("raiderio_url", ""),
    ("raiderio_url", "raider.io:443/characters/eu/malganis/Thrall"),
])
async def test_a_link_of_the_site_is_taken(field, link, bot_client):
    assert (await _applies_with(bot_client, field, link)).status_code == 200


@pytest.mark.parametrize("field, link", [
    ("raiderio_url", "https://armory.test\\@raider.io/x"), ("raiderio_url", "https://armory.test\\.raider.io/x"),
    ("raiderio_url", "https://somebody@raider.io/x"), ("raiderio_url", "https://raider.io@armory.test/x"), ("raiderio_url", "https://raider.io:80x/x"),
    ("warcraftlogs_url", "https://armory.test\\@www.warcraftlogs.com/x"), ("warcraftlogs_url", "https://armory.test/warcraftlogs.com"),
    ("raiderio_url", "armory.test\\@raider.io/x"), ("warcraftlogs_url", "somebody@www.warcraftlogs.com/x"),
])
async def test_a_link_is_of_the_site_for_a_browser_too(field, link, bot_client):
    """The staff reads it under the name of that site, and opens it."""
    refused = await _applies_with(bot_client, field, link)

    site = {"raiderio_url": "raider.io", "warcraftlogs_url": "warcraftlogs.com"}[field]
    assert refused.status_code == 422 and f"URL domain must be one of: {site}" in refused.text, refused.text


async def _applies_with(bot_client, field: str, link: str | None):
    return await bot_client.post("/bot/applications", json={
        **WHO, "discord_id": "300000000000000001", **asks("booster", booster={**PARTS["booster"], field: link})})
