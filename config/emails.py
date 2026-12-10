"""Email sending via Brevo HTTPS API (port 443, Railway-safe)."""

import base64
import json
import logging
import os
import urllib.error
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
) -> tuple[bool, str]:
    """
    Send email via Brevo HTTPS API (port 443, not blocked by Railway).
    Returns (True, "") if successful, or (False, error_message) otherwise.
    """
    if not api_key or not sender_email or not recipient_list:
        msg = "Missing required Brevo parameters: api_key, sender_email, or recipient_list"
        logger.error(msg)
        return False, msg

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
                body = resp.read().decode("utf-8", errors="replace")
                err = f"Brevo API HTTP {resp.status}: {body}"
                logger.error(err)
                return False, err
            logger.info("Email sent via Brevo API to %s", recipient_list)
            return True, ""
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        err = f"Brevo HTTP {e.code} {e.reason}: {body}"
        logger.error(err)
        return False, err
    except urllib.error.URLError as e:
        err = f"Brevo connection error: {e.reason}"
        logger.error(err)
        return False, err
    except Exception as e:
        err = f"Brevo error: {e}"
        logger.error(err)
        return False, err


def send_email_with_status(
    subject: str,
    recipient_list: list[str],
    template_name: str,
    context: dict[str, Any],
    attachments: list[tuple[str, bytes, str]] | None = None,
    max_retries: int = 3,
) -> tuple[bool, str]:
    """
    Send email synchronously via Brevo HTTPS API (default) or Django SMTP fallback.
    Returns (success, last_error).
    """
    cleaned_recipients = [r.strip() for r in recipient_list if r and r.strip()]
    if not cleaned_recipients:
        err = f"Attempted to send email '{subject}' with no valid recipients"
        logger.warning(err)
        return False, err

    sanitized_subject = clean_email_subject(subject)
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "Savoure <noreply@savoure.example>")

    try:
        html_content = render_to_string(template_name, context)
        text_content = strip_tags(html_content)
    except Exception as e:
        err = f"Failed to render email template '{template_name}': {e}"
        logger.error(err)
        return False, err

    brevo_api_key = getattr(settings, "BREVO_API_KEY", "").strip()
    brevo_sender = (
        getattr(settings, "BREVO_SENDER_EMAIL", "").strip()
        or os.getenv("EMAIL_HOST_USER", "").strip()
    )

    # Try Brevo API first (preferred for Railway)
    if brevo_api_key and brevo_sender:
        last_error = ""
        for attempt in range(1, max_retries + 1):
            success, last_error = send_via_brevo_api(
                api_key=brevo_api_key,
                sender_email=brevo_sender,
                recipient_list=cleaned_recipients,
                subject=sanitized_subject,
                html_content=html_content,
                text_content=text_content,
                attachments=attachments,
            )
            if success:
                return True, ""
            if attempt < max_retries:
                logger.warning("Brevo API attempt %s/%s failed, retrying...", attempt, max_retries)
        logger.error("Brevo API failed after %s attempts: %s", max_retries, last_error)
        return False, last_error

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

        last_error = ""
        for attempt in range(1, max_retries + 1):
            try:
                msg.send(fail_silently=False)
                logger.info(
                    "Email sent via SMTP to %s (attempt %s/%s)",
                    cleaned_recipients,
                    attempt,
                    max_retries,
                )
                return True, ""
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries:
                    logger.warning("SMTP attempt %s/%s failed: %s", attempt, max_retries, e)
        return False, last_error
    except Exception as e:
        err = f"SMTP fallback failed: {e}"
        logger.error(err)
        return False, err


def send_email_sync(
    subject: str,
    recipient_list: list[str],
    template_name: str,
    context: dict[str, Any],
    attachments: list[tuple[str, bytes, str]] | None = None,
    max_retries: int = 3,
) -> bool:
    """Backward-compatible wrapper returning only bool."""
    ok, _ = send_email_with_status(
        subject=subject,
        recipient_list=recipient_list,
        template_name=template_name,
        context=context,
        attachments=attachments,
        max_retries=max_retries,
    )
    return ok
