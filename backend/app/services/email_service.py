"""
Email Service

Handles sending transactional emails via SMTP.
Supports HTML templates for order confirmations, status updates, and disputes.
"""

import asyncio
import logging
import os
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from typing import Callable, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)

# SMTP Configuration
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_FROM_ADDRESS = os.getenv("EMAIL_FROM_ADDRESS", "noreply@infinityboost.me")
EMAIL_FROM_NAME = os.getenv("EMAIL_FROM_NAME", "Infinity Boost")
FRONTEND_URL = os.getenv("FRONTEND_URL", "https://infinityboost.me")

# How long each step of the mail server can take.
TIMEOUT_SECONDS = 10


def is_email_configured() -> bool:
    """Check if email is properly configured."""
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)


def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    text_content: Optional[str] = None
) -> bool:
    """
    Send an email via SMTP.

    Returns True if successful, False otherwise.
    """
    if not is_email_configured():
        logger.debug("SMTP not configured, skipping email")
        return False

    if not to_email:
        logger.debug("No recipient email provided, skipping email")
        return False

    try:
        message = MIMEMultipart("alternative")
        message["Subject"] = subject
        message["From"] = f"{EMAIL_FROM_NAME} <{EMAIL_FROM_ADDRESS}>"
        message["To"] = to_email

        # Plain text fallback
        if text_content:
            part1 = MIMEText(text_content, "plain")
            message.attach(part1)

        # HTML content
        part2 = MIMEText(html_content, "html")
        message.attach(part2)

        # Create secure connection
        context = ssl.create_default_context()

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS) as server:
            server.starttls(context=context)
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(EMAIL_FROM_ADDRESS, to_email, message.as_string())

        logger.info("Email sent to %s: %s", to_email, subject)
        return True

    except smtplib.SMTPException as e:
        logger.warning("Failed to send email to %s: %s", to_email, e)
        return False


# Emails still on their way: asyncio only keeps a weak reference to a task.
on_their_way: set[asyncio.Task] = set()
_a_few_at_once = asyncio.Semaphore(5)


async def _mail(send: Callable[..., bool], message: dict) -> None:
    async with _a_few_at_once:
        try:
            await asyncio.to_thread(send, **message)
        except Exception as e:
            logger.warning("Could not send the email of %s: %s", message.get("order_number"), e)


def mail_soon(send: Callable[..., bool], **message) -> None:
    """An email on its own, with one of the functions below. In a thread: it waits for the mail server, and the whole API
    would wait with it."""
    email = asyncio.create_task(_mail(send, message))
    on_their_way.add(email)
    email.add_done_callback(on_their_way.discard)


# =============================================================================
# Email Templates
# =============================================================================

def get_base_template(content: str, preview_text: str = "") -> str:
    """Wrap content in the base email template."""
    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta http-equiv="X-UA-Compatible" content="IE=edge">
    <title>Infinity Boost</title>
    <!--[if mso]>
    <style type="text/css">
        table {{ border-collapse: collapse; }}
        .button {{ padding: 12px 24px !important; }}
    </style>
    <![endif]-->
</head>
<body style="margin: 0; padding: 0; background-color: #0f0f1a; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;">
    <!-- Preview text -->
    <div style="display: none; max-height: 0; overflow: hidden;">
        {preview_text}
    </div>

    <!-- Main container -->
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #0f0f1a;">
        <tr>
            <td align="center" style="padding: 40px 20px;">
                <!-- Content card -->
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width: 520px; background-color: #1a1a2e; border-radius: 12px; border: 1px solid #2d2d44;">
                    <!-- Header -->
                    <tr>
                        <td style="padding: 32px 32px 24px; text-align: center; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 24px; font-weight: 700;">
                                <span style="color: #d4a017;">Infinity</span>
                                <span style="color: #a78bfa;">Boost</span>
                            </span>
                        </td>
                    </tr>

                    <!-- Body -->
                    <tr>
                        <td style="padding: 32px;">
                            {content}
                        </td>
                    </tr>

                    <!-- Footer -->
                    <tr>
                        <td style="padding: 24px 32px; border-top: 1px solid #2d2d44; text-align: center;">
                            <p style="margin: 0; font-size: 12px; color: #6b7280;">
                                This email was sent by Infinity Boost.<br>
                                <a href="{FRONTEND_URL}" style="color: #d4a017; text-decoration: none;">{FRONTEND_URL.split("://")[-1]}</a>
                            </p>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>
