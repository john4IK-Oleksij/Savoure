from modeltranslation.translator import TranslationOptions, register

from blog.models import AboutPageContent, BlogPost


@register(BlogPost)
class BlogPostTranslationOptions(TranslationOptions):
    fields = ("title", "description", "content")


@register(AboutPageContent)
class AboutPageContentTranslationOptions(TranslationOptions):
    fields = ("title", "subtitle", "body")
