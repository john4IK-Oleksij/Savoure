from typing import Any

from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import get_language

from blog.models import BlogPost


def _published_posts_for_current_lang() -> Any:
    qs = BlogPost.objects.prefetch_related("sections")
    if (get_language() or "en").startswith("uk"):
        return qs.filter(is_published_uk=True)
    return qs.filter(is_published=True)


def blog_list(request: HttpRequest) -> HttpResponse:
    category = request.GET.get("category", "").strip()
    posts_list = _published_posts_for_current_lang()
    if category == BlogPost.Category.DID_YOU_KNOW:
        posts_list = posts_list.filter(category=BlogPost.Category.DID_YOU_KNOW)
        active_nav = "blog"
    else:
        posts_list = posts_list.filter(category=BlogPost.Category.NEWS)
        active_nav = "news"

    posts_list = posts_list.order_by("-published_at", "-created_at")
    paginator = Paginator(posts_list, 6)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context: dict[str, Any] = {
        "active_nav": active_nav,
        "category_filter": category,
        "is_did_you_know": category == BlogPost.Category.DID_YOU_KNOW,
        "page_obj": page_obj,
        "posts": page_obj.object_list,
    }
    return render(request, "blog/blog.html", context)


def blog_detail(request: HttpRequest, slug: str) -> HttpResponse:
    published_qs = _published_posts_for_current_lang()
    post = get_object_or_404(published_qs, slug=slug)
    recent_posts = published_qs.exclude(id=post.id)[:3]

    context: dict[str, Any] = {
        "active_nav": "blog" if post.category == BlogPost.Category.DID_YOU_KNOW else "news",
        "post": post,
        "sections": post.sections.all(),
        "recent_posts": recent_posts,
    }
    return render(request, "blog/detail.html", context)