"""


def get_button_html(text: str, url: str, color: str = "#d4a017") -> str:
    """Generate a button for emails."""
    return f"""
    <table role="presentation" cellspacing="0" cellpadding="0" style="margin: 24px auto;">
        <tr>
            <td style="background-color: {color}; border-radius: 6px;">
                <a href="{url}" target="_blank" style="display: inline-block; padding: 12px 28px; color: #000000; text-decoration: none; font-weight: 600; font-size: 14px;">
                    {text}
                </a>
            </td>
        </tr>
    </table>
    """


# =============================================================================
# Email Content Generators
# =============================================================================

def send_order_confirmation(
    to_email: str,
    customer_name: str,
    order_number: str,
    service_name: str,
    total_gold: int,
    character_name: str,
    realm: str
) -> bool:
    """Send order confirmation email."""
    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        Order Confirmed!
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {customer_name}, your order has been received and is awaiting payment.
    </p>

    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #252540; border-radius: 8px; margin-bottom: 24px;">
        <tr>
            <td style="padding: 20px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Order Number</span><br>
                            <span style="font-size: 14px; color: #d4a017; font-weight: 600;">{order_number}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Service</span><br>
                            <span style="font-size: 14px; color: #ffffff;">{service_name}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Character</span><br>
                            <span style="font-size: 14px; color: #ffffff;">{character_name} - {realm}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0;">
                            <span style="font-size: 12px; color: #6b7280;">Total</span><br>
                            <span style="font-size: 18px; color: #d4a017; font-weight: 700;">{total_gold:,}g</span>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>

    <p style="margin: 0 0 8px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Please complete your payment in-game to start your boost.
    </p>

    {get_button_html("View Order", f"{FRONTEND_URL}/dashboard")}
    """

    return send_email(
        to_email=to_email,
        subject=f"Order Confirmed - {order_number}",
        html_content=get_base_template(content, f"Your order {order_number} has been confirmed.")
    )


def send_order_status_update(
    to_email: str,
    customer_name: str,
    order_number: str,
    service_name: str,
    new_status: str
) -> bool:
    """Send order status update email."""
    status_info = {
        "confirmed": {
            "title": "Payment Confirmed",
            "message": "Your payment has been confirmed, so your boost is on its way.",
            "color": "#3b82f6"
        },
        "in_progress": {
            "title": "Boost Started!",
            "message": "Great news! A booster has started working on your order.",
            "color": "#8b5cf6"
        },
        "completed": {
            "title": "Order Completed!",
            "message": "Your boost has been completed successfully. Thank you for choosing Infinity Boost!",
            "color": "#10b981"
        },
        "cancelled": {
            "title": "Order Cancelled",
            "message": "Your order has been cancelled. If you have any questions, please contact support.",
            "color": "#ef4444"
        }
    }

    info = status_info.get(new_status, {
        "title": f"Order {new_status.replace('_', ' ').title()}",
        "message": f"Your order status has been updated to {new_status}.",
        "color": "#6b7280"
    })

    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        {info['title']}
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {customer_name}, {info['message']}
    </p>

    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #252540; border-radius: 8px; margin-bottom: 24px;">
        <tr>
            <td style="padding: 20px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Order</span><br>
                            <span style="font-size: 14px; color: #d4a017; font-weight: 600;">{order_number}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Service</span><br>
                            <span style="font-size: 14px; color: #ffffff;">{service_name}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0;">
                            <span style="font-size: 12px; color: #6b7280;">Status</span><br>
                            <span style="display: inline-block; padding: 4px 12px; background-color: {info['color']}20; color: {info['color']}; border-radius: 4px; font-size: 12px; font-weight: 600;">
                                {new_status.replace('_', ' ').upper()}
                            </span>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>

    {get_button_html("View Order Details", f"{FRONTEND_URL}/dashboard")}
    """

    return send_email(
        to_email=to_email,
        subject=f"{info['title']} - {order_number}",
        html_content=get_base_template(content, f"{info['title']}: {service_name}")
    )


def send_payment_again(to_email: str, customer_name: str, order_number: str, service_name: str, todo: str) -> bool:
    """Send email when an order goes back to wait for its payment."""
    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        Payment Needed Again
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {customer_name}, your order <span style="color: #d4a017; font-weight: 600;">{order_number}</span> ({service_name})
        waits for its payment again. {todo}
    </p>

    {get_button_html("See How to Pay", f"{FRONTEND_URL}/lookup?order={order_number}")}
    """

    return send_email(
        to_email=to_email,
        subject=f"Payment Needed Again - {order_number}",
        html_content=get_base_template(content, f"Order {order_number} waits for its payment again")
    )


