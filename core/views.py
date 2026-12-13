from pathlib import Path

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from blog.models import BlogPost
from menu.models import Dish
from reservations.forms import ContactForm

_APPROVED_MEDIA_DIRS: frozenset[str] = frozenset({"dishes", "blog", "site"})
_ALLOWED_MEDIA_CONTENT_TYPES: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def _safe_image_response(candidate: Path, root: Path) -> HttpResponse | None:
    """Return a hardened FileResponse if candidate is a regular non-symlink image inside root."""
    try:
        root_resolved = root.resolve(strict=True)
    except OSError:
        return None

    # Reject symlinks anywhere along the relative path
    if candidate.is_symlink():
        return None
    for parent in candidate.parents:
        if parent == root:
            break
        if parent.is_symlink():
            return None

    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None

    if not resolved.is_relative_to(root_resolved) or not resolved.is_file():
        return None

    content_type = _ALLOWED_MEDIA_CONTENT_TYPES.get(resolved.suffix.lower())
    if not content_type:
        return None

    from django.http import FileResponse

    response = FileResponse(resolved.open("rb"), content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response


def serve_media_with_fallback(request: HttpRequest, path: str) -> HttpResponse:
    """
    Hardened public media endpoint (spec-security-infra.md §2.5):
    - Allows only approved directories (dishes/, blog/, site/)
    - Allows only JPG, JPEG, PNG, WEBP
    - Rejects path traversal, symlinks, and directory listing
    - Falls back to built-in static dish-list assets only for dishes/
    """
    if not path or "\x00" in path or "\\" in path or path.startswith("/"):
        raise Http404("Media file not found")

    rel = Path(path)
    if rel.is_absolute() or ".." in rel.parts or len(rel.parts) < 2:
        raise Http404("Media file not found")

    top_dir = rel.parts[0]
    if top_dir not in _APPROVED_MEDIA_DIRS:
        raise Http404("Media file not found")

    if rel.suffix.lower() not in _ALLOWED_MEDIA_CONTENT_TYPES:
        raise Http404("Media file not found")

    media_root = Path(settings.MEDIA_ROOT)
    response = _safe_image_response(media_root / rel, media_root)
    if response is not None:
        return response

    if top_dir == "dishes":
        static_dish_dir: Path = settings.BASE_DIR / "static" / "dish-list"
        fallback_resp = _safe_image_response(static_dish_dir / rel.name, static_dish_dir)
        if fallback_resp is not None:
            return fallback_resp

    raise Http404("Media file not found")


def home(request: HttpRequest) -> HttpResponse:
    chef_favorites = (
        Dish.objects.filter(is_available=True, is_chef_special=True)
        .select_related("category")
        .prefetch_related("tags")[:6]
    )
    latest_posts = BlogPost.objects.filter(is_published=True)[:3]
    contact_form = ContactForm()

    return render(
        request,
        "core/index.html",
        {
            "active_nav": "home",
            "chef_favorites": chef_favorites,
            "latest_posts": latest_posts,
            "contact_form": contact_form,
        },
    )


def about(request: HttpRequest) -> HttpResponse:
    from blog.models import AboutPageContent

    about_content = AboutPageContent.objects.first()
    return render(
        request,
        "core/about.html",
        {"active_nav": "about", "about_content": about_content},
    )


def findus(request: HttpRequest) -> HttpResponse:
    contact_form = ContactForm()
    return render(
        request,
        "core/findus.html",
        {"active_nav": "location", "contact_form": contact_form},
    )


def privacy(request: HttpRequest) -> HttpResponse:
    return render(request, "core/privacy.html", {"active_nav": ""})


def terms(request: HttpRequest) -> HttpResponse:
    return render(request, "core/terms.html", {"active_nav": ""})


def csrf_failure_view(request: HttpRequest, reason: str = "") -> HttpResponse:
    """
    Friendly Savoure handler for CSRF 403 errors: logs the event for Tech-Admin
    and redirects the guest back with a popup toast instead of Django's raw yellow 403 page.
    """
    from django.contrib import messages
    from django.shortcuts import redirect

    from core.models import SystemErrorLog

    try:
        user = getattr(request, "user", None)
        is_auth = bool(user and getattr(user, "is_authenticated", False))
        profile = getattr(user, "profile", None) if is_auth else None
        SystemErrorLog.objects.create(
            error_code="403_CSRF",
            triggered_by=user if is_auth else None,
            triggered_by_role=profile.role if profile else "guest",
            ip_address=request.META.get("REMOTE_ADDR"),
            method=request.method or "",
            path=request.path[:500],
            summary=f"CSRF verification failed: {reason}"[:255],
        )
    except Exception:
        pass

    messages.warning(
        request,
        "Сесія сторінки застаріла (оновлення безпеки). Будь ласка, надішліть форму ще раз.",
    )
    referer = request.META.get("HTTP_REFERER")
    if referer and referer.startswith(request.build_absolute_uri("/")):
        return redirect(referer)
    return redirect("core:home")
