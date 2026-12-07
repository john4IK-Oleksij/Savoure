from django.conf import settings
from django.db import models
from django.urls import reverse

from core.validators import validate_image_file


class BlogPost(models.Model):
    class Category(models.TextChoices):
        NEWS = "news", "Новини"
        DID_YOU_KNOW = "did_you_know", "А ви знали?.."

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
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blog_posts",
        verbose_name="Автор",
    )
    is_published = models.BooleanField("Опубліковано", default=True)
    published_at = models.DateField("Дата публікації")

    created_at = models.DateTimeField("Створено", auto_now_add=True)
    updated_at = models.DateTimeField("Оновлено", auto_now=True)

    class Meta:
        verbose_name = "стаття блогу"
        verbose_name_plural = "статті блогу"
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
        verbose_name = "контент «Про нас»"
        verbose_name_plural = "контент «Про нас»"

    def __str__(self) -> str:
        return self.title
