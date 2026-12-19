from decimal import Decimal
from typing import TYPE_CHECKING

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from core.validators import validate_hex_color, validate_image_file


class Category(models.Model):
    name = models.CharField("Назва категорії", max_length=100, unique=True)
    slug = models.SlugField("Slug", max_length=100, unique=True)
    order = models.PositiveIntegerField("Порядок сортування", default=0)

    class Meta:
        verbose_name = _("category")
        verbose_name_plural = _("categories")
        ordering = ("order", "name")

    def __str__(self) -> str:
        return self.name


class Tag(models.Model):
    name = models.CharField("Назва тегу", max_length=50, unique=True)
    badge_color = models.CharField(
        "Колір бейджа (HEX)",
        max_length=20,
        default="#f4c73f",
        validators=[validate_hex_color],
    )

    class Meta:
        verbose_name = _("tag")
        verbose_name_plural = _("tags")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class Dish(models.Model):
    class Spiciness(models.IntegerChoices):
        NONE = 0, "Без гостроти"
        MILD = 1, "Пікантне"
        HOT = 2, "Гостре"

    title = models.CharField("Назва страви", max_length=200)
    slug = models.SlugField("Slug", max_length=200, unique=True)
    description = models.TextField("Опис", blank=True)
    price = models.DecimalField(
        "Ціна ($)",
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    weight_grams = models.PositiveIntegerField(
        "Вага, г",
        default=250,
        validators=[MinValueValidator(1)],
    )
    spiciness = models.PositiveSmallIntegerField(
        "Гострота",
        choices=Spiciness.choices,
        default=Spiciness.NONE,
    )
    is_available = models.BooleanField("У наявності", default=True)
    is_archived = models.BooleanField("Знято з продажу (Архів)", default=False)
    is_chef_special = models.BooleanField("Страва дня / Шеф-рекомендація", default=False)
    image = models.ImageField(
        "Фотографія страви",
        upload_to="dishes/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dishes",
        verbose_name="Категорія",
    )
    if TYPE_CHECKING:
        tags: models.Manager[Tag]
    else:
        tags = models.ManyToManyField(
            Tag,
            blank=True,
            related_name="dishes",
            verbose_name="Теги / Особливості",
        )

    created_at = models.DateTimeField("Створено", auto_now_add=True)
    updated_at = models.DateTimeField("Оновлено", auto_now=True)

    class Meta:
        verbose_name = _("dish")
        verbose_name_plural = _("dishes")
        ordering = ("-is_chef_special", "category", "title")
        constraints = (
            models.CheckConstraint(
                condition=Q(price__gt=Decimal("0.00")),
                name="dish_price_gt_zero",
            ),
            models.CheckConstraint(
                condition=Q(weight_grams__gt=0),
                name="dish_weight_grams_gt_zero",
            ),
        )

    def __str__(self) -> str:
        return f"{self.title} (${self.price})"

    def get_absolute_url(self) -> str:
        return reverse("menu:dish_list")
