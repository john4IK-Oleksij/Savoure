# Email System Specification — Savoure

**Last Updated:** 2026-12-10  
**Status:** Active  
**Owner:** Development Team

---

## 📋 Algorithm: Email System Structure

**When an agent encounters a task to implement email sending/receiving:**

### **PHASE 1: RESEARCH (BEFORE coding)**

```
QUESTION → VERIFICATION → CONCLUSION
─────────────────────────────────────

1. RESEARCH REQUIREMENTS:
   ├─ When are emails sent?
   │  ├─ On user action (reservation, order)?           → SYNCHRONOUS
   │  ├─ Later, in background?                          → ASYNCHRONOUS
   │  └─ Bulk/scheduled sends?                          → QUEUE + ASYNC
   │
   ├─ What types of emails?
   │  ├─ How many types? (confirmation, notification...)
   │  ├─ With attachments? (PDF, images...)
   │  └─ HTML or plain text?
   │
   └─ What is the deployment platform?
      ├─ Where will it run in production? (Railway, Heroku, AWS...)
      ├─ Or unknown? → Choice: HTTPS API (port 443, universal)

2. VERIFY PLATFORM CONSTRAINTS:
   ├─ Brevo:         HTTPS API ✅  or SMTP (587) ⚠️ on Railway
   ├─ Gmail:         SMTP ⚠️  or Google API ✅
   ├─ SendGrid:      SMTP ✅  or REST API ✅
   ├─ AWS SES:       SMTP ✅  or API ✅
   └─ Unknown?    →  Choice: **HTTPS API** (safest option)

3. ESTABLISH STRATEGY:

   SYNCHRONOUS (user waits for response):
   ┌─────────────────────────────┐
   │ User Action → Email Send    │
   │ (3-5 sec max)               │
   │ ✅ Simpler, no Celery       │
   │ ⚠️  Depends on network      │
   └─────────────────────────────┘

   ASYNCHRONOUS (user doesn't wait):
   ┌─────────────────────────────┐
   │ User Action → DB (Queue)    │
   │ ↓ (instant)                 │
   │ Celery/Worker → Email Send  │
   │ ✅ User not blocked         │
   │ ⚠️ Requires Redis/RabbitMQ   │
   └─────────────────────────────┘
```

---

### **PHASE 2: CODE ARCHITECTURE**

**Regardless of strategy choice, structure must follow:**

```python
# 📁 config/emails.py
# ───────────────────────────────────────────
def send_via_[vendor](api_key, subject, to, body, html, attachments):
    """
    Wrapper for specific provider (Brevo, Gmail, SendGrid...)
    — ONE method for entire system
    — Provider switch = change 1 file
    
    Should:
    - Support retries (3 attempts minimum)
    - Log errors without blocking caller
    - Handle timeouts gracefully
    - Support HTML + text alternatives
    - Support attachments if needed
    """
    if provider == "brevo":
        # HTTPS API call to https://api.brevo.com/v3/smtp/email
    elif provider == "gmail":
        # SMTP call or Gmail API
    elif provider == "sendgrid":
        # SendGrid API call
    # ...


def send_email(template_name, context, to, subject):
    """
    Generic function: render template + select provider
    
    Should:
    - Load from templates/emails/{template_name}
    - Render HTML from context
    - Strip HTML for plain text version
    - Call appropriate send_via_[vendor]()
    - Return success/failure status
    """
    html = render_to_string(template_name, context)
    text = strip_tags(html)
    return send_via_[vendor](...)


# 📁 reservations/models.py
# ────────────────────────────────────────────
class EmailOutbox(Model):
    """
    Queue/log table for ALL emails (even if sync mode)
    
    Purpose:
    - Audit trail of all sent/failed emails
    - Allows retry of failed sends
    - Decouples email trigger from sending
    - Independent of Celery or any background task system
    
    Fields:
    - recipient_email: CharField (email destination)
    - subject: CharField (email subject, max 255 chars)
    - body_text: TextField (plain text version)
    - body_html: TextField (HTML version, optional)
    - from_email: CharField (sender, default from settings)
    - status: CharField (PENDING, SENDING, ACCEPTED, FAILED)
    - sent: BooleanField (shorthand for status == ACCEPTED)
    - attempts: IntegerField (retry counter, max 3)
    - last_error: TextField (error message if failed)
    - created_at: DateTimeField (when queued)
    - sent_at: DateTimeField (when actually sent)
    """
    PENDING = "pending"
    SENDING = "sending"
    ACCEPTED = "accepted"
    FAILED = "failed"
    
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    body_html = models.TextField(blank=True)
    from_email = models.CharField(max_length=255, default=...)
    status = models.CharField(max_length=20, default=PENDING)
    sent = models.BooleanField(default=False)
    attempts = models.IntegerField(default=0)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)


# 📁 reservations/services.py
# ───────────────────────────────────────────
def create_guest_reservation(...) -> Reservation:
    """
    Create reservation WITHOUT sending email directly!
    
    Flow:
    1. Validate input
    2. Create Reservation in DB (atomic)
    3. Create EmailOutbox record (atomic)
    4. RETURN immediately (don't wait for email)
    
    Email sending is DECOUPLED via signal or task.
    """
    with transaction.atomic():
        reservation = Reservation.objects.create(...)
        
        # Render email content
        subject = f"Confirm reservation {date}"
        body_text = f"Hello {name}..."
        body_html = f"<html>...</html>"
        
        # Queue for sending (not send yet!)
        outbox = EmailOutbox.objects.create(
            recipient_email=email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            status=EmailOutbox.PENDING
        )
        # Return BEFORE email is sent
        return reservation


# 📁 reservations/tasks.py (ONLY if ASYNC mode)
# ────────────────────────────────────────────
from celery import shared_task
from config.emails import send_email

@shared_task(bind=True, max_retries=3)
def send_email_from_outbox(self, outbox_id: int) -> str:
    """
    Celery task: async background worker to send email
    
    ONLY created if EMAIL_MODE="async"
    
    Should:
    - Fetch EmailOutbox by ID
    - Call send_email()
    - Update status to ACCEPTED or FAILED
    - Retry with exponential backoff if failed
    - Log all operations
    """
    try:
        outbox = EmailOutbox.objects.get(id=outbox_id)
        if outbox.status == EmailOutbox.ACCEPTED:
            return f"SKIPPED: {outbox_id} already sent"
        
        success = send_email(
            template_name=...,
            context={...},
            to=[outbox.recipient_email],
            subject=outbox.subject
        )
        
        outbox.status = EmailOutbox.ACCEPTED
        outbox.sent = True
        outbox.sent_at = now()
        outbox.save()
        
        return f"SUCCESS: {outbox_id}"
    except Exception as exc:
        outbox.last_error = str(exc)[:1000]
        outbox.attempts += 1
        
        if outbox.attempts >= 3:
            outbox.status = EmailOutbox.FAILED
            outbox.save()
            return f"FAILED: {outbox_id} (max retries)"
        
        outbox.save()
        # Retry with backoff
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))


# 📁 reservations/signals.py (or use post_save signal)
# ──────────────────────────────────────────────────
from django.db.models.signals import post_save
from django.dispatch import receiver

@receiver(post_save, sender=EmailOutbox)
def process_pending_email(sender, instance, created, **kwargs):
    """
    Signal: triggered when EmailOutbox is created
    
    SYNCHRONOUS mode:
    - Call send_email_from_outbox() immediately
    - Block until email is sent
    - User waits 3-5 seconds for confirmation
    
    ASYNCHRONOUS mode:
    - Call send_email_from_outbox.delay()
    - Return immediately
    - Worker sends in background
    """
    if not created or instance.status != EmailOutbox.PENDING:
        return
    
    # Determine mode from settings
    email_mode = settings.EMAIL_MODE  # "sync" or "async"
    
    if email_mode == "sync":
        # SYNCHRONOUS: send immediately, block caller
        send_email_from_outbox(instance.id)
    elif email_mode == "async":
        # ASYNCHRONOUS: queue for Celery worker
        send_email_from_outbox.delay(instance.id)


# 📁 config/settings.py
# ───────────────────────────────────────────
# Email Configuration
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "brevo")
# Options: "brevo", "gmail", "sendgrid", "console" (dev)

EMAIL_MODE = os.getenv("EMAIL_MODE", "sync")
# Options: "sync" (wait for send), "async" (background job)

# Provider-specific credentials
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
BREVO_SENDER_EMAIL = os.getenv("BREVO_SENDER_EMAIL", "")
# -or-
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() in ("true", "1")
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "30"))

# Async-only settings
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "")
# Required only if EMAIL_MODE="async"
```

