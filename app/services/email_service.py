from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class EmailDeliveryResult:
    status: str  # sent | skipped | failed
    provider: str
    detail: str | None = None


def _snapshot_summary(snapshot: dict[str, Any]) -> str:
    kind = snapshot.get("kind")
    if kind == "flight":
        route = f"{snapshot.get('origin', '?')} -> {snapshot.get('destination', '?')}"
        dates = snapshot.get("departure_date") or snapshot.get("dates") or ""
        if snapshot.get("return_date"):
            dates = f"{dates} to {snapshot.get('return_date')}"
        price = snapshot.get("price")
        currency = snapshot.get("currency", "USD")
        extra = " ".join(str(x) for x in (snapshot.get("airlines") or []) if x)
        return f"Flight {route} | {dates} | {extra} | Total: {price} {currency}".strip()
    if kind == "hotel":
        name = snapshot.get("name") or "Hotel"
        dates = f"{snapshot.get('check_in_date', '')} to {snapshot.get('check_out_date', '')}".strip()
        total = snapshot.get("total_price") or snapshot.get("price_per_night")
        currency = snapshot.get("currency", "USD")
        return f"Hotel {name} in {snapshot.get('destination', '?')} | {dates} | Total: {total} {currency}".strip()
    # generic fallback
    return "Offer: " + ", ".join(f"{k}={v}" for k, v in snapshot.items() if k != "raw")


def _build_messages(*, booking: dict[str, Any], settings: Settings) -> tuple[str, str, str]:
    ref = booking["reference_code"]
    kind = booking["booking_type"].title()
    subject = f"[DEMO BOOKING] {kind} confirmed ({ref})"
    summary = _snapshot_summary(booking.get("offer_snapshot") or {})
    cancel_url = f"{settings.app_public_base_url.rstrip('/')}/api/bookings/{ref}/cancel"
    text = (
        f"[DEMO BOOKING]\n\n"
        f"Your demo {booking['booking_type']} booking is confirmed.\n"
        f"Reference: {ref}\n"
        f"Traveler: {booking['traveler_name']}\n"
        f"Email: {booking['user_email']}\n"
        f"Status: {booking['status']}\n"
        f"Summary: {summary}\n"
        f"Total: {booking['total_price']} {booking['currency']}\n\n"
        f"This is a demo booking only. No real payment was collected and no real ticket/hotel reservation was made.\n"
        f"To cancel this demo booking, send a POST request to: {cancel_url}\n"
    )
    html = f"""
    <html><body>
      <h2>[DEMO BOOKING] {kind} confirmed</h2>
      <p>Your demo {booking['booking_type']} booking is confirmed. No real payment was collected.</p>
      <ul>
        <li><strong>Reference:</strong> {ref}</li>
        <li><strong>Traveler:</strong> {booking['traveler_name']}</li>
        <li><strong>Email:</strong> {booking['user_email']}</li>
        <li><strong>Status:</strong> {booking['status']}</li>
        <li><strong>Summary:</strong> {summary}</li>
        <li><strong>Total:</strong> {booking['total_price']} {booking['currency']}</li>
      </ul>
      <p>This is a demo booking only. No real ticket/hotel reservation was made.</p>
      <p>Cancel: POST <a href="{cancel_url}">{cancel_url}</a></p>
    </body></html>
    """.strip()
    return subject, text, html


async def _send_sendgrid(*, subject: str, text: str, html: str, to_email: str, settings: Settings) -> None:
    assert settings.sendgrid_api_key is not None
    from_email = settings.email_from or settings.smtp_from
    if not from_email:
        raise RuntimeError("EMAIL_FROM/SMTP_FROM is required for SendGrid.")
    payload = {
        "personalizations": [{"to": [{"email": to_email}]}],
        "from": {"email": from_email, "name": settings.email_from_name},
        "subject": subject,
        "content": [
            {"type": "text/plain", "value": text},
            {"type": "text/html", "value": html},
        ],
    }
    if settings.email_reply_to:
        payload["reply_to"] = {"email": settings.email_reply_to}
    headers = {
        "Authorization": f"Bearer {settings.sendgrid_api_key.get_secret_value()}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post("https://api.sendgrid.com/v3/mail/send", headers=headers, json=payload)
    if resp.status_code >= 300:
        raise RuntimeError(f"sendgrid_error:{resp.status_code}")


def _send_smtp(*, subject: str, text: str, html: str, to_email: str, settings: Settings) -> None:
    host = settings.smtp_host
    from_email = settings.smtp_from or settings.email_from
    if not host or not from_email:
        raise RuntimeError("SMTP is not configured.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email
    if settings.email_reply_to:
        msg["Reply-To"] = settings.email_reply_to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")

    with smtplib.SMTP(host, settings.smtp_port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user and settings.smtp_pass:
            server.login(settings.smtp_user, settings.smtp_pass.get_secret_value())
        server.send_message(msg)


async def send_demo_booking_confirmation(booking: dict[str, Any], *, settings: Settings | None = None) -> EmailDeliveryResult:
    settings = settings or get_settings()
    subject, text, html = _build_messages(booking=booking, settings=settings)
    to_email = booking["user_email"]

    if settings.sendgrid_api_key and (settings.email_from or settings.smtp_from):
        try:
            await _send_sendgrid(subject=subject, text=text, html=html, to_email=to_email, settings=settings)
            return EmailDeliveryResult(status="sent", provider="sendgrid")
        except Exception as exc:  # noqa: BLE001
            logger.warning("SendGrid email send failed (%s).", type(exc).__name__)
            return EmailDeliveryResult(status="failed", provider="sendgrid", detail=type(exc).__name__)

    if settings.smtp_host and (settings.smtp_from or settings.email_from):
        try:
            _send_smtp(subject=subject, text=text, html=html, to_email=to_email, settings=settings)
            return EmailDeliveryResult(status="sent", provider="smtp")
        except Exception as exc:  # noqa: BLE001
            logger.warning("SMTP email send failed (%s).", type(exc).__name__)
            return EmailDeliveryResult(status="failed", provider="smtp", detail=type(exc).__name__)

    if settings.booking_email_fallback_to_console:
        logger.info("[DEMO BOOKING EMAIL]\n%s", text)
        return EmailDeliveryResult(status="sent", provider="console")

    return EmailDeliveryResult(status="skipped", provider="none", detail="No email provider configured.")
