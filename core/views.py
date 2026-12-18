import os
import stat
from pathlib import Path
from typing import BinaryIO

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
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


def _open_no_follow_posix(root: Path, rel_parts: tuple[str, ...]) -> BinaryIO:
    """Open each path component relative to a no-follow directory descriptor."""
    root = Path(os.path.abspath(root))
    o_cloexec = getattr(os, "O_CLOEXEC", 0)
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | o_cloexec

    dir_fd: int | None = None
    try:
        dir_fd = os.open(root.anchor, dir_flags)
        for segment in (*root.parts[1:], *rel_parts[:-1]):
            next_fd = os.open(segment, dir_flags, dir_fd=dir_fd)
            os.close(dir_fd)
            dir_fd = next_fd

        file_fd = os.open(
            rel_parts[-1],
            os.O_RDONLY | os.O_NOFOLLOW | o_cloexec | getattr(os, "O_NONBLOCK", 0),
            dir_fd=dir_fd,
        )
        try:
            st = os.fstat(file_fd)
            if not stat.S_ISREG(st.st_mode):
                raise OSError("Not a regular file")
            return os.fdopen(file_fd, "rb")
        except BaseException:
            os.close(file_fd)
            raise
    finally:
        if dir_fd is not None:
            try:
                os.close(dir_fd)
            except OSError:
                pass


def _safe_image_response(rel: Path, root: Path) -> HttpResponse | None:
    """Return None only for missing files; reject unsafe paths with Http404."""
    content_type = _ALLOWED_MEDIA_CONTENT_TYPES.get(rel.suffix.lower())
    if not content_type:
        raise Http404("Media file not found")

    if not (
        hasattr(os, "O_NOFOLLOW")
        and hasattr(os, "O_DIRECTORY")
        and os.open in os.supports_dir_fd
    ):
        raise Http404("Media file not found")

    try:
        file_handle = _open_no_follow_posix(root, rel.parts)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise Http404("Media file not found") from exc

    response = FileResponse(file_handle, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response


def serve_media_with_fallback(request: HttpRequest, path: str) -> HttpResponse:
    """
    Hardened public media endpoint (spec-security-infra.md §2.5):
    - Allows only approved directories (dishes/, blog/, site/)
    - Allows only JPG, JPEG, PNG, WEBP
    - Rejects path traversal, symlinks, and directory listing
    - Falls back to built-in static dish-list assets only for missing dishes/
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
    response = _safe_image_response(rel, media_root)
    if response is not None:
        return response

    if top_dir == "dishes":
        static_dish_dir: Path = settings.BASE_DIR / "static" / "dish-list"
        fallback_resp = _safe_image_response(Path(rel.name), static_dish_dir)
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
    from django.utils.http import url_has_allowed_host_and_scheme

    referer = request.META.get("HTTP_REFERER")
    if referer and url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(referer)
    return redirect("core:home")
