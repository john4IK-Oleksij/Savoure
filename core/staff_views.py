from datetime import date, datetime, time
from datetime import timezone as dt_timezone
from typing import Any

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.models import SecurityAuditLog, UserProfile
from core.ratelimit import rate_limit
from reservations.models import ContactMessage, Reservation
from reservations.services import expire_stale_reservations

User = get_user_model()

MANAGER_SUBORDINATE_ROLES: tuple[str, ...] = (
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.CONTENT_MANAGER,
)


def _redirect_for_role(role: str) -> HttpResponse:
    if role in UserProfile.BACKSTAGE_ROLES:
        return redirect("/backstage/")
    if role == UserProfile.Role.MANAGER:
        return redirect("core:manager_dashboard")
    if role in (UserProfile.Role.CHEF, UserProfile.Role.SOUS_CHEF):
        return redirect("core:kitchen_dashboard")
    if role == UserProfile.Role.CONTENT_MANAGER:
        return redirect("core:content_dashboard")
    if role == UserProfile.Role.GUEST:
        return redirect("core:guest_cabinet")
    return redirect("core:home")


@rate_limit("staff_login", limit=5, window_seconds=60)
def staff_login_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        profile = getattr(request.user, "profile", None)
        if profile and not profile.is_blocked:
            return _redirect_for_role(profile.role)

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)

        if user is None:
            SecurityAuditLog.objects.create(
                action="staff_login_failed",
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"username": username[:150]},
            )
            messages.error(request, "Невірний логін або пароль.")
            return render(request, "staff/login.html", {"username": username})

        profile = getattr(user, "profile", None)
        if profile is None:
            SecurityAuditLog.objects.create(
                actor=user,
                action="staff_login_missing_profile",
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"username": username[:150]},
            )
            messages.error(
                request,
                "Профіль ролі для цього акаунта не налаштовано. Зверніться до адміністратора.",
            )
            return render(request, "staff/login.html", {"username": username})

        if profile.is_blocked or not user.is_active:
            SecurityAuditLog.objects.create(
                actor=user,
                action="blocked_user_login_attempt",
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            messages.error(request, "Ваш акаунт заблоковано. Зверніться до менеджера.")
            return render(request, "staff/login.html", {"username": username})

        login(request, user)
        SecurityAuditLog.objects.create(
            actor=user,
            action="staff_login_success",
            ip_address=request.META.get("REMOTE_ADDR"),
            details={"role": profile.role},
        )
        messages.success(request, f"Вітаємо, {user.get_username()}!")
        return _redirect_for_role(profile.role)

    return render(request, "staff/login.html")


@require_POST
def staff_logout_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        SecurityAuditLog.objects.create(
            actor=request.user,
            action="staff_logout",
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        logout(request)
        messages.success(request, "Ви успішно вийшли з кабінету.")
    return redirect("core:home")


@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_dashboard(request: HttpRequest) -> HttpResponse:
    expire_stale_reservations()

    q = request.GET.get("q", "").strip()
    date_filter = request.GET.get("date", "").strip()
    status_filter = request.GET.get("status", "").strip()
    source_filter = request.GET.get("source", "").strip()

    parsed_date: date | None = None
    if date_filter:
        try:
            parsed_date = date.fromisoformat(date_filter)
        except ValueError:
            messages.warning(request, "Некоректний формат дати фільтра. Показано всі дати.")
            date_filter = ""

    reservations_qs = Reservation.objects.all()
    if q:
        reservations_qs = reservations_qs.filter(
            Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q)
        )
    if parsed_date is not None:
        reservations_qs = reservations_qs.filter(date=parsed_date)
    if status_filter:
        reservations_qs = reservations_qs.filter(status=status_filter)
    if source_filter:
        reservations_qs = reservations_qs.filter(source=source_filter)

    subordinate_profiles = UserProfile.objects.select_related("user", "appointed_by").filter(
        role__in=MANAGER_SUBORDINATE_ROLES
    )
    guest_profiles = UserProfile.objects.select_related("user").filter(
        role=UserProfile.Role.GUEST,
        is_blocked=False,
    )
    contacts = ContactMessage.objects.all()[:30]

    plan_date = parsed_date if parsed_date is not None else date.today()
    confirmed_tables = list(
        Reservation.objects.filter(
            date=plan_date,
            table_number__isnull=False,
            status=Reservation.Status.CONFIRMED,
        ).values_list("table_number", flat=True)
    )
    pending_tables = list(
        Reservation.objects.filter(
            date=plan_date,
            table_number__isnull=False,
            status__in=(
                Reservation.Status.HOLD,
                Reservation.Status.AWAITING_CONFIRMATION,
                Reservation.Status.PENDING,
            ),
        ).values_list("table_number", flat=True)
    )
    booked_tables = list(set(confirmed_tables) | set(pending_tables))

    context: dict[str, Any] = {
        "reservations": reservations_qs[:100],
        "q": q,
        "date_filter": date_filter,
        "plan_date": plan_date,
        "booked_tables": booked_tables,
        "confirmed_tables": confirmed_tables,
        "pending_tables": pending_tables,
        "status_filter": status_filter,
        "source_filter": source_filter,
        "status_choices": Reservation.Status.choices,
        "source_choices": [
            (Reservation.Source.WEBSITE_GUEST, "Сайт"),
            (Reservation.Source.MANAGER_PHONE, "Телефон"),
        ],
        "table_choices": Reservation.TABLE_CHOICES,
        "occasion_choices": Reservation.Occasion.choices,
        "contacts": contacts,
        "subordinates": subordinate_profiles,
        "guest_profiles": guest_profiles,
        "subordinate_role_choices": [
            (r, UserProfile.Role(r).label) for r in MANAGER_SUBORDINATE_ROLES
        ],
    }
    return render(request, "staff/manager_dashboard.html", context)


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_reservation_action(request: HttpRequest, pk: int) -> HttpResponse:
    new_status = request.POST.get("status", "").strip()
    allowed_transitions: dict[str, set[str]] = {
        Reservation.Status.HOLD: {
            Reservation.Status.CONFIRMED,
            Reservation.Status.CANCELLED,
        },
        Reservation.Status.AWAITING_CONFIRMATION: {
            Reservation.Status.CONFIRMED,
            Reservation.Status.CANCELLED,
        },
        Reservation.Status.PENDING: {
            Reservation.Status.CONFIRMED,
            Reservation.Status.CANCELLED,
        },
        Reservation.Status.CONFIRMED: {
            Reservation.Status.CANCELLED,
            Reservation.Status.COMPLETED,
        },
    }

    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        previous_status = reservation.status
        if new_status not in allowed_transitions.get(previous_status, set()):
            messages.error(
                request,
                "Недопустимий перехід статусу бронювання "
                f"({previous_status} → {new_status or '—'}).",
            )
            return redirect("core:manager_dashboard")

        reservation.status = new_status
        if new_status == Reservation.Status.CONFIRMED:
            reservation.confirmed_at = datetime.now(dt_timezone.utc)
            reservation.expires_at = None
        reservation.save(update_fields=["status", "confirmed_at", "expires_at", "updated_at"])

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="manager_reservation_status_change",
        target_model="Reservation",
        target_id=str(reservation.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"previous_status": previous_status, "new_status": new_status},
    )
    status_label = reservation.get_status_display()
    messages.success(
        request,
        f"Статус бронювання для {reservation.name} змінено на «{status_label}».",
    )
    return redirect("core:manager_dashboard")


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_create_phone_reservation(request: HttpRequest) -> HttpResponse:
    name = request.POST.get("name", "").strip()
    email = request.POST.get("email", "").strip()
    phone = request.POST.get("phone", "").strip()
    date_str = request.POST.get("date", "").strip()
    time_str = request.POST.get("time", "").strip()
    guests_raw = request.POST.get("guests", "2").strip()
    table_raw = request.POST.get("table_number", "").strip()
    occasion = request.POST.get("occasion", Reservation.Occasion.NONE).strip()
    special_request = request.POST.get("special_request", "").strip()

    if not name or not date_str or not time_str:
        messages.error(request, "Вкажіть ім'я гостя, дату та час візиту.")
        return redirect("core:manager_dashboard")

    try:
        visit_date = date.fromisoformat(date_str)
        visit_time = time.fromisoformat(time_str)
        guests = int(guests_raw)
        table_number = int(table_raw) if table_raw else None
    except ValueError:
        messages.error(request, "Некоректний формат дати, часу або кількості гостей.")
        return redirect("core:manager_dashboard")

    if not (1 <= guests <= 8):
        messages.error(request, "Кількість гостей має бути від 1 до 8.")
        return redirect("core:manager_dashboard")

    if table_number is not None and not (1 <= table_number <= 12):
        messages.error(request, "Номер столика має бути від 1 до 12.")
        return redirect("core:manager_dashboard")

    if email:
        from django.core.exceptions import ValidationError as DjangoValidationError
        from django.core.validators import validate_email

        try:
            validate_email(email)
        except DjangoValidationError:
            messages.error(request, "Вкажіть коректну адресу електронної пошти.")
            return redirect("core:manager_dashboard")

    try:
        with transaction.atomic():
            from reservations.services import pick_random_free_table

            expire_stale_reservations()
            if table_number is None:
                table_number = pick_random_free_table(visit_date, visit_time)
                if table_number is None:
                    messages.error(request, "На обраний час усі 12 столиків уже зайняті.")
                    return redirect("core:manager_dashboard")

            if table_number is not None:
                conflict = (
                    Reservation.objects.select_for_update()
                    .filter(
                        date=visit_date,
                        time=visit_time,
                        table_number=table_number,
                        status__in=Reservation.ACTIVE_STATUSES,
                    )
                    .exists()
                )
                if conflict:
                    messages.error(request, f"Столик №{table_number} на цей час уже зайнятий.")
                    return redirect("core:manager_dashboard")

            valid_occasion = (
                occasion
                if occasion in Reservation.Occasion.values
                else Reservation.Occasion.NONE
            )
            res = Reservation.objects.create(
                source=Reservation.Source.MANAGER_PHONE,
                name=name,
                email=email,
                phone=phone,
                date=visit_date,
                time=visit_time,
                guests=guests,
                table_number=table_number,
                occasion=valid_occasion,
                special_request=special_request,
                status=Reservation.Status.CONFIRMED,
                confirmed_at=datetime.now(dt_timezone.utc),
                created_by=request.user,
            )
    except IntegrityError:
        messages.error(request, "Столик щойно зайняли. Спробуйте інший.")
        return redirect("core:manager_dashboard")

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="manager_phone_reservation_created",
        target_model="Reservation",
        target_id=str(res.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
    )
    messages.success(
        request,
        f"Бронювання по телефону для {res.name} (Стіл №{res.table_number}) "
        "створено та підтверджено.",
    )
    return redirect("core:manager_dashboard")


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_contact_process(request: HttpRequest, pk: int) -> HttpResponse:
    msg_obj = get_object_or_404(ContactMessage, pk=pk)
    msg_obj.is_processed = True
    msg_obj.handled_by = request.user
    msg_obj.save(update_fields=["is_processed", "handled_by"])
    messages.success(request, f"Звернення від {msg_obj.name} позначено як опрацьоване.")
    return redirect("core:manager_dashboard")


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_staff_create(request: HttpRequest) -> HttpResponse:
    username = request.POST.get("username", "").strip()
    email = request.POST.get("email", "").strip()
    role = request.POST.get("role", "").strip()

    if role not in MANAGER_SUBORDINATE_ROLES:
        SecurityAuditLog.objects.create(
            actor=request.user,
            action="privilege_escalation_attempt",
            target_model="UserProfile",
            target_id=username[:64],
            ip_address=request.META.get("REMOTE_ADDR"),
            details={"attempted_role": role},
        )
        messages.error(request, "Можна призначати лише ролі Chef, Sous-Chef або Content Manager.")
        return redirect("core:manager_dashboard")

    if not username:
        messages.error(request, "Оберіть користувача або вкажіть логін нового працівника.")
        return redirect("core:manager_dashboard")

    existing_user = User.objects.filter(username=username).first()
    if existing_user is not None:
        if existing_user.is_superuser or existing_user.is_staff:
            SecurityAuditLog.objects.create(
                actor=request.user,
                action="privilege_escalation_attempt",
                target_model="User",
                target_id=str(existing_user.pk),
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"reason": "cannot_reassign_privileged_account"},
            )
            messages.error(request, f"Користувач «{username}» має керівну роль.")
            return redirect("core:manager_dashboard")
        existing_profile = getattr(existing_user, "profile", None)
        if existing_profile is None or existing_profile.role == UserProfile.Role.GUEST:
            with transaction.atomic():
                if existing_profile is None:
                    UserProfile.objects.create(
                        user=existing_user,
                        role=role,
                        appointed_by=request.user,
                    )
                else:
                    existing_profile.role = role
                    existing_profile.appointed_by = request.user
                    existing_profile.save(update_fields=["role", "appointed_by", "updated_at"])
            SecurityAuditLog.objects.create(
                actor=request.user,
                action="manager_promoted_guest_to_staff",
                target_model="User",
                target_id=str(existing_user.pk),
                ip_address=request.META.get("REMOTE_ADDR"),
                details={"username": username, "role": role},
            )
            role_label = UserProfile.Role(role).label
            messages.success(
                request,
                f"Користувача «{username}» призначено на роль {role_label}.",
            )
            return redirect("core:manager_dashboard")

        messages.error(request, f"Користувач «{username}» уже має системну роль.")
        return redirect("core:manager_dashboard")

    if not email:
        messages.error(request, "Для створення нового працівника вкажіть Email.")
        return redirect("core:manager_dashboard")

    with transaction.atomic():
        new_user = User.objects.create_user(
            username=username,
            email=email,
            is_staff=False,
            is_superuser=False,
        )
        new_user.set_unusable_password()
        new_user.save(update_fields=["password"])
        UserProfile.objects.create(
            user=new_user,
            role=role,
            appointed_by=request.user,
        )

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="manager_staff_created",
        target_model="User",
        target_id=str(new_user.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"username": username, "role": role},
    )
    role_label = UserProfile.Role(role).label
    messages.success(
        request,
        f"Працівника «{username}» призначено ({role_label}). "
        "Пароль встановлює Tech-Admin або через запрошення.",
    )
    return redirect("core:manager_dashboard")


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_staff_toggle_block(request: HttpRequest, profile_id: int) -> HttpResponse:
    target_profile = get_object_or_404(UserProfile.objects.select_related("user"), pk=profile_id)
    if target_profile.role not in MANAGER_SUBORDINATE_ROLES:
        SecurityAuditLog.objects.create(
            actor=request.user,
            action="privilege_escalation_attempt",
            target_model="UserProfile",
            target_id=str(profile_id),
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        messages.error(request, "Заборонено змінювати статус керівних ролей.")
        return redirect("core:manager_dashboard")

    target_profile.is_blocked = not target_profile.is_blocked
    target_profile.save(update_fields=["is_blocked", "updated_at"])

    if target_profile.is_blocked:
        from core.admin import _revoke_user_sessions

        _revoke_user_sessions(target_profile.user_id)

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="manager_staff_block_toggled",
        target_model="UserProfile",
        target_id=str(target_profile.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"is_blocked": target_profile.is_blocked},
    )
    state_label = "заблоковано" if target_profile.is_blocked else "розблоковано"
    messages.success(request, f"Працівника {target_profile.user.username} {state_label}.")
    return redirect("core:manager_dashboard")


