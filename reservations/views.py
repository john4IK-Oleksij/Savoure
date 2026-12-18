from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.ratelimit import rate_limit
from reservations.forms import ContactForm, NewsletterForm, ReservationForm
from reservations.models import NewsletterSubscriber
from reservations.services import create_guest_reservation


@rate_limit("reservation_submit", limit=5, window_seconds=60)
def reserve(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = ReservationForm(request.POST)
        if form.is_valid():
            try:
                reservation = create_guest_reservation(
                    name=form.cleaned_data["name"],
                    email=form.cleaned_data["email"],
                    phone=form.cleaned_data["phone"],
                    visit_date=form.cleaned_data["date"],
                    visit_time=form.cleaned_data["time"],
                    guests=form.cleaned_data["guests"],
                    table_number=form.cleaned_data["table_number"],
                    special_request=form.cleaned_data["special_request"],
                    user=request.user,
                    base_url=f"{request.scheme}://{request.get_host()}",
                )
            except ValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)
                return render(
                    request,
                    "reservations/reservation.html",
                    {"form": form, "active_nav": ""},
                )
            d_str = reservation.date.strftime("%d.%m.%Y")
            t_str = reservation.time.strftime("%H:%M")
            t_info = f" (Стіл №{reservation.table_number})" if reservation.table_number else ""
            if reservation.date == date.today():
                messages.warning(
                    request,
                    f"Ваша реєстрація на сьогодні ({d_str} о {t_str}{t_info}) прийнята. "
                    "Перевірте вашу пошту для підтвердження протягом 12 годин, а для вашої "
                    "зручності також зв'яжіться з рестораном напряму.",
                )
            else:
                messages.success(
                    request,
                    f"Дякуємо, {reservation.name}! Бронювання на {d_str} о {t_str}{t_info} "
                    "прийнято. Перевірте вашу пошту для підтвердження протягом 12 годин.",
                )
            return redirect("reservations:reserve")
        else:
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)
    else:
        form = ReservationForm()

    return render(
        request,
        "reservations/reservation.html",
        {"form": form, "active_nav": ""},
    )


@rate_limit("contact_submit", limit=5, window_seconds=60)
def contact_submit(request: HttpRequest) -> HttpResponseRedirect:
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Ваше повідомлення успішно надіслано! Ми зв'яжемося з вами найближчим часом.",
            )
        else:
            messages.error(
                request,
                "Помилка при відправці форми. Перевірте правильність введених даних.",
            )

    referer = request.META.get("HTTP_REFERER")
    if referer and url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return HttpResponseRedirect(referer)
    return redirect("core:home")


@require_POST
@rate_limit("newsletter_subscribe", limit=5, window_seconds=60)
def newsletter_subscribe(request: HttpRequest) -> HttpResponse:
    is_ajax = (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )
    email = request.POST.get("email", "").strip().lower()
    form = NewsletterForm({"email": email})

    if form.is_valid():
        _, created = NewsletterSubscriber.objects.get_or_create(email=email)
        if created:
            msg = "Дякуємо за підписку! Ви успішно приєдналися до спільноти Savoure Privilège."
            status_type = "success"
        else:
            msg = "Цей email уже підписаний на розсилку Savoure."
            status_type = "info"

        if is_ajax:
            return JsonResponse({"status": status_type, "message": msg})
        if status_type == "success":
            messages.success(request, msg)
        else:
            messages.info(request, msg)
    else:
        if email and NewsletterSubscriber.objects.filter(email=email).exists():
            msg = "Цей email уже підписаний на розсилку Savoure."
            if is_ajax:
                return JsonResponse({"status": "info", "message": msg})
            messages.info(request, msg)
        else:
            msg = "Будь ласка, введіть коректну адресу електронної пошти."
            if is_ajax:
                return JsonResponse({"status": "error", "message": msg}, status=400)
            messages.error(request, msg)

    referer = request.META.get("HTTP_REFERER")
    if referer and url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return HttpResponseRedirect(referer)
    return redirect(reverse("core:home"))


def confirm_reservation(request: HttpRequest, public_id: object, token: str) -> HttpResponse:
    """Confirm a guest's self-booked table reservation via signed 12-hour email token."""
    import uuid

    from reservations.services import confirm_reservation_by_token

    uid = public_id if isinstance(public_id, uuid.UUID) else uuid.UUID(str(public_id))
    ok, msg = confirm_reservation_by_token(uid, token)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect("reservations:reserve")


def manage_reservation(request: HttpRequest, public_id: object, token: str) -> HttpResponse:
    """Allow an anonymous guest to view and cancel their own reservation via a signed link."""
    import uuid

    from django.core.exceptions import PermissionDenied

    from reservations.models import Reservation
    from reservations.services import verify_management_token

    uid = public_id if isinstance(public_id, uuid.UUID) else uuid.UUID(str(public_id))
    if not verify_management_token(uid, token):
        raise PermissionDenied("Недійсне або прострочене посилання керування бронюванням.")

    reservation = Reservation.objects.filter(public_id=uid).first()
    if reservation is None:
        raise PermissionDenied("Бронювання не знайдено.")

    can_cancel = reservation.status in Reservation.ACTIVE_STATUSES
    return render(
        request,
        "reservations/manage.html",
        {
            "reservation": reservation,
            "token": token,
            "can_cancel": can_cancel,
        },
    )


@require_POST
def cancel_reservation(request: HttpRequest, public_id: object, token: str) -> HttpResponse:
    """Atomically cancel an anonymous guest's reservation after explicit modal confirmation."""
    import uuid

    from django.core.exceptions import PermissionDenied

    from reservations.services import (
        cancel_reservation_by_management_token,
        verify_management_token,
    )

    uid = public_id if isinstance(public_id, uuid.UUID) else uuid.UUID(str(public_id))
    if not verify_management_token(uid, token):
        raise PermissionDenied("Недійсне або прострочене посилання керування бронюванням.")

    ok, msg = cancel_reservation_by_management_token(uid, token)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect(
        reverse(
            "reservations:manage_reservation",
            kwargs={"public_id": uid, "token": token},
        )
    )
