from modeltranslation.translator import TranslationOptions, register

from blog.models import AboutPageContent, BlogPost, BlogSection


@register(BlogPost)
class BlogPostTranslationOptions(TranslationOptions):
    fields = ("title", "description", "content", "seo_title", "seo_description")


@register(BlogSection)
class BlogSectionTranslationOptions(TranslationOptions):
    fields = ("subtitle", "body")


@register(AboutPageContent)
class AboutPageContentTranslationOptions(TranslationOptions):
    fields = ("title", "subtitle", "body")
