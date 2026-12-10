from django.urls import path
from django.views.generic.base import RedirectView

from core import staff_views, views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("location/", views.findus, name="findus"),
    path("contact/", RedirectView.as_view(url="/#contact", permanent=False), name="contact"),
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
        "staff/manager/reservations/<int:pk>/edit/",
        staff_views.manager_reservation_edit,
        name="manager_reservation_edit",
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
        "staff/manager/contacts/<int:pk>/reply/",
        staff_views.manager_contact_reply,
        name="manager_contact_reply",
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
    # Kitchen Portal (Chef & Sous-Chef)
    path("staff/kitchen/", staff_views.kitchen_dashboard, name="kitchen_dashboard"),
    path("staff/kitchen/dish/create/", staff_views.kitchen_dish_create, name="kitchen_dish_create"),
    path(
        "staff/kitchen/dish/<int:pk>/special/",
        staff_views.kitchen_toggle_special,
        name="kitchen_toggle_special",
    ),
    path(
        "staff/kitchen/dish/<int:pk>/available/",
        staff_views.kitchen_toggle_available,
        name="kitchen_toggle_available",
    ),
    path(
        "staff/kitchen/dish/<int:pk>/archive/",
        staff_views.kitchen_toggle_archive,
        name="kitchen_toggle_archive",
    ),
    path(
        "staff/kitchen/sous-chef/appoint/",
        staff_views.chef_appoint_sous_chef,
        name="chef_appoint_sous_chef",
    ),
    # Content Manager Portal
    path("staff/content/", staff_views.content_dashboard, name="content_dashboard"),
    path("staff/content/post/create/", staff_views.content_post_create, name="content_post_create"),
    path(
        "staff/content/post/<int:pk>/edit/",
        staff_views.content_post_edit,
        name="content_post_edit",
    ),
    path(
        "staff/content/post/<int:pk>/delete/",
        staff_views.content_post_delete,
        name="content_post_delete",
    ),
    path(
        "staff/content/about/update/",
        staff_views.content_about_update,
        name="content_about_update",
    ),
    # Internal Staff Chat & Translation API
    path("staff/chat/", staff_views.staff_chat_view, name="staff_chat"),
    path("staff/chat/unread-count/", staff_views.staff_unread_api, name="staff_unread_api"),
    path("staff/api/translate/", staff_views.staff_translate_api, name="staff_translate_api"),
    # Optional Guest Registration & Cabinet
    path("guest/register/", staff_views.guest_register_view, name="guest_register"),
    path("guest/cabinet/", staff_views.guest_cabinet, name="guest_cabinet"),
]