# ==============================================================================
# Kitchen Portal (Chef & Sous-Chef)
# ==============================================================================


@role_required(
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def kitchen_dashboard(request: HttpRequest) -> HttpResponse:
    from menu.models import Category, Dish

    expire_stale_reservations()
    profile: UserProfile = request.user.profile
    is_chef_or_higher = profile.role != UserProfile.Role.SOUS_CHEF

    dishes = Dish.objects.select_related("category").order_by(
        "is_archived", "-is_chef_special", "title"
    )
    categories = Category.objects.all()

    # Read-Only upcoming reservations for kitchen planning (no guest PII or special requests)
    upcoming_reservations = (
        Reservation.objects.filter(
            status__in=(
                Reservation.Status.CONFIRMED,
                Reservation.Status.PENDING,
                Reservation.Status.AWAITING_CONFIRMATION,
            )
        )
        .only("id", "date", "time", "guests", "occasion", "table_number", "status")
        .order_by("date", "time")[:50]
    )
    total_upcoming_guests = sum(r.guests for r in upcoming_reservations)

    sous_chefs = (
        UserProfile.objects.select_related("user").filter(role=UserProfile.Role.SOUS_CHEF)
        if is_chef_or_higher
        else UserProfile.objects.none()
    )

    today_booked_tables = list(
        Reservation.objects.filter(
            date=date.today(),
            table_number__isnull=False,
            status__in=Reservation.ACTIVE_STATUSES,
        ).values_list("table_number", flat=True)
    )

    return render(
        request,
        "staff/kitchen_dashboard.html",
        {
            "dishes": dishes,
            "categories": categories,
            "upcoming_reservations": upcoming_reservations,
            "total_upcoming_guests": total_upcoming_guests,
            "is_chef_or_higher": is_chef_or_higher,
            "sous_chefs": sous_chefs,
            "today_booked_tables": today_booked_tables,
            "plan_date": date.today(),
        },
    )


@require_POST
@role_required(
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def kitchen_dish_create(request: HttpRequest) -> HttpResponse:
    from decimal import Decimal, InvalidOperation

    from django.utils.text import slugify

    from core.validators import validate_image_file
    from menu.models import Category, Dish

    title_en = request.POST.get("title_en", "").strip()
    title_uk = request.POST.get("title_uk", "").strip()
    desc_en = request.POST.get("description_en", "").strip()
    desc_uk = request.POST.get("description_uk", "").strip()
    price_raw = request.POST.get("price", "").strip()
    weight_raw = request.POST.get("weight_grams", "250").strip()
    category_id = request.POST.get("category", "").strip()
    image_file = request.FILES.get("image")

    if not title_en or not price_raw:
        messages.error(request, "Вкажіть назву страви (EN) та ціну.")
        return redirect("core:kitchen_dashboard")

    try:
        price = Decimal(price_raw)
        weight = int(weight_raw)
        if price <= 0 or weight <= 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        messages.error(request, "Ціна та вага мають бути додатними числами.")
        return redirect("core:kitchen_dashboard")

    if image_file is not None:
        try:
            validate_image_file(image_file)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect("core:kitchen_dashboard")

    base_slug = slugify(title_en) or "dish"
    slug = base_slug
    counter = 1
    while Dish.objects.filter(slug=slug).exists():
        counter += 1
        slug = f"{base_slug}-{counter}"

    category = Category.objects.filter(pk=category_id).first() if category_id else None
    dish = Dish.objects.create(
        title=title_en,
        title_en=title_en,
        title_uk=title_uk or title_en,
        description=desc_en,
        description_en=desc_en,
        description_uk=desc_uk or desc_en,
        slug=slug,
        price=price,
        weight_grams=weight,
        category=category,
        image=image_file,
    )
    messages.success(request, f"Страву «{dish.title}» додано до меню.")
    return redirect("core:kitchen_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def kitchen_toggle_special(request: HttpRequest, pk: int) -> HttpResponse:
    from menu.models import Dish

    dish = get_object_or_404(Dish, pk=pk)
    dish.is_chef_special = not dish.is_chef_special
    dish.save(update_fields=["is_chef_special", "updated_at"])
    state = "увімкнено" if dish.is_chef_special else "вимкнено"
    messages.success(request, f"«Страва дня» для «{dish.title}» {state}.")
    return redirect("core:kitchen_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CHEF,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def kitchen_toggle_available(request: HttpRequest, pk: int) -> HttpResponse:
    from menu.models import Dish

    dish = get_object_or_404(Dish, pk=pk)
    dish.is_available = not dish.is_available
    dish.save(update_fields=["is_available", "updated_at"])
    state = "повернуто в наявність" if dish.is_available else "поставлено на стоп-лист"
    messages.success(request, f"Страву «{dish.title}» {state}.")
    return redirect("core:kitchen_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CHEF,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def kitchen_toggle_archive(request: HttpRequest, pk: int) -> HttpResponse:
    from menu.models import Dish

    dish = get_object_or_404(Dish, pk=pk)
    dish.is_archived = not dish.is_archived
    dish.save(update_fields=["is_archived", "updated_at"])
    state = "знято з продажу (архів)" if dish.is_archived else "повернуто в меню"
    messages.success(request, f"Страву «{dish.title}» {state}.")
    return redirect("core:kitchen_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CHEF,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def chef_appoint_sous_chef(request: HttpRequest) -> HttpResponse:
    username = request.POST.get("username", "").strip()
    email = request.POST.get("email", "").strip()

    if not username or not email:
        messages.error(request, "Вкажіть логін та email для нового Су-шефа.")
        return redirect("core:kitchen_dashboard")

    from django.core.validators import validate_email

    try:
        validate_email(email)
    except ValidationError:
        messages.error(request, "Вкажіть коректну адресу електронної пошти.")
        return redirect("core:kitchen_dashboard")

    if User.objects.filter(username=username).exists():
        messages.error(request, f"Користувач «{username}» уже існує.")
        return redirect("core:kitchen_dashboard")

    with transaction.atomic():
        new_user = User.objects.create_user(
            username=username,
            email=email,
            is_staff=False,
            is_superuser=False,
        )
        new_user.set_unusable_password()
        new_user.save(update_fields=["password"])
        UserProfile.objects.create(
            user=new_user,
            role=UserProfile.Role.SOUS_CHEF,
            appointed_by=request.user,
        )

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="chef_appointed_sous_chef",
        target_model="User",
        target_id=str(new_user.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"username": username},
    )
    messages.success(
        request,
        f"Су-шефа «{username}» призначено. Пароль задає Tech-Admin або через запрошення.",
    )
    return redirect("core:kitchen_dashboard")


# ==============================================================================
# Content Manager Portal & Optional Guest Cabinet
# ==============================================================================


@role_required(
    UserProfile.Role.CONTENT_MANAGER,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def content_dashboard(request: HttpRequest) -> HttpResponse:
    from blog.models import AboutPageContent, BlogPost
    from reservations.models import NewsletterSubscriber

    posts = BlogPost.objects.prefetch_related("sections").order_by(
        "-published_at", "-created_at"
    )[:50]
    about_obj = AboutPageContent.objects.first()
    subscribers = NewsletterSubscriber.objects.filter(is_active=True)[:100]

    return render(
        request,
        "staff/content_dashboard.html",
        {
            "posts": posts,
            "about_obj": about_obj,
            "subscribers": subscribers,
            "category_choices": BlogPost.Category.choices,
        },
    )


@require_POST
@role_required(
    UserProfile.Role.CONTENT_MANAGER,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def content_post_create(request: HttpRequest) -> HttpResponse:
    from django.utils.text import slugify

    from blog.models import BlogPost, BlogSection
    from core.validators import validate_image_file

    title_en = request.POST.get("title_en", "").strip()
    title_uk = request.POST.get("title_uk", "").strip()
    category = request.POST.get("category", BlogPost.Category.DID_YOU_KNOW).strip()
    desc_en = request.POST.get("description_en", "").strip()
    desc_uk = request.POST.get("description_uk", "").strip()
    subs_en = request.POST.getlist("section_subtitle_en[]")
    subs_uk = request.POST.getlist("section_subtitle_uk[]")
    bodies_en = request.POST.getlist("section_body_en[]")
    bodies_uk = request.POST.getlist("section_body_uk[]")
    image_file = request.FILES.get("image")

    parsed_sections: list[tuple[str, str, str, str]] = []
    for idx in range(max(len(subs_en), len(bodies_en))):
        s_en = subs_en[idx].strip() if idx < len(subs_en) else ""
        s_uk = subs_uk[idx].strip() if idx < len(subs_uk) else ""
        b_en = bodies_en[idx].strip() if idx < len(bodies_en) else ""
        b_uk = bodies_uk[idx].strip() if idx < len(bodies_uk) else ""
        if s_en and b_en:
            parsed_sections.append((s_en, s_uk or s_en, b_en, b_uk or b_en))

    if not title_en or not parsed_sections:
        messages.error(
            request,
            "Вкажіть заголовок статті та щонайменше один підзаголовок із текстом.",
        )
        return redirect("core:content_dashboard")

    if image_file is not None:
        try:
            validate_image_file(image_file)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect("core:content_dashboard")

    base_slug = slugify(title_en) or "post"
    slug = base_slug
    counter = 1
    while BlogPost.objects.filter(slug=slug).exists():
        counter += 1
        slug = f"{base_slug}-{counter}"

    valid_cat = (
        category if category in BlogPost.Category.values else BlogPost.Category.DID_YOU_KNOW
    )
    first_body_en = parsed_sections[0][2]
    first_body_uk = parsed_sections[0][3]
    with transaction.atomic():
        post = BlogPost.objects.create(
            title=title_en,
            title_en=title_en,
            title_uk=title_uk or title_en,
            slug=slug,
            category=valid_cat,
            description=desc_en,
            description_en=desc_en,
            description_uk=desc_uk or desc_en,
            content=first_body_en,
            content_en=first_body_en,
            content_uk=first_body_uk,
            image=image_file,
            author=request.user,
            is_published=True,
            published_at=date.today(),
        )
        for order_idx, (s_en, s_uk, b_en, b_uk) in enumerate(parsed_sections, start=1):
            BlogSection.objects.create(
                post=post,
                subtitle=s_en,
                subtitle_en=s_en,
                subtitle_uk=s_uk,
                body=b_en,
                body_en=b_en,
                body_uk=b_uk,
                order=order_idx,
            )

    messages.success(request, f"Статтю «{post.title}» опубліковано.")
    return redirect("core:content_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CONTENT_MANAGER,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def content_about_update(request: HttpRequest) -> HttpResponse:
    from blog.models import AboutPageContent

    title_en = request.POST.get("title_en", "").strip() or "About Savoure"
    title_uk = request.POST.get("title_uk", "").strip() or title_en
    body_en = request.POST.get("body_en", "").strip()
    body_uk = request.POST.get("body_uk", "").strip() or body_en

    if not body_en:
        messages.error(request, "Текст сторінки «Про нас» (EN) не може бути порожнім.")
        return redirect("core:content_dashboard")

    about_obj = AboutPageContent.objects.first() or AboutPageContent()
    about_obj.title_en = title_en
    about_obj.title_uk = title_uk
    about_obj.body_en = body_en
    about_obj.body_uk = body_uk
    about_obj.updated_by = request.user
    about_obj.save()

    messages.success(request, "Сторінку «Про нас» оновлено.")
    return redirect("core:content_dashboard")


@rate_limit("guest_register", limit=5, window_seconds=60)
def guest_register_view(request: HttpRequest) -> HttpResponse:
    """Optional registration for restaurant guests (role strictly fixed to GUEST)."""
    if request.user.is_authenticated:
        return redirect("core:guest_cabinet")

    if request.method == "POST":
        raw_name = request.POST.get("username", "").strip()
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")

        ctx = {"username": raw_name, "email": email}
        if not raw_name or not email or not password:
            messages.error(request, "Заповніть ім'я/логін, email та пароль.")
            return render(request, "staff/guest_register.html", ctx)

        import re

        from django.contrib.auth.validators import UnicodeUsernameValidator
        from django.core.validators import validate_email

        name_parts = raw_name.split(None, 1)
        first_name = name_parts[0][:150]
        last_name = name_parts[1][:150] if len(name_parts) > 1 else ""
        username = re.sub(r"\s+", "_", raw_name)[:150]

        try:
            UnicodeUsernameValidator()(username)
        except ValidationError:
            messages.error(
                request,
                "Ім'я/логін може містити лише літери, цифри, пробіли та символи @/./+/-/_.",
            )
            return render(request, "staff/guest_register.html", ctx)

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Вкажіть коректну адресу електронної пошти.")
            return render(request, "staff/guest_register.html", ctx)

        try:
            validate_password(password, user=User(username=username, email=email))
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return render(request, "staff/guest_register.html", ctx)

        if User.objects.filter(username=username).exists():
            messages.error(request, f"Логін «{username}» вже зайнятий.")
            return render(request, "staff/guest_register.html", ctx)

        try:
            with transaction.atomic():
                new_user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    is_staff=False,
                    is_superuser=False,
                )
                UserProfile.objects.create(user=new_user, role=UserProfile.Role.GUEST)
        except IntegrityError:
            messages.error(request, f"Логін «{username}» вже зайнятий.")
            return render(request, "staff/guest_register.html", ctx)

        login(request, new_user)
        messages.success(
            request,
            f"Реєстрація успішна! Ваш логін для входу: {username}. Вітаємо у Savoure.",
        )
        return redirect("core:guest_cabinet")

    return render(request, "staff/guest_register.html")


@role_required(
    UserProfile.Role.GUEST,
    UserProfile.Role.MANAGER,
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.CONTENT_MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def guest_cabinet(request: HttpRequest) -> HttpResponse:
    # Strict IDOR protection: only the logged-in user's own reservations
    my_reservations = Reservation.objects.filter(user=request.user).order_by("-date", "-time")[:50]
    return render(request, "staff/guest_cabinet.html", {"reservations": my_reservations})


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_reservation_edit(request: HttpRequest, pk: int) -> HttpResponse:
    reservation = get_object_or_404(Reservation, pk=pk)
    date_str = request.POST.get("date", "").strip()
    time_str = request.POST.get("time", "").strip()
    guests_raw = request.POST.get("guests", str(reservation.guests)).strip()
    table_raw = request.POST.get("table_number", "").strip()
    occasion = request.POST.get("occasion", reservation.occasion).strip()
    special_request = request.POST.get("special_request", "").strip()

    try:
        visit_date = date.fromisoformat(date_str)
        visit_time = time.fromisoformat(time_str)
        guests = int(guests_raw)
        table_number = int(table_raw) if table_raw else None
    except ValueError:
        messages.error(request, "Некоректний формат дати, часу або кількості гостей.")
        return redirect("core:manager_dashboard")

    if not (1 <= guests <= 8):
        messages.error(request, "Кількість гостей має бути від 1 до 8.")
        return redirect("core:manager_dashboard")

    if table_number is not None and not (1 <= table_number <= 12):
        messages.error(request, "Номер столика має бути від 1 до 12.")
        return redirect("core:manager_dashboard")

    try:
        with transaction.atomic():
            if table_number is not None:
                conflict = (
                    Reservation.objects.select_for_update()
                    .filter(
                        date=visit_date,
                        time=visit_time,
                        table_number=table_number,
                        status__in=Reservation.ACTIVE_STATUSES,
                    )
                    .exclude(pk=reservation.pk)
                    .exists()
                )
                if conflict:
                    messages.error(request, f"Столик №{table_number} на цей час уже зайнятий.")
                    return redirect("core:manager_dashboard")

            reservation.date = visit_date
            reservation.time = visit_time
            reservation.guests = guests
            reservation.table_number = table_number
            reservation.occasion = (
                occasion if occasion in Reservation.Occasion.values else reservation.occasion
            )
            reservation.special_request = special_request
            reservation.save(
                update_fields=[
                    "date",
                    "time",
                    "guests",
                    "table_number",
                    "occasion",
                    "special_request",
                    "updated_at",
                ]
            )
    except IntegrityError:
        messages.error(request, "Столик на цей час уже зайнятий.")
        return redirect("core:manager_dashboard")

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="manager_reservation_edited",
        target_model="Reservation",
        target_id=str(reservation.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"date": date_str, "time": time_str, "table_number": table_number},
    )
    messages.success(request, f"Бронювання для {reservation.name} оновлено.")
    return redirect("core:manager_dashboard")


# ==============================================================================
# Internal Staff Chat + Yellow Unread Counter
# ==============================================================================


@role_required(
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
    UserProfile.Role.MANAGER,
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.CONTENT_MANAGER,
)
def staff_chat_view(request: HttpRequest) -> HttpResponse:
    from core.context_processors import ALL_STAFF_ROLES
    from core.models import StaffMessage, StaffMessageRead

    if request.method == "POST":
        recipient_id = request.POST.get("recipient", "").strip()
        subject = request.POST.get("subject", "").strip()[:200]
        body = request.POST.get("body", "").strip()

        if not body:
            messages.error(request, "Повідомлення не може бути порожнім.")
            return redirect("core:staff_chat")

        if len(body) > 4000:
            messages.error(request, "Повідомлення занадто довге (максимум 4000 символів).")
            return redirect("core:staff_chat")

        recipient_user = None
        if recipient_id:
            try:
                recipient_pk = int(recipient_id)
            except ValueError:
                messages.error(request, "Некоректний ідентифікатор отримувача.")
                return redirect("core:staff_chat")
            if recipient_pk == request.user.pk:
                messages.error(request, "Не можна надсилати особисте повідомлення самому собі.")
                return redirect("core:staff_chat")
            recipient_user = (
                User.objects.filter(
                    pk=recipient_pk,
                    is_active=True,
                    profile__role__in=ALL_STAFF_ROLES,
                    profile__is_blocked=False,
                ).first()
            )
            if recipient_user is None:
                messages.error(request, "Обраного отримувача не знайдено серед персоналу.")
                return redirect("core:staff_chat")

        StaffMessage.objects.create(
            sender=request.user,
            recipient=recipient_user,
            subject=subject,
            body=body,
        )
        messages.success(request, "Повідомлення надіслано.")
        return redirect("core:staff_chat")

    visible_messages = list(
        StaffMessage.objects.select_related("sender", "recipient")
        .filter(
            Q(recipient=request.user)
            | Q(recipient__isnull=True)
            | Q(sender=request.user)
        )
        .order_by("-created_at")[:80]
    )

    # Mark incoming visible messages as read
    incoming_ids = [m.pk for m in visible_messages if m.sender_id != request.user.pk]
    if incoming_ids:
        existing_reads = set(
            StaffMessageRead.objects.filter(
                user=request.user,
                message_id__in=incoming_ids,
            ).values_list("message_id", flat=True)
        )
        new_reads = [
            StaffMessageRead(message_id=mid, user=request.user)
            for mid in incoming_ids
            if mid not in existing_reads
        ]
        if new_reads:
            StaffMessageRead.objects.bulk_create(new_reads, ignore_conflicts=True)

    colleagues = (
        UserProfile.objects.select_related("user")
        .filter(role__in=ALL_STAFF_ROLES, is_blocked=False, user__is_active=True)
        .exclude(user=request.user)
    )

    return render(
        request,
        "staff/chat.html",
        {
            "chat_messages": visible_messages,
            "colleagues": colleagues,
        },
    )


def staff_unread_api(request: HttpRequest) -> HttpResponse:
    from django.http import JsonResponse

    from core.context_processors import ALL_STAFF_ROLES, get_unread_staff_count

    user = request.user
    profile: UserProfile | None = getattr(user, "profile", None) if user.is_authenticated else None
    if (
        not user.is_authenticated
        or not user.is_active
        or profile is None
        or profile.is_blocked
        or profile.role not in ALL_STAFF_ROLES
    ):
        return JsonResponse({"error": "Forbidden"}, status=403)

    return JsonResponse({"unread": get_unread_staff_count(user)})


@require_POST
@role_required(
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def manager_contact_reply(request: HttpRequest, pk: int) -> HttpResponse:
    from reservations.models import EmailOutbox
    from reservations.services import clean_email_subject

    msg_obj = get_object_or_404(ContactMessage, pk=pk)
    reply_text = request.POST.get("reply_text", "").strip()
    if not reply_text:
        messages.error(request, "Введіть текст відповіді гостю.")
        return redirect("core:manager_dashboard")

    with transaction.atomic():
        EmailOutbox.objects.create(
            recipient_email=msg_obj.email,
            subject=clean_email_subject(f"Savoure — Re: Your inquiry ({msg_obj.name})"),
            body_text=(
                f"Hello {msg_obj.name},\n\n"
                f"{reply_text}\n\n"
                f"Best regards,\nSavoure Restaurant Team"
            ),
            status=EmailOutbox.Status.PENDING,
        )
        msg_obj.is_processed = True
        msg_obj.handled_by = request.user
        msg_obj.save(update_fields=["is_processed", "handled_by"])

    SecurityAuditLog.objects.create(
        actor=request.user,
        action="manager_contact_replied",
        target_model="ContactMessage",
        target_id=str(msg_obj.pk),
        ip_address=request.META.get("REMOTE_ADDR"),
    )
    messages.success(
        request,
        f"Відповідь для {msg_obj.name} ({msg_obj.email}) поставлено в чергу відправки, "
        "звернення позначено як опрацьоване.",
    )
    return redirect("core:manager_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CONTENT_MANAGER,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def content_post_edit(request: HttpRequest, pk: int) -> HttpResponse:
    from blog.models import BlogPost

    post = get_object_or_404(BlogPost, pk=pk)
    title_en = request.POST.get("title_en", "").strip()
    title_uk = request.POST.get("title_uk", "").strip()
    category = request.POST.get("category", post.category).strip()
    desc_en = request.POST.get("description_en", "").strip()
    desc_uk = request.POST.get("description_uk", "").strip()
    content_en = request.POST.get("content_en", "").strip()
    content_uk = request.POST.get("content_uk", "").strip()

    if not title_en:
        messages.error(request, "Заголовок статті (EN) не може бути порожнім.")
        return redirect("core:content_dashboard")

    post.title_en = title_en
    post.title_uk = title_uk or title_en
    if category in BlogPost.Category.values:
        post.category = category
    post.description_en = desc_en
    post.description_uk = desc_uk or desc_en
    if content_en:
        post.content_en = content_en
        post.content_uk = content_uk or content_en
    post.save()

    messages.success(request, f"Статтю «{post.title_en}» оновлено.")
    return redirect("core:content_dashboard")


@require_POST
@role_required(
    UserProfile.Role.CONTENT_MANAGER,
    UserProfile.Role.MANAGER,
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
)
def content_post_delete(request: HttpRequest, pk: int) -> HttpResponse:
    from blog.models import BlogPost

    post = get_object_or_404(BlogPost, pk=pk)
    post_id = post.pk
    title = post.title
    post.delete()
    SecurityAuditLog.objects.create(
        actor=request.user,
        action="content_post_deleted",
        target_model="BlogPost",
        target_id=str(post_id),
        ip_address=request.META.get("REMOTE_ADDR"),
        details={"title": title[:200]},
    )
    messages.success(request, f"Статтю «{title}» видалено.")
    return redirect("core:content_dashboard")


@require_POST
@rate_limit("staff_translate", limit=20, window_seconds=60)
@role_required(
    UserProfile.Role.SUPERADMIN,
    UserProfile.Role.TECH_ADMIN,
    UserProfile.Role.MANAGER,
    UserProfile.Role.CHEF,
    UserProfile.Role.SOUS_CHEF,
    UserProfile.Role.CONTENT_MANAGER,
)
def staff_translate_api(request: HttpRequest) -> HttpResponse:
    """Translate one or more EN strings to UK via Google Cloud Translation API (staff-only)."""
    import json

    from django.http import JsonResponse

    from core.translation_service import TranslationServiceError, translate_en_to_uk

    try:
        payload = json.loads(request.body.decode("utf-8"))
        texts = payload.get("texts", [])
        if not isinstance(texts, list) or not texts or len(texts) > 20:
            return JsonResponse(
                {"error": "Передайте від 1 до 20 текстів для перекладу."},
                status=400,
            )
    except (ValueError, TypeError):
        return JsonResponse({"error": "Некоректний JSON-запит."}, status=400)

    try:
        translations = translate_en_to_uk([str(t) for t in texts])
        return JsonResponse({"translations": translations})
    except TranslationServiceError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
