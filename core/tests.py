from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import RequestFactory, TestCase

from core.admin import SavoureUserAdmin
from core.models import SecurityAuditLog, SystemErrorLog, UserProfile

User = get_user_model()


class CoreRBACBackstageTests(TestCase):
    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.superadmin = User.objects.create_superuser(
            username="boss_test",
            email="boss@savoure.example",
            password="StrongPassword123!",
        )
        self.superadmin_profile = UserProfile.objects.create(
            user=self.superadmin,
            role=UserProfile.Role.SUPERADMIN,
        )
        self.manager = User.objects.create_user(
            username="manager_test",
            email="manager@savoure.example",
            password="StrongPassword123!",
            is_staff=False,
        )
        self.manager_profile = UserProfile.objects.create(
            user=self.manager,
            role=UserProfile.Role.MANAGER,
        )

    def test_legacy_group_admin_unregistered(self) -> None:
        self.assertFalse(admin.site.is_registered(Group))

    def test_audit_and_error_logs_registered_in_backstage(self) -> None:
        self.assertTrue(admin.site.is_registered(SystemErrorLog))
        self.assertTrue(admin.site.is_registered(SecurityAuditLog))

    def test_superadmin_cannot_delete_self(self) -> None:
        model_admin = SavoureUserAdmin(User, admin.site)
        request = self.factory.get("/backstage/auth/user/")
        request.user = self.superadmin
        self.assertFalse(model_admin.has_delete_permission(request, self.superadmin))
        self.assertTrue(model_admin.has_delete_permission(request, self.manager))

    def test_manager_cannot_access_backstage(self) -> None:
        self.client.force_login(self.manager)
        response = self.client.get("/backstage/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/backstage/login/", response["Location"])


class KitchenRBACTests(TestCase):
    def setUp(self) -> None:
        from decimal import Decimal

        from menu.models import Dish

        self.chef = User.objects.create_user(
            username="chef_t",
            password="StrongPassword123!",
            is_staff=False,
        )
        UserProfile.objects.create(user=self.chef, role=UserProfile.Role.CHEF)

        self.sous_chef = User.objects.create_user(
            username="sous_t",
            password="StrongPassword123!",
            is_staff=False,
        )
        UserProfile.objects.create(user=self.sous_chef, role=UserProfile.Role.SOUS_CHEF)

        self.dish = Dish.objects.create(
            title="Duck Confit",
            slug="duck-confit-test",
            price=Decimal("32.00"),
            weight_grams=300,
        )

    def test_sous_chef_can_toggle_special_but_cannot_block_or_archive(self) -> None:
        self.client.force_login(self.sous_chef)

        # Can toggle Dish of the Day
        resp_special = self.client.post(f"/staff/kitchen/dish/{self.dish.pk}/special/")
        self.assertEqual(resp_special.status_code, 302)
        self.dish.refresh_from_db()
        self.assertTrue(self.dish.is_chef_special)

        # Cannot put dish on stop-list
        self.client.post(f"/staff/kitchen/dish/{self.dish.pk}/available/")
        self.dish.refresh_from_db()
        self.assertTrue(self.dish.is_available)

        # Cannot archive dish
        self.client.post(f"/staff/kitchen/dish/{self.dish.pk}/archive/")
        self.dish.refresh_from_db()
        self.assertFalse(self.dish.is_archived)

    def test_chef_can_stop_list_and_archive_dish(self) -> None:
        self.client.force_login(self.chef)
        self.client.post(f"/staff/kitchen/dish/{self.dish.pk}/available/")
        self.client.post(f"/staff/kitchen/dish/{self.dish.pk}/archive/")
        self.dish.refresh_from_db()
        self.assertFalse(self.dish.is_available)
        self.assertTrue(self.dish.is_archived)


class StaffChatTests(TestCase):
    def setUp(self) -> None:
        self.manager = User.objects.create_user(username="mgr_chat", password="StrongPassword123!")
        UserProfile.objects.create(user=self.manager, role=UserProfile.Role.MANAGER)

        self.chef = User.objects.create_user(username="chef_chat", password="StrongPassword123!")
        UserProfile.objects.create(user=self.chef, role=UserProfile.Role.CHEF)

        self.guest = User.objects.create_user(username="guest_chat", password="StrongPassword123!")
        UserProfile.objects.create(user=self.guest, role=UserProfile.Role.GUEST)

    def test_broadcast_and_unread_count_and_guest_blocked(self) -> None:
        from core.context_processors import get_unread_staff_count

        # Manager sends broadcast announcement
        self.client.force_login(self.manager)
        resp = self.client.post("/staff/chat/", {"subject": "Графік", "body": "Зміна о 10:00"})
        self.assertEqual(resp.status_code, 302)

        # Chef has 1 unread message; Manager has 0; Guest has 0
        self.assertEqual(get_unread_staff_count(self.chef), 1)
        self.assertEqual(get_unread_staff_count(self.manager), 0)
        self.assertEqual(get_unread_staff_count(self.guest), 0)

        # Opening chat marks it read for Chef
        self.client.force_login(self.chef)
        self.client.get("/staff/chat/")
        self.assertEqual(get_unread_staff_count(self.chef), 0)

        # Guest cannot access staff chat
        self.client.force_login(self.guest)
        guest_resp = self.client.get("/staff/chat/")
        self.assertEqual(guest_resp.status_code, 302)


