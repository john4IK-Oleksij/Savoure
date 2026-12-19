from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

from blog.models import AboutPageContent, BlogPost, BlogSection
from core.translation_service import TranslationServiceError, translate_en_to_uk


class BlogSectionInline(admin.TabularInline[BlogSection, BlogPost]):
    model = BlogSection
    extra = 0
    fields = ("order", "subtitle_en", "body_en", "subtitle_uk", "body_uk")


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin[BlogPost]):
    inlines = (BlogSectionInline,)
    list_display = (
        "title_en",
        "category",
        "published_at",
        "is_published",
        "is_published_uk",
        "uk_translation_status",
    )
    list_editable = ("is_published", "is_published_uk")
    list_filter = ("category", "is_published", "is_published_uk", "uk_translation_status")
    search_fields = ("title_en", "title_uk", "description_en", "content_en")
    prepopulated_fields = {"slug": ("title_en",)}
    readonly_fields = ("created_at", "updated_at")
    actions = ("translate_to_ukrainian", "mark_uk_verified_and_publish")

    fieldsets = (
        (_("General"), {"fields": ("slug", "category", "image", "author", "published_at")}),
        (
            _("English — Original"),
            {"fields": ("title_en", "description_en", "content_en")},
        ),
        (
            _("Ukrainian — Translation (review)"),
            {"fields": ("title_uk", "description_uk", "content_uk")},
        ),
        (
            "SEO (EN / UK)",
            {
                "fields": (
                    "seo_title_en",
                    "seo_description_en",
                    "seo_title_uk",
                    "seo_description_uk",
                ),
                "classes": ("collapse",),
            },
        ),
        (
            _("Independent publishing & translation status"),
            {"fields": ("is_published", "is_published_uk", "uk_translation_status")},
        ),
        (
            _("System Info"),
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.action(description=_("🌐 Translate to Ukrainian (Google Translate)"))
    def translate_to_ukrainian(
        self,
        request: HttpRequest,
        queryset: QuerySet[BlogPost],
    ) -> None:
        translated_count = 0
        skipped_verified = 0

        for post in queryset.prefetch_related("sections"):
            # Protect manually verified Ukrainian translations from accidental overwrite
            if post.uk_translation_status == BlogPost.TranslationStatus.VERIFIED:
                skipped_verified += 1
                continue

            fields_to_translate = [
                post.title_en or post.title or "",
                post.description_en or "",
                post.content_en or "",
                post.seo_title_en or "",
                post.seo_description_en or "",
            ]
            sections = list(post.sections.all())
            for sec in sections:
                fields_to_translate.append(sec.subtitle_en or "")
                fields_to_translate.append(sec.body_en or "")

            non_empty_indices = [i for i, val in enumerate(fields_to_translate) if val.strip()]
            if not non_empty_indices:
                continue

            try:
                results = translate_en_to_uk([fields_to_translate[i] for i in non_empty_indices])
            except TranslationServiceError as exc:
                self.message_user(request, str(exc), level=messages.ERROR)
                return

            translated_map = dict(zip(non_empty_indices, results, strict=False))
            post.title_uk = translated_map.get(0, post.title_uk)
            post.description_uk = translated_map.get(1, post.description_uk)
            post.content_uk = translated_map.get(2, post.content_uk)
            post.seo_title_uk = translated_map.get(3, post.seo_title_uk)
            post.seo_description_uk = translated_map.get(4, post.seo_description_uk)
            post.uk_translation_status = BlogPost.TranslationStatus.NEEDS_REVIEW
            post.save()

            offset = 5
            for sec in sections:
                if offset in translated_map:
                    sec.subtitle_uk = translated_map[offset]
                if (offset + 1) in translated_map:
                    sec.body_uk = translated_map[offset + 1]
                sec.save(update_fields=["subtitle_uk", "body_uk"])
                offset += 2

            translated_count += 1

        if translated_count:
            self.message_user(
                request,
                f"Перекладено {translated_count} ст. (статус: «Очікує перевірки»). "
                "Перевірте український текст перед публікацією.",
                level=messages.SUCCESS,
            )
        if skipped_verified:
            self.message_user(
                request,
                f"Пропущено {skipped_verified} ст., оскільки їхній переклад вже має статус "
                "«Перевірено» (захист від перезапису).",
                level=messages.WARNING,
            )

    @admin.action(description=_("✅ Mark UK translation verified and publish"))
    def mark_uk_verified_and_publish(
        self,
        request: HttpRequest,
        queryset: QuerySet[BlogPost],
    ) -> None:
        updated = queryset.update(
            uk_translation_status=BlogPost.TranslationStatus.VERIFIED,
            is_published_uk=True,
        )
        self.message_user(
            request,
            f"Опубліковано українську версію для {updated} ст. (статус: «Перевірено»).",
            level=messages.SUCCESS,
        )


@admin.register(AboutPageContent)
class AboutPageContentAdmin(admin.ModelAdmin[AboutPageContent]):
    list_display = ("title_en", "title_uk", "updated_at", "updated_by")