---

### **PHASE 3: USAGE MODES**

| Scenario | EMAIL_PROVIDER | EMAIL_MODE | Required Files | Infrastructure |
|----------|---|---|---|---|
| **Small project, Railway** | `brevo` | `sync` | emails.py, models.py, services.py, signals.py | ✅ Brevo API key only |
| **Medium, Heroku** | `gmail` | `sync` | emails.py, models.py, services.py, signals.py | ✅ Gmail credentials |
| **Large, bulk sends** | `sendgrid` | `async` | emails.py, models.py, **tasks.py**, services.py, signals.py | ✅ Redis + Celery + SendGrid |
| **Local development** | `console` | `sync` | emails.py (stub) | ✅ Console output only |

---

### **PHASE 4: Pre-Implementation Checklist**

```
Before writing code, VERIFY:
─────────────────────────────
☐ EMAIL_PROVIDER chosen? (brevo, gmail, sendgrid...)
☐ EMAIL_MODE chosen? (sync, async)
☐ If async → Redis running and accessible?
☐ Credentials in .env set? (API keys, SMTP passwords)
☐ Email templates ready? (templates/emails/*.html)
☐ EmailOutbox model migrated to DB?
☐ Signals/tasks connected and tested?

Before deployment, TEST:
────────────────────────
☐ Manually call send_email() → Email arrived?
☐ If async: celery worker running? (python -m celery -A config worker)
☐ Check EmailOutbox: status=ACCEPTED?
☐ Verify retry logic: max 3 attempts?
☐ Check log for errors: grep "EmailOutbox" logs/
☐ Test with invalid email: status=FAILED after 3 retries?
```

---

## 🎯 Key Principles

1. **Decouple email trigger from sending**
   - Create EmailOutbox record immediately (atomic)
   - Send email separately (sync or async)
   - User never waits for email provider

2. **Support both sync and async**
   - Single codebase, switch via settings
   - Signals handle both modes
   - Tasks only created if async needed

3. **Provider-agnostic**
   - Change `config/emails.py` → switch providers
   - Settings determine credentials
   - No hardcoded API keys

4. **Audit trail**
   - Every email logged in EmailOutbox
   - Retry failed sends manually or automatically
   - Troubleshoot via status/error fields

5. **Platform-safe**
   - Use HTTPS API (port 443) if provider unknown
   - SMTP ports (25, 587) often blocked
   - Brevo HTTPS API works on Railway

---

## 📞 Support

For questions about email implementation in future projects:
1. Follow Phase 1: Research requirements + constraints
2. Apply Phase 2: Code architecture template
3. Select Phase 3: Usage mode based on scale
4. Run Phase 4: Verification checklist

**Default safe choice:** Brevo + HTTPS API + sync mode (simplest, works everywhere)