def send_booster_assigned(
    to_email: str,
    customer_name: str,
    order_number: str,
    service_name: str,
    booster_name: str
) -> bool:
    """Send email when a booster is assigned to an order."""
    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        Booster Assigned!
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {customer_name}, a booster has been assigned to your order and will begin working on it soon.
    </p>

    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #252540; border-radius: 8px; margin-bottom: 24px;">
        <tr>
            <td style="padding: 20px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Order</span><br>
                            <span style="font-size: 14px; color: #d4a017; font-weight: 600;">{order_number}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Service</span><br>
                            <span style="font-size: 14px; color: #ffffff;">{service_name}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0;">
                            <span style="font-size: 12px; color: #6b7280;">Your Booster</span><br>
                            <span style="font-size: 14px; color: #a78bfa; font-weight: 600;">{booster_name}</span>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>

    <p style="margin: 0 0 8px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        You can track your order progress in your dashboard.
    </p>

    {get_button_html("Track Progress", f"{FRONTEND_URL}/dashboard")}
    """

    return send_email(
        to_email=to_email,
        subject=f"Booster Assigned - {order_number}",
        html_content=get_base_template(content, f"A booster has been assigned to order {order_number}")
    )


def send_dispute_update(
    to_email: str,
    customer_name: str,
    order_number: str,
    dispute_status: str,
    message: Optional[str] = None
) -> bool:
    """Send dispute status update email."""
    status_info = {
        "open": {
            "title": "Dispute Received",
            "description": "We've received your dispute and our team is reviewing it."
        },
        "investigating": {
            "title": "Dispute Under Investigation",
            "description": "Our team is actively investigating your dispute."
        },
        "resolved": {
            "title": "Dispute Resolved",
            "description": "Your dispute has been resolved. Please check the details below."
        },
        "closed": {
            "title": "Dispute Closed",
            "description": "Your dispute has been closed."
        }
    }

    info = status_info.get(dispute_status, {
        "title": f"Dispute {dispute_status.title()}",
        "description": f"Your dispute status has been updated to {dispute_status}."
    })

    message_html = ""
    if message:
        message_html = f"""
        <div style="background-color: #252540; border-left: 3px solid #d4a017; padding: 16px; border-radius: 0 8px 8px 0; margin-bottom: 24px;">
            <p style="margin: 0; font-size: 12px; color: #6b7280; margin-bottom: 8px;">Message from support:</p>
            <p style="margin: 0; font-size: 14px; color: #ffffff; line-height: 1.6;">{message}</p>
        </div>
        """

    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        {info['title']}
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {customer_name}, {info['description']}
    </p>

    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #252540; border-radius: 8px; margin-bottom: 24px;">
        <tr>
            <td style="padding: 20px;">
                <span style="font-size: 12px; color: #6b7280;">Related Order</span><br>
                <span style="font-size: 14px; color: #d4a017; font-weight: 600;">{order_number}</span>
            </td>
        </tr>
    </table>

    {message_html}

    {get_button_html("View Dispute", f"{FRONTEND_URL}/disputes")}
    """

    return send_email(
        to_email=to_email,
        subject=f"{info['title']} - Order {order_number}",
        html_content=get_base_template(content, info['description'])
    )


def send_welcome_email(
    to_email: str,
    username: str
) -> bool:
    """Send welcome email to new users."""
    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        Welcome to Infinity Boost!
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {username}, thanks for joining Infinity Boost! We're excited to have you.
    </p>

    <div style="background-color: #252540; border-radius: 8px; padding: 20px; margin-bottom: 24px;">
        <h2 style="margin: 0 0 16px; font-size: 16px; font-weight: 600; color: #d4a017;">What's Next?</h2>
        <ul style="margin: 0; padding: 0 0 0 20px; color: #9ca3af; font-size: 14px; line-height: 1.8;">
            <li>Browse our <a href="{FRONTEND_URL}/services" style="color: #a78bfa; text-decoration: none;">services</a></li>
            <li>Join our <a href="{get_settings().discord_invite_url}" style="color: #a78bfa; text-decoration: none;">Discord community</a></li>
            <li>Check out the <a href="{FRONTEND_URL}/rewards" style="color: #a78bfa; text-decoration: none;">rewards program</a></li>
        </ul>
    </div>

    {get_button_html("Start Browsing", f"{FRONTEND_URL}/services")}
    """

    return send_email(
        to_email=to_email,
        subject="Welcome to Infinity Boost!",
        html_content=get_base_template(content, "Thanks for joining Infinity Boost!")
    )


def send_price_set_notification(
    to_email: str,
    customer_name: str,
    order_number: str,
    service_name: str,
    total_gold: int
) -> bool:
    """Send email when price is set for an order."""
    content = f"""
    <h1 style="margin: 0 0 16px; font-size: 20px; font-weight: 600; color: #ffffff;">
        Price Set for Your Order
    </h1>
    <p style="margin: 0 0 24px; font-size: 14px; color: #9ca3af; line-height: 1.6;">
        Hi {customer_name}, the price for your order has been set. Please complete the payment to proceed.
    </p>

    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #252540; border-radius: 8px; margin-bottom: 24px;">
        <tr>
            <td style="padding: 20px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Order</span><br>
                            <span style="font-size: 14px; color: #d4a017; font-weight: 600;">{order_number}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; border-bottom: 1px solid #2d2d44;">
                            <span style="font-size: 12px; color: #6b7280;">Service</span><br>
                            <span style="font-size: 14px; color: #ffffff;">{service_name}</span>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0;">
                            <span style="font-size: 12px; color: #6b7280;">Total Price</span><br>
                            <span style="font-size: 24px; color: #d4a017; font-weight: 700;">{total_gold:,}g</span>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>

    {get_button_html("Complete Payment", f"{FRONTEND_URL}/dashboard")}
    """

    return send_email(
        to_email=to_email,
        subject=f"Price Set - {order_number} ({total_gold:,}g)",
        html_content=get_base_template(content, f"Price set for order {order_number}: {total_gold:,}g")
    )
