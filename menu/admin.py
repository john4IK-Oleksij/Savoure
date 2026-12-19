from typing import Any

from django import forms
from django.contrib import admin
from django.db import models
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext_lazy as _

from menu.models import Category, Dish, Tag


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin[Category]):
    list_display = ("order", "name", "slug")
    list_display_links = ("name",)
    list_editable = ("order",)
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


TAG_COLOR_CHOICES: tuple[tuple[str, Any], ...] = (
    ("#f4c73f", _("Gold (#f4c73f)")),
    ("#fb923c", _("Orange (#fb923c)")),
    ("#ef4444", _("Red (#ef4444)")),
    ("#fb7185", _("Rose (#fb7185)")),
    ("#4ade80", _("Green (#4ade80)")),
    ("#2dd4bf", _("Teal (#2dd4bf)")),
    ("#38bdf8", _("Blue (#38bdf8)")),
    ("#c084fc", _("Purple (#c084fc)")),
)


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin[Tag]):
    list_display = ("name", "badge_color", "display_preview")
    list_editable = ("badge_color",)
    search_fields = ("name",)

    def formfield_for_dbfield(
        self,
        db_field: models.Field[Any, Any],
        request: HttpRequest,
        **kwargs: Any,
    ) -> forms.Field | None:
        if db_field.name == "badge_color":
            kwargs["widget"] = forms.Select(choices=TAG_COLOR_CHOICES)
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    @admin.display(description=_("Preview"))
    def display_preview(self, obj: Tag) -> SafeString:
        return format_html(
            '<span style="display:inline-block;padding:2px 10px;border-radius:12px;'
            'background:rgba(255,255,255,0.08);color:{};font-weight:600;'
            'border:1px solid {};">{}</span>',
            obj.badge_color,
            obj.badge_color,
            obj.name,
        )


@admin.register(Dish)
class DishAdmin(admin.ModelAdmin[Dish]):
    list_display = (
        "title",
        "category",
        "price",
        "weight_grams",
        "display_spiciness",
        "is_available",
        "is_chef_special",
        "display_tags",
        "display_image",
    )
    list_editable = ("price", "is_available", "is_chef_special")
    list_filter = ("is_available", "is_chef_special", "category", "tags")
    search_fields = ("title", "description", "category__name")
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("created_at", "updated_at")
    formfield_overrides: dict[type[models.Field[Any, Any]], dict[str, Any]] = {
        models.DecimalField: {
            "widget": forms.NumberInput(attrs={"style": "width: 75px;", "step": "0.01"})
        },
    }

    def get_queryset(self, request: HttpRequest) -> QuerySet[Dish]:
        return super().get_queryset(request).prefetch_related("tags", "category")

    fieldsets = (
        (None, {"fields": ("title", "slug", "category", "description", "image")}),
        (_("Attributes & Price"), {"fields": ("price", "weight_grams", "spiciness")}),
        (_("Marketing & Status"), {"fields": ("is_available", "is_chef_special", "tags")}),
        (
            _("System Info"),
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.display(description=_("Spiciness"))
    def display_spiciness(self, obj: Dish) -> str:
        if obj.spiciness == 1:
            return "🌶️"
        if obj.spiciness == 2:
            return "🌶️🌶️"
        return "—"

    @admin.display(description=_("Tags"))
    def display_tags(self, obj: Dish) -> SafeString:
        tags: list[Tag] = list(obj.tags.all())
        if not tags:
            return mark_safe('<span style="color:#718096;">—</span>')
        return format_html_join(
            ", ",
            '<span style="color:{};font-weight:600;">{}</span>',
            ((t.badge_color, t.name) for t in tags),
        )

    @admin.display(description=_("Thumbnail"))
    def display_image(self, obj: Dish) -> SafeString | str:
        if obj.image:
            return format_html(
                '<img src="{}" style="height:45px;width:45px;'
                'border-radius:6px;object-fit:cover;" />',
                obj.image.url,
            )
        return "—"
