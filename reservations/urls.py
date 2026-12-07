from django.urls import path

from reservations import views

app_name = "reservations"

urlpatterns = [
    path("", views.reserve, name="reserve"),
    path(
        "confirm/<uuid:public_id>/<str:token>/",
        views.confirm_reservation,
        name="confirm_reservation",
    ),
    path("contact/", views.contact_submit, name="contact_submit"),
    path("newsletter/", views.newsletter_subscribe, name="newsletter_subscribe"),
]