class Iteration1SecurityInfraTests(TestCase):
    def test_media_blocks_path_traversal_disallowed_dirs_and_extensions(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        from django.test import override_settings

        with tempfile.TemporaryDirectory() as tmpdir:
            media_root = Path(tmpdir)
            (media_root / "dishes").mkdir()
            (media_root / "private").mkdir()
            (media_root / "dishes" / "ok.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            (media_root / "dishes" / "evil.html").write_text("<script>alert(1)</script>")
            (media_root / "dishes" / "evil.svg").write_text("<svg></svg>")
            (media_root / "private" / "secret.jpg").write_bytes(b"\xff\xd8\xff\xe0secret")

            with override_settings(MEDIA_ROOT=media_root):
                # Valid public image in approved directory succeeds with nosniff
                ok_resp = self.client.get("/media/dishes/ok.jpg")
                if (
                    hasattr(os, "O_NOFOLLOW")
                    and hasattr(os, "O_DIRECTORY")
                    and os.open in os.supports_dir_fd
                ):
                    self.assertEqual(ok_resp.status_code, 200)
                    self.assertEqual(ok_resp["X-Content-Type-Options"], "nosniff")
                else:
                    self.assertEqual(ok_resp.status_code, 404)
                ok_resp.close()

                # Disallowed extensions blocked
                self.assertEqual(self.client.get("/media/dishes/evil.html").status_code, 404)
                self.assertEqual(self.client.get("/media/dishes/evil.svg").status_code, 404)

                # Disallowed directory blocked
                self.assertEqual(self.client.get("/media/private/secret.jpg").status_code, 404)

                # Path traversal blocked
                self.assertEqual(self.client.get("/media/dishes/../../.env").status_code, 404)
                self.assertEqual(
                    self.client.get("/media/dishes/../private/secret.jpg").status_code,
                    404,
                )

    def test_media_blocks_symlinked_file_and_parent_directory(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        from django.test import override_settings

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            media_root = base / "media"
            outside_dir = base / "outside"
            (media_root / "dishes").mkdir(parents=True)
            outside_dir.mkdir()
            outside_img = outside_dir / "secret.jpg"
            outside_img.write_bytes(b"\xff\xd8\xff\xe0secret")

            file_link = media_root / "dishes" / "link.jpg"
            dir_link = media_root / "dishes" / "linked_dir"
            try:
                os.symlink(outside_img, file_link)
                os.symlink(outside_dir, dir_link, target_is_directory=True)
            except OSError:
                self.skipTest("Symlink creation requires elevated privileges on this OS.")

            with override_settings(MEDIA_ROOT=media_root):
                self.assertEqual(self.client.get("/media/dishes/link.jpg").status_code, 404)
                self.assertEqual(
                    self.client.get("/media/dishes/linked_dir/secret.jpg").status_code,
                    404,
                )

    def test_media_fallback_only_for_missing_files(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from django.test import override_settings

        if not (hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd):
            self.skipTest("Race-resistant media opening is unavailable.")

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            media = base / "media"
            dishes = media / "dishes"
            fallback = base / "static" / "dish-list"
            dishes.mkdir(parents=True)
            fallback.mkdir(parents=True)
            (fallback / "image.jpg").write_bytes(b"fallback")
            (dishes / "directory.jpg").mkdir()
            (fallback / "directory.jpg").write_bytes(b"fallback")

            with override_settings(MEDIA_ROOT=media, BASE_DIR=base):
                response = self.client.get("/media/dishes/image.jpg")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b"".join(response.streaming_content), b"fallback")
                response.close()
                self.assertEqual(self.client.get("/media/dishes/directory.jpg").status_code, 404)
                with patch("core.views._open_no_follow_posix", side_effect=PermissionError):
                    self.assertEqual(self.client.get("/media/dishes/image.jpg").status_code, 404)

                try:
                    (dishes / "link.jpg").symlink_to(base / "missing.jpg")
                    (dishes / "linked_dir").symlink_to(base, target_is_directory=True)
                except OSError:
                    self.skipTest("Symlink creation requires elevated privileges on this OS.")
                (fallback / "link.jpg").write_bytes(b"fallback")
                self.assertEqual(self.client.get("/media/dishes/link.jpg").status_code, 404)
                self.assertEqual(
                    self.client.get("/media/dishes/linked_dir/image.jpg").status_code, 404
                )

    def test_media_fails_closed_without_safe_open_support(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from django.test import override_settings

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            media = base / "media"
            fallback = base / "static" / "dish-list"
            (media / "dishes").mkdir(parents=True)
            fallback.mkdir(parents=True)
            (media / "dishes" / "image.jpg").write_bytes(b"media")
            (fallback / "missing.jpg").write_bytes(b"fallback")
            with override_settings(MEDIA_ROOT=media, BASE_DIR=base):
                with patch("core.views.os.supports_dir_fd", set()):
                    self.assertEqual(self.client.get("/media/dishes/image.jpg").status_code, 404)
                    self.assertEqual(self.client.get("/media/dishes/missing.jpg").status_code, 404)

    def test_media_rejects_root_symlink_swap(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from django.test import override_settings

        if not (hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd):
            self.skipTest("Race-resistant media opening is unavailable.")

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            media = base / "media"
            outside = base / "outside"
            (media / "dishes").mkdir(parents=True)
            (outside / "dishes").mkdir(parents=True)
            (outside / "dishes" / "image.jpg").write_bytes(b"private")
            real_open = os.open

            def swap_root(path, flags, *args, **kwargs):
                if path == "media":
                    media.rename(base / "original")
                    media.symlink_to(outside, target_is_directory=True)
                return real_open(path, flags, *args, **kwargs)

            with override_settings(MEDIA_ROOT=media):
                with patch("core.views.os.open", side_effect=swap_root), patch(
                    "core.views.os.supports_dir_fd", {os.open}
                ):
                    self.assertEqual(self.client.get("/media/dishes/image.jpg").status_code, 404)

    def test_media_rejects_file_and_directory_symlink_swaps(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from django.test import override_settings

        if not (hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd):
            self.skipTest("Race-resistant media opening is unavailable.")

        for swap_directory in (False, True):
            with (
                self.subTest(swap_directory=swap_directory),
                tempfile.TemporaryDirectory() as tmpdir,
            ):
                base = Path(tmpdir)
                media = base / "media"
                requested_dir = media / "dishes" / "nested"
                outside = base / "outside"
                requested_dir.mkdir(parents=True)
                outside.mkdir()
                (requested_dir / "image.jpg").write_bytes(b"public")
                (outside / "image.jpg").write_bytes(b"private")
                fallback = base / "static" / "dish-list"
                fallback.mkdir(parents=True)
                (fallback / "image.jpg").write_bytes(b"fallback")
                real_open = os.open
                segment = "nested" if swap_directory else "image.jpg"
                target = requested_dir if swap_directory else requested_dir / "image.jpg"
                replacement = outside if swap_directory else outside / "image.jpg"

                def swap_path(
                    path, flags, *args, segment=segment, target=target, replacement=replacement,
                    swap_directory=swap_directory, real_open=real_open, **kwargs
                ):
                    if path == segment:
                        target.rename(target.with_name(target.name + ".original"))
                        target.symlink_to(replacement, target_is_directory=swap_directory)
                    return real_open(path, flags, *args, **kwargs)

                with override_settings(MEDIA_ROOT=media, BASE_DIR=base):
                    with patch("core.views.os.open", side_effect=swap_path), patch(
                        "core.views.os.supports_dir_fd", {os.open}
                    ):
                        response = self.client.get("/media/dishes/nested/image.jpg")
                        self.assertEqual(response.status_code, 404)

    def test_production_settings_fail_closed_without_postgres_or_secret(self) -> None:
        import os
        import subprocess
        import sys

        base_env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        base_env["DEBUG"] = "False"
        import_settings = (
            "from unittest.mock import patch\n"
            "with patch('dotenv.load_dotenv', return_value=False) as load:\n"
            "    try:\n"
            "        import config.settings\n"
            "    finally:\n"
            "        load.assert_called_once()\n"
        )

        # 1. Missing PostgreSQL DATABASE_URL when DEBUG=False must fail closed
        env_no_db = {**base_env, "SECRET_KEY": "a-real-random-production-secret-key-value"}
        proc_no_db = subprocess.run(
            [sys.executable, "-c", import_settings],
            env=env_no_db,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc_no_db.returncode, 0)
        self.assertIn("DATABASE_URL must be set", proc_no_db.stderr)
        self.assertIn("ImproperlyConfigured", proc_no_db.stderr)

        # 2. Missing SECRET_KEY (with PostgreSQL URL present) must also fail closed
        env_no_secret = {
            **base_env,
            "DATABASE_URL": "postgresql://user:pass@localhost:5432/savoure",
        }
        proc_no_secret = subprocess.run(
            [sys.executable, "-c", import_settings],
            env=env_no_secret,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc_no_secret.returncode, 0)
        self.assertIn("SECRET_KEY environment variable is required", proc_no_secret.stderr)
        self.assertIn("ImproperlyConfigured", proc_no_secret.stderr)
