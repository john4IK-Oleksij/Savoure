from django.urls import path

from core import staff_views, views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("location/", views.findus, name="findus"),
    path("privacy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
    # Staff Portal
    path("staff/login/", staff_views.staff_login_view, name="staff_login"),
    path("staff/logout/", staff_views.staff_logout_view, name="staff_logout"),
    path("staff/manager/", staff_views.manager_dashboard, name="manager_dashboard"),
    path(
        "staff/manager/reservations/<int:pk>/status/",
        staff_views.manager_reservation_action,
        name="manager_reservation_action",
    ),
    path(
        "staff/manager/reservations/phone/",
        staff_views.manager_create_phone_reservation,
        name="manager_create_phone_reservation",
    ),
    path(
        "staff/manager/contacts/<int:pk>/process/",
        staff_views.manager_contact_process,
        name="manager_contact_process",
    ),
    path(
        "staff/manager/staff/create/",
        staff_views.manager_staff_create,
        name="manager_staff_create",
    ),
    path(
        "staff/manager/staff/<int:profile_id>/toggle-block/",
        staff_views.manager_staff_toggle_block,
        name="manager_staff_toggle_block",
    ),
]
