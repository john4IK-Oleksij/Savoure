"""Email sending via Brevo HTTPS API (port 443, Railway-safe)."""

import base64
import json
import logging
import os
import urllib.request
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)


def clean_email_subject(subject: str) -> str:
    """Prevent Email Header Injection by stripping CR/LF characters."""
    return " ".join(subject.replace("\r", " ").replace("\n", " ").split())[:255]


def send_via_brevo_api(
    api_key: str,
    sender_email: str,
    recipient_list: list[str],
    subject: str,
    html_content: str,
    text_content: str,
    attachments: list[tuple[str, bytes, str]] | None = None,
) -> bool:
    """
    Send email via Brevo HTTPS API (port 443, not blocked by Railway).
    Returns True if successful, False otherwise.
    """
    if not api_key or not sender_email or not recipient_list:
        logger.error("Missing required Brevo parameters: api_key, sender_email, or recipient_list")
        return False

    payload: dict[str, Any] = {
        "sender": {"name": "Savoure", "email": sender_email},
        "to": [{"email": r} for r in recipient_list],
        "subject": subject,
        "htmlContent": html_content,
        "textContent": text_content,
    }

    if attachments:
        payload["attachment"] = [
            {
                "name": filename,
                "content": base64.b64encode(content).decode("ascii"),
            }
            for filename, content, _mimetype in attachments
        ]

    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=data,
            headers={
                "accept": "application/json",
                "api-key": api_key,
                "content-type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status >= 400:
                logger.error(f"Brevo API HTTP {resp.status}: {resp.read().decode()}")
                return False
            logger.info(f"Email sent via Brevo API to {recipient_list}")
            return True
    except urllib.error.HTTPError as e:
        logger.error(f"Brevo HTTP error: {e.code} {e.reason}")
        return False
    except urllib.error.URLError as e:
        logger.error(f"Brevo connection error: {e.reason}")
        return False
    except Exception as e:
        logger.error(f"Brevo error: {e}")
        return False


def send_email_sync(
    subject: str,
    recipient_list: list[str],
    template_name: str,
    context: dict[str, Any],
    attachments: list[tuple[str, bytes, str]] | None = None,
    max_retries: int = 3,
) -> bool:
    """
    Send email synchronously via Brevo HTTPS API (default) or Django SMTP fallback.
    
    Args:
        subject: Email subject
        recipient_list: List of recipient emails
        template_name: Template path (e.g., 'emails/reservation_confirmation.html')
        context: Template context
        attachments: Optional list of (filename, content_bytes, mimetype)
        max_retries: Number of retry attempts
    
    Returns:
        True if sent successfully, False otherwise
    """
    cleaned_recipients = [r.strip() for r in recipient_list if r and r.strip()]
    if not cleaned_recipients:
        logger.warning(f"Attempted to send email '{subject}' with no valid recipients")
        return False

    sanitized_subject = clean_email_subject(subject)
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "Savoure <noreply@savoure.example>")

    try:
        html_content = render_to_string(template_name, context)
        text_content = strip_tags(html_content)
    except Exception as e:
        logger.error(f"Failed to render email template '{template_name}': {e}")
        return False

    brevo_api_key = getattr(settings, "BREVO_API_KEY", "").strip()
    brevo_sender = getattr(settings, "BREVO_SENDER_EMAIL", "").strip() or os.getenv("EMAIL_HOST_USER", "").strip()

    # Try Brevo API first (preferred for Railway)
    if brevo_api_key and brevo_sender:
        for attempt in range(1, max_retries + 1):
            success = send_via_brevo_api(
                api_key=brevo_api_key,
                sender_email=brevo_sender,
                recipient_list=cleaned_recipients,
                subject=sanitized_subject,
                html_content=html_content,
                text_content=text_content,
                attachments=attachments,
            )
            if success:
                return True
            if attempt < max_retries:
                logger.warning(f"Brevo API attempt {attempt}/{max_retries} failed, retrying...")
        logger.error(f"Brevo API failed after {max_retries} attempts")
        return False

    # Fallback to Django SMTP (for local dev or if Brevo not configured)
    logger.info("BREVO_API_KEY not configured, using Django SMTP backend")
    try:
        msg = EmailMultiAlternatives(
            subject=sanitized_subject,
            body=text_content,
            from_email=from_email,
            to=cleaned_recipients,
        )
        msg.attach_alternative(html_content, "text/html")

        if attachments:
            for filename, content, mimetype in attachments:
                msg.attach(filename, content, mimetype)

        for attempt in range(1, max_retries + 1):
            try:
                msg.send(fail_silently=False)
                logger.info(f"Email sent via SMTP to {cleaned_recipients} (attempt {attempt}/{max_retries})")
                return True
            except Exception as e:
                if attempt < max_retries:
                    logger.warning(f"SMTP attempt {attempt}/{max_retries} failed: {e}")
        return False
    except Exception as e:
        logger.error(f"SMTP fallback failed: {e}")
        return False
