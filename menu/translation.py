from modeltranslation.translator import TranslationOptions, register

from menu.models import Category, Dish, Tag


@register(Category)
class CategoryTranslationOptions(TranslationOptions):
    fields = ("name",)


@register(Tag)
class TagTranslationOptions(TranslationOptions):
    fields = ("name",)


@register(Dish)
class DishTranslationOptions(TranslationOptions):
    fields = ("title", "description")
