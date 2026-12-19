from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from core.validators import validate_image_file


class BlogPost(models.Model):
    class Category(models.TextChoices):
        NEWS = "news", "Новини"
        DID_YOU_KNOW = "did_you_know", "А ви знали?.."

    class TranslationStatus(models.TextChoices):
        NOT_TRANSLATED = "not_translated", "Не перекладено"
        NEEDS_REVIEW = "needs_review", "Очікує перевірки"
        VERIFIED = "verified", "Перевірено"

    title = models.CharField("Заголовок статті", max_length=250)
    slug = models.SlugField("Slug", max_length=250, unique=True)
    category = models.CharField(
        "Рубрика",
        max_length=20,
        choices=Category.choices,
        default=Category.NEWS,
    )
    image = models.ImageField(
        "Головне зображення",
        upload_to="blog/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    description = models.TextField("Короткий анонс / Опис", blank=True)
    content = models.TextField("Повний текст статті", blank=True)
    seo_title = models.CharField("SEO Title", max_length=160, blank=True)
    seo_description = models.CharField("SEO Description", max_length=320, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blog_posts",
        verbose_name="Автор",
    )
    is_published = models.BooleanField("Опубліковано (EN)", default=True)
    is_published_uk = models.BooleanField("Опубліковано (UK)", default=False)
    uk_translation_status = models.CharField(
        "Статус перекладу (UK)",
        max_length=20,
        choices=TranslationStatus.choices,
        default=TranslationStatus.NOT_TRANSLATED,
        db_index=True,
    )
    published_at = models.DateField("Дата публікації")

    created_at = models.DateTimeField("Створено", auto_now_add=True)
    updated_at = models.DateTimeField("Оновлено", auto_now=True)

    class Meta:
        verbose_name = _("blog post")
        verbose_name_plural = _("blog posts")
        ordering = ("-published_at", "-created_at")

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("blog:blog_detail", kwargs={"slug": self.slug})


class AboutPageContent(models.Model):
    title = models.CharField("Заголовок", max_length=200, default="About Savoure")
    subtitle = models.CharField("Підзаголовок", max_length=300, blank=True)
    body = models.TextField("Основний текст")
    image = models.ImageField(
        "Зображення сторінки «Про нас»",
        upload_to="site/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_about_pages",
        verbose_name="Оновив",
    )
    updated_at = models.DateTimeField("Оновлено", auto_now=True)

    class Meta:
        verbose_name = _("About Us content")
        verbose_name_plural = _("About Us content")

    def __str__(self) -> str:
        return self.title


class BlogSection(models.Model):
    """Structured repeatable section (<h3> subtitle + <p> body) for Blog articles."""

    post = models.ForeignKey(
        BlogPost,
        on_delete=models.CASCADE,
        related_name="sections",
        verbose_name="Стаття",
    )
    subtitle = models.CharField("Підзаголовок (H3)", max_length=250)
    body = models.TextField("Текст розділу (P)")
    order = models.PositiveSmallIntegerField("Порядок", default=0)

    class Meta:
        verbose_name = _("article section")
        verbose_name_plural = _("article sections")
        ordering = ("order", "pk")

    def __str__(self) -> str:
        return f"{self.post.title} — {self.subtitle}"
