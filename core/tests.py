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


class Iteration2BackstageRBACTests(TestCase):
    def setUp(self) -> None:
        from core.admin import _get_tech_admin_permissions

        self.superadmin = User.objects.create_superuser(
            username="iter2_superadmin",
            email="super@savoure.example",
            password="StrongPassword123!",
        )
        self.superadmin_profile = UserProfile.objects.create(
            user=self.superadmin,
            role=UserProfile.Role.SUPERADMIN,
        )

        self.tech_admin = User.objects.create_user(
            username="iter2_techadmin",
            email="tech@savoure.example",
            password="StrongPassword123!",
            is_staff=True,
            is_superuser=False,
        )
        self.tech_admin_profile = UserProfile.objects.create(
            user=self.tech_admin,
            role=UserProfile.Role.TECH_ADMIN,
        )
        self.tech_admin.user_permissions.set(_get_tech_admin_permissions())

        self.guest = User.objects.create_user(
            username="iter2_guest",
            email="guest@savoure.example",
            password="StrongPassword123!",
            is_staff=False,
        )
        self.guest_profile = UserProfile.objects.create(
            user=self.guest,
            role=UserProfile.Role.GUEST,
        )

    def _user_change_post_data(
        self,
        user_obj: object,
        *,
        is_active: bool = True,
        role: str = UserProfile.Role.GUEST,
        is_blocked: bool = False,
    ) -> dict[str, str]:
        from typing import Any

        u: Any = user_obj
        profile = u.profile
        data: dict[str, str] = {
            "username": u.username,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "email": u.email,
            "date_joined_0": "2026-01-01",
            "date_joined_1": "00:00:00",
            "profile-TOTAL_FORMS": "1",
            "profile-INITIAL_FORMS": "1",
            "profile-MIN_NUM_FORMS": "0",
            "profile-MAX_NUM_FORMS": "1",
            "profile-0-id": str(profile.pk),
            "profile-0-user": str(u.pk),
            "profile-0-role": role,
            "profile-0-phone": profile.phone,
            "profile-0-blocked_reason": profile.blocked_reason,
        }
        if is_active:
            data["is_active"] = "on"
        if u.is_staff:
            data["is_staff"] = "on"
        if u.is_superuser:
            data["is_superuser"] = "on"
        if is_blocked:
            data["profile-0-is_blocked"] = "on"
        return data

    def test_non_backstage_roles_and_blocked_admins_denied_backstage(self) -> None:
        non_backstage_roles = (
            UserProfile.Role.MANAGER,
            UserProfile.Role.CHEF,
            UserProfile.Role.SOUS_CHEF,
            UserProfile.Role.CONTENT_MANAGER,
            UserProfile.Role.GUEST,
        )
        for role in non_backstage_roles:
            # Even if is_staff=True were erroneously set, non-backstage roles must be denied
            u = User.objects.create_user(
                username=f"role_{role}",
                password="StrongPassword123!",
                is_staff=True,
            )
            UserProfile.objects.create(user=u, role=role)
            self.client.force_login(u)
            resp = self.client.get("/backstage/")
            self.assertEqual(resp.status_code, 302, f"Role {role} should be denied /backstage/")
            self.assertIn("/backstage/login/", resp["Location"])

        # Blocked Tech-Admin must also be denied /backstage/
        self.tech_admin_profile.is_blocked = True
        self.tech_admin_profile.save(update_fields=["is_blocked"])
        self.client.force_login(self.tech_admin)
        blocked_resp = self.client.get("/backstage/")
        self.assertEqual(blocked_resp.status_code, 302)
        self.assertIn("/backstage/login/", blocked_resp["Location"])

    def test_superadmin_self_deactivation_blocking_and_demotion_blocked(self) -> None:
        self.client.force_login(self.superadmin)
        url = f"/backstage/auth/user/{self.superadmin.pk}/change/"
        post_data = self._user_change_post_data(
            self.superadmin,
            is_active=False,
            role=UserProfile.Role.GUEST,
            is_blocked=True,
        )
        resp = self.client.post(url, post_data)
        self.assertEqual(resp.status_code, 302)

        self.superadmin.refresh_from_db()
        self.superadmin_profile.refresh_from_db()
        self.assertTrue(self.superadmin.is_active)
        self.assertTrue(self.superadmin.is_staff)
        self.assertTrue(self.superadmin.is_superuser)
        self.assertFalse(self.superadmin_profile.is_blocked)
        self.assertEqual(self.superadmin_profile.role, UserProfile.Role.SUPERADMIN)

    def test_superadmin_save_ignores_inactive_and_profileless_users(self) -> None:
        User.objects.create_user(username="profileless_guest")
        User.objects.create_superuser(username="inactive_superuser", is_active=False)
        self.client.force_login(self.superadmin)

        response = self.client.post(
            f"/backstage/auth/user/{self.superadmin.pk}/change/",
            self._user_change_post_data(self.superadmin, role=UserProfile.Role.SUPERADMIN),
        )

        self.assertEqual(response.status_code, 302)
        self.superadmin.refresh_from_db()
        self.superadmin_profile.refresh_from_db()
        self.assertTrue(self.superadmin.is_active)
        self.assertTrue(self.superadmin.is_superuser)
        self.assertEqual(self.superadmin_profile.role, UserProfile.Role.SUPERADMIN)

    def test_promotion_blocked_by_active_profileless_superuser(self) -> None:
        User.objects.create_superuser(username="profileless_superuser")
        self.client.force_login(self.superadmin)

        response = self.client.post(
            f"/backstage/auth/user/{self.superadmin.pk}/change/",
            self._user_change_post_data(self.superadmin, role=UserProfile.Role.SUPERADMIN),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                action="backstage_second_superadmin_blocked",
                target_id=str(self.superadmin.pk),
            ).exists()
        )

    def test_tech_admin_cannot_modify_delete_or_change_password_of_superadmin(self) -> None:
        self.client.force_login(self.tech_admin)

        # Cannot view/post change form for Superadmin
        change_url = f"/backstage/auth/user/{self.superadmin.pk}/change/"
        self.assertEqual(self.client.post(change_url, {}).status_code, 403)

        # Cannot delete Superadmin directly
        delete_url = f"/backstage/auth/user/{self.superadmin.pk}/delete/"
        self.assertEqual(self.client.post(delete_url, {"post": "yes"}).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.superadmin.pk).exists())

        # Cannot change Superadmin password
        pw_url = f"/backstage/auth/user/{self.superadmin.pk}/password/"
        self.assertEqual(self.client.get(pw_url).status_code, 403)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                actor=self.tech_admin,
                action="backstage_superadmin_password_denied",
                target_id=str(self.superadmin.pk),
            ).exists()
        )

        # Cannot bulk-delete Superadmin in mixed selection
        bulk_resp = self.client.post(
            "/backstage/auth/user/",
            {
                "action": "delete_selected",
                "_selected_action": [str(self.superadmin.pk), str(self.guest.pk)],
            },
        )
        self.assertEqual(bulk_resp.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.superadmin.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.guest.pk).exists())

    def test_tech_admin_explicit_allowlist_and_cannot_promote_to_superadmin(self) -> None:
        # Tech-Admin has explicit allow-list, NOT Permission.objects.all()
        self.assertTrue(self.tech_admin.has_perm("core.view_securityauditlog"))
        self.assertTrue(self.tech_admin.has_perm("core.change_systemerrorlog"))
        self.assertFalse(self.tech_admin.has_perm("core.delete_securityauditlog"))
        self.assertFalse(self.tech_admin.has_perm("core.delete_systemerrorlog"))
        self.assertFalse(self.tech_admin.has_perm("auth.add_group"))
        self.assertFalse(self.tech_admin.has_perm("reservations.delete_reservation"))

        # Tech-Admin cannot promote guest to Superadmin
        self.client.force_login(self.tech_admin)
        url = f"/backstage/auth/user/{self.guest.pk}/change/"
        post_data = self._user_change_post_data(
            self.guest,
            is_active=True,
            role=UserProfile.Role.SUPERADMIN,
            is_blocked=False,
        )
        resp = self.client.post(url, post_data)
        self.assertIn(resp.status_code, (200, 302))
        self.guest.refresh_from_db()
        self.guest_profile.refresh_from_db()
        self.assertEqual(self.guest_profile.role, UserProfile.Role.GUEST)
        self.assertFalse(self.guest.is_superuser)
        self.assertFalse(self.guest.is_staff)

    def test_single_active_superadmin_enforced_in_user_admin(self) -> None:
        self.client.force_login(self.superadmin)
        url = f"/backstage/auth/user/{self.guest.pk}/change/"
        post_data = self._user_change_post_data(
            self.guest,
            is_active=True,
            role=UserProfile.Role.SUPERADMIN,
            is_blocked=False,
        )
        resp = self.client.post(url, post_data)
        self.assertIn(resp.status_code, (200, 302))
        self.guest.refresh_from_db()
        self.guest_profile.refresh_from_db()
        self.assertNotEqual(self.guest_profile.role, UserProfile.Role.SUPERADMIN)
        self.assertFalse(self.guest.is_superuser)

    def test_error_and_audit_log_admin_permissions(self) -> None:
        from core.admin import SecurityAuditLogAdmin, SystemErrorLogAdmin

        factory = RequestFactory()
        request = factory.get("/backstage/")
        request.user = self.superadmin

        err_admin = SystemErrorLogAdmin(SystemErrorLog, admin.site)
        self.assertFalse(err_admin.has_add_permission(request))
        self.assertFalse(err_admin.has_delete_permission(request))
        self.assertTrue(err_admin.has_change_permission(request))

        audit_admin = SecurityAuditLogAdmin(SecurityAuditLog, admin.site)
        self.assertFalse(audit_admin.has_add_permission(request))
        self.assertFalse(audit_admin.has_change_permission(request))
        self.assertFalse(audit_admin.has_delete_permission(request))

    def test_profile_less_superuser_denied_backstage_fail_closed(self) -> None:
        orphan_su = User.objects.create_superuser(
            username="orphan_su",
            email="orphan@savoure.example",
            password="StrongPassword123!",
        )
        self.client.force_login(orphan_su)
        resp = self.client.get("/backstage/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/backstage/login/", resp["Location"])

    def test_inconsistent_superuser_still_protected_from_tech_admin(self) -> None:
        inconsistent = User.objects.create_superuser(
            username="inconsistent_su",
            email="inc@savoure.example",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=inconsistent, role=UserProfile.Role.GUEST)
        self.client.force_login(self.tech_admin)
        self.assertEqual(
            self.client.post(f"/backstage/auth/user/{inconsistent.pk}/change/", {}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/backstage/auth/user/{inconsistent.pk}/delete/", {"post": "yes"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/backstage/auth/user/{inconsistent.pk}/password/").status_code,
            403,
        )

    def test_db_constraint_blocks_second_unblocked_superadmin_profile(self) -> None:
        from django.db import IntegrityError, transaction

        second_user = User.objects.create_user(
            username="second_su_candidate",
            password="StrongPassword123!",
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserProfile.objects.create(
                user=second_user,
                role=UserProfile.Role.SUPERADMIN,
                is_blocked=False,
            )

    def test_tech_admin_groups_cleared_and_privilege_change_revokes_session(self) -> None:
        from django.contrib.auth.models import Permission
        from django.contrib.sessions.models import Session
        from django.test import Client

        # Give Tech-Admin a group with a disallowed permission
        extra_group = Group.objects.create(name="disallowed_group")
        del_audit_perm = Permission.objects.get(
            content_type__app_label="core",
            codename="delete_securityauditlog",
        )
        extra_group.permissions.add(del_audit_perm)
        self.tech_admin.groups.add(extra_group)

        # Log in target guest in a separate client to create an active session
        guest_client = Client()
        guest_client.force_login(self.guest)
        guest_session_key = guest_client.session.session_key
        self.assertTrue(Session.objects.filter(session_key=guest_session_key).exists())

        # Superadmin saves Tech-Admin -> groups must be cleared
        self.client.force_login(self.superadmin)
        self.client.post(
            f"/backstage/auth/user/{self.tech_admin.pk}/change/",
            self._user_change_post_data(
                self.tech_admin,
                is_active=True,
                role=UserProfile.Role.TECH_ADMIN,
                is_blocked=False,
            ),
        )
        self.tech_admin.refresh_from_db()
        self.assertEqual(self.tech_admin.groups.count(), 0)
        self.assertFalse(self.tech_admin.has_perm("core.delete_securityauditlog"))

        # Superadmin blocks guest -> guest's active session must be revoked
        self.client.post(
            f"/backstage/auth/user/{self.guest.pk}/change/",
            self._user_change_post_data(
                self.guest,
                is_active=True,
                role=UserProfile.Role.GUEST,
                is_blocked=True,
            ),
        )
        self.assertFalse(Session.objects.filter(session_key=guest_session_key).exists())

    def test_inconsistent_tech_admin_with_superuser_flag_still_cannot_touch_superadmin(
        self,
    ) -> None:
        self.tech_admin.is_superuser = True
        self.tech_admin.save(update_fields=["is_superuser"])
        self.client.force_login(self.tech_admin)

        # Inconsistent Tech-Admin with is_superuser=True is denied /backstage/ completely
        resp_index = self.client.get("/backstage/")
        self.assertEqual(resp_index.status_code, 302)
        self.assertIn("/backstage/login/", resp_index["Location"])

        resp_change = self.client.post(f"/backstage/auth/user/{self.superadmin.pk}/change/", {})
        self.assertEqual(resp_change.status_code, 302)
        self.assertIn("/backstage/login/", resp_change["Location"])

    def test_staff_login_rejects_profile_less_superuser_without_creating_profile(self) -> None:
        orphan_su = User.objects.create_superuser(
            username="orphan_login_su",
            email="orphan_login@savoure.example",
            password="StrongPassword123!",
        )
        resp = self.client.post(
            "/staff/login/",
            {"username": "orphan_login_su", "password": "StrongPassword123!"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(UserProfile.objects.filter(user=orphan_su).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                actor=orphan_su,
                action="staff_login_missing_profile",
            ).exists()
        )

    def test_password_change_and_manager_block_revoke_target_sessions(self) -> None:
        from django.contrib.sessions.models import Session
        from django.test import Client

        # 1. Password change via Backstage revokes target's existing session
        guest_client = Client()
        guest_client.force_login(self.guest)
        guest_session_key = guest_client.session.session_key
        self.assertTrue(Session.objects.filter(session_key=guest_session_key).exists())

        self.client.force_login(self.superadmin)
        pw_resp = self.client.post(
            f"/backstage/auth/user/{self.guest.pk}/password/",
            {"password1": "NewStrongPass456!", "password2": "NewStrongPass456!"},
        )
        self.assertEqual(pw_resp.status_code, 302)
        self.assertFalse(Session.objects.filter(session_key=guest_session_key).exists())

        # 2. Manager blocking subordinate staff revokes their existing session immediately
        manager = User.objects.create_user(username="iter2_mgr", password="StrongPassword123!")
        UserProfile.objects.create(user=manager, role=UserProfile.Role.MANAGER)
        chef = User.objects.create_user(username="iter2_chef", password="StrongPassword123!")
        chef_profile = UserProfile.objects.create(user=chef, role=UserProfile.Role.CHEF)

        chef_client = Client()
        chef_client.force_login(chef)
        chef_session_key = chef_client.session.session_key
        self.assertTrue(Session.objects.filter(session_key=chef_session_key).exists())

        self.client.force_login(manager)
        block_resp = self.client.post(f"/staff/manager/staff/{chef_profile.pk}/toggle-block/")
        self.assertEqual(block_resp.status_code, 302)
        self.assertFalse(Session.objects.filter(session_key=chef_session_key).exists())

    def test_bulk_user_deletion_records_audit_event(self) -> None:
        disposable = User.objects.create_user(
            username="disposable_guest",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=disposable, role=UserProfile.Role.GUEST)
        disposable_id = disposable.pk

        self.client.force_login(self.superadmin)
        resp = self.client.post(
            "/backstage/auth/user/",
            {
                "action": "delete_selected",
                "_selected_action": [str(disposable_id)],
                "post": "yes",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(User.objects.filter(pk=disposable_id).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                actor=self.superadmin,
                action="backstage_users_bulk_deleted",
                target_model="auth.User",
            ).exists()
        )


class Iteration3ModelValidationTests(TestCase):
    def _make_image_file(
        self,
        *,
        name: str,
        fmt: str = "PNG",
        size: tuple[int, int] = (20, 20),
    ) -> object:
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", size, color=(200, 150, 50)).save(buf, format=fmt)
        return SimpleUploadedFile(name, buf.getvalue(), content_type="application/octet-stream")

    def test_validate_image_file_accepts_valid_and_rejects_spoofed_oversized_or_corrupt(
        self,
    ) -> None:
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile

        from core.validators import MAX_IMAGE_SIZE_BYTES, validate_image_file

        # Valid JPEG, PNG, WEBP pass
        validate_image_file(self._make_image_file(name="dish.jpg", fmt="JPEG"))
        validate_image_file(self._make_image_file(name="dish.png", fmt="PNG"))
        validate_image_file(self._make_image_file(name="dish.webp", fmt="WEBP"))

        # Spoofed extension (PNG bytes named .jpg) rejected
        with self.assertRaises(ValidationError):
            validate_image_file(self._make_image_file(name="spoofed.jpg", fmt="PNG"))

        # Disallowed extension (.svg) rejected
        with self.assertRaises(ValidationError):
            validate_image_file(
                SimpleUploadedFile("evil.svg", b"<svg></svg>", content_type="image/svg+xml")
            )

        # Corrupt bytes with .png extension rejected
        with self.assertRaises(ValidationError):
            validate_image_file(
                SimpleUploadedFile("broken.png", b"not-a-real-image", content_type="image/png")
            )

        # Oversized (>5 MB) rejected
        oversized = SimpleUploadedFile(
            "huge.jpg",
            b"\x00" * (MAX_IMAGE_SIZE_BYTES + 1),
            content_type="image/jpeg",
        )
        with self.assertRaises(ValidationError):
            validate_image_file(oversized)

        # Excessive pixel resolution (> MAX_IMAGE_PIXELS) rejected
        from unittest.mock import patch

        with (
            patch("core.validators.MAX_IMAGE_PIXELS", 100),
            self.assertRaises(ValidationError),
        ):
            validate_image_file(self._make_image_file(name="big.png", fmt="PNG", size=(20, 20)))

        # Closed/unreadable file raises ValidationError cleanly (not unhandled ValueError/OSError)
        closed_file = self._make_image_file(name="closed.png", fmt="PNG")
        closed_file.close()
        with self.assertRaises(ValidationError):
            validate_image_file(closed_file)

    def test_validate_hex_color(self) -> None:
        from django.core.exceptions import ValidationError

        from core.validators import validate_hex_color

        validate_hex_color("#f4c73f")
        for bad in ("#fff", "red", "f4c73f", "#12345g", "javascript:alert(1)", " #f4c73f "):
            with self.assertRaises(ValidationError):
                validate_hex_color(bad)

    def test_dish_db_check_constraints(self) -> None:
        from decimal import Decimal

        from django.db import IntegrityError, transaction

        from menu.models import Dish

        with self.assertRaises(IntegrityError), transaction.atomic():
            Dish.objects.create(
                title="Zero Price",
                slug="zero-price-test",
                price=Decimal("0.00"),
                weight_grams=200,
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Dish.objects.create(
                title="Zero Weight",
                slug="zero-weight-test",
                price=Decimal("10.00"),
                weight_grams=0,
            )

    def test_reservation_constraints_clean_and_email_verified_at(self) -> None:
        from datetime import date, time

        from django.core.exceptions import ValidationError
        from django.db import IntegrityError, transaction

        from reservations.models import Reservation

        # DB CheckConstraint: guests out of 1..8 (both lower and upper bounds)
        for bad_guests in (0, 9):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Reservation.objects.create(
                    name="Bad Guests",
                    email="many@example.com",
                    date=date(2026, 12, 25),
                    time=time(19, 0),
                    guests=bad_guests,
                    table_number=1,
                )

        # DB CheckConstraint: table_number out of 1..12 (both lower and upper bounds)
        for bad_table in (0, 13):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Reservation.objects.create(
                    name="Bad Table",
                    email="table@example.com",
                    date=date(2026, 12, 25),
                    time=time(19, 0),
                    guests=2,
                    table_number=bad_table,
                )

        # table_number=None is allowed
        no_table_res = Reservation.objects.create(
            name="No Table Yet",
            email="notable@example.com",
            date=date(2026, 12, 25),
            time=time(18, 0),
            guests=2,
            table_number=None,
        )
        self.assertIsNone(no_table_res.table_number)

        # Partial UniqueConstraint: unique_active_table_slot
        first = Reservation.objects.create(
            name="First Guest",
            email="first@example.com",
            date=date(2026, 12, 26),
            time=time(19, 0),
            guests=2,
            table_number=3,
            status=Reservation.Status.CONFIRMED,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Reservation.objects.create(
                name="Duplicate Guest",
                email="dup@example.com",
                date=date(2026, 12, 26),
                time=time(19, 0),
                guests=2,
                table_number=3,
                status=Reservation.Status.PENDING,
            )

        # Reusing the slot is allowed once the previous reservation is cancelled
        first.status = Reservation.Status.CANCELLED
        first.save(update_fields=["status"])
        reused = Reservation.objects.create(
            name="Second Guest",
            email="second@example.com",
            date=date(2026, 12, 26),
            time=time(19, 0),
            guests=2,
            table_number=3,
            status=Reservation.Status.PENDING,
        )
        self.assertEqual(reused.table_number, 3)

        # Model clean(): website_guest requires non-blank email
        for empty_email in ("", "   "):
            web_res = Reservation(
                source=Reservation.Source.WEBSITE_GUEST,
                name="No Email Guest",
                email=empty_email,
                date=date(2026, 12, 25),
                time=time(20, 0),
                guests=2,
                table_number=2,
            )
            with self.assertRaises(ValidationError):
                web_res.clean()

        # Model clean(): manager_phone requires at least phone or email
        no_contact_res = Reservation(
            source=Reservation.Source.MANAGER_PHONE,
            name="No Contact Guest",
            email="",
            phone="   ",
            date=date(2026, 12, 25),
            time=time(20, 0),
            guests=2,
            table_number=2,
        )
        no_contact_res.clean()

        phone_res = Reservation(
            source=Reservation.Source.MANAGER_PHONE,
            name="Phone Guest",
            email="",
            phone="+380991112233",
            date=date(2026, 12, 25),
            time=time(20, 0),
            guests=2,
            table_number=2,
        )
        phone_res.clean()
        self.assertIsNone(phone_res.email_verified_at)

        email_only_manager_res = Reservation(
            source=Reservation.Source.MANAGER_PHONE,
            name="Email Manager Guest",
            email="mgr@example.com",
            phone="",
            date=date(2026, 12, 25),
            time=time(20, 0),
            guests=2,
            table_number=2,
        )
        email_only_manager_res.clean()


class Iteration4I18nAndPopupTests(TestCase):
    def test_bilingual_routes_and_language_switch(self) -> None:
        resp_en = self.client.get("/")
        self.assertEqual(resp_en.status_code, 200)
        self.assertContains(resp_en, '<html lang="en">')

        resp_uk = self.client.get("/uk/")
        self.assertEqual(resp_uk.status_code, 200)
        self.assertContains(resp_uk, '<html lang="uk">')

        switch_resp = self.client.post("/i18n/setlang/", {"language": "uk", "next": "/uk/"})
        self.assertEqual(switch_resp.status_code, 302)
        self.assertEqual(switch_resp["Location"], "/uk/")

        # Open redirect protection on /i18n/setlang/
        evil_resp = self.client.post(
            "/i18n/setlang/", {"language": "uk", "next": "https://evil.example/phish"}
        )
        self.assertEqual(evil_resp.status_code, 302)
        self.assertFalse(evil_resp["Location"].startswith("https://evil.example"))

    def test_no_native_browser_dialogs_and_safe_toast_rendering(self) -> None:
        import re
        from pathlib import Path

        from django.conf import settings

        base_dir = Path(settings.BASE_DIR)
        dialog_re = re.compile(r"\b(?:alert|confirm|prompt)\s*\(")

        for folder, glob_pat in (("templates", "*.html"), ("static/js", "*.js")):
            for file_path in (base_dir / folder).rglob(glob_pat):
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                self.assertIsNone(
                    dialog_re.search(content),
                    f"Native browser dialog found in {file_path.relative_to(base_dir)}",
                )

        notifications_js = (base_dir / "static" / "js" / "notifications.js").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("${message}", notifications_js)
        self.assertNotIn("${displayTitle}", notifications_js)
        self.assertIn("textContent", notifications_js)

        dockerfile = (base_dir / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("gettext", dockerfile)
        self.assertIn("compilemessages", dockerfile)

    def test_no_inline_styles_in_web_templates(self) -> None:
        import re
        from pathlib import Path

        from django.conf import settings

        templates_dir = Path(settings.BASE_DIR) / "templates"
        emails_dir = templates_dir / "emails"
        style_attr_re = re.compile(r"""\bstyle\s*=\s*(?:"[^"]*"|'[^']*')""", re.IGNORECASE)
        style_tag_re = re.compile(r"<style\b", re.IGNORECASE)
        js_style_re = re.compile(r"\.style\.[a-zA-Z]+\s*=")

        for file_path in sorted(templates_dir.rglob("*.html")):
            if emails_dir in file_path.parents:
                continue
            rel = file_path.relative_to(templates_dir).as_posix()
            content = file_path.read_text(encoding="utf-8")
            self.assertIsNone(
                style_attr_re.search(content),
                f"Inline style attribute found in templates/{rel}",
            )
            self.assertIsNone(
                style_tag_re.search(content),
                f"<style> block found in templates/{rel}",
            )
            self.assertIsNone(
                js_style_re.search(content),
                f"Inline JS .style assignment found in templates/{rel}",
            )


class Iteration6ManagerWorkspaceTests(TestCase):
    def setUp(self) -> None:
        self.manager = User.objects.create_user(
            username="iter6_manager",
            email="mgr6@savoure.example",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=self.manager, role=UserProfile.Role.MANAGER)

    def test_manager_dashboard_handles_invalid_date_and_filters_safely(self) -> None:
        self.client.force_login(self.manager)
        resp = self.client.get("/staff/manager/?date=not-a-date&q=test")
        self.assertEqual(resp.status_code, 200)

    def test_manager_reservation_action_enforces_valid_state_transitions(self) -> None:
        from datetime import date, time

        from reservations.models import Reservation

        res = Reservation.objects.create(
            name="Transition Guest",
            email="trans@example.com",
            date=date(2026, 12, 28),
            time=time(19, 0),
            guests=2,
            table_number=7,
            status=Reservation.Status.AWAITING_CONFIRMATION,
        )
        self.client.force_login(self.manager)

        # Invalid: AWAITING_CONFIRMATION -> COMPLETED
        self.client.post(
            f"/staff/manager/reservations/{res.pk}/status/",
            {"status": Reservation.Status.COMPLETED},
        )
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.AWAITING_CONFIRMATION)

        # Valid: AWAITING_CONFIRMATION -> CONFIRMED -> COMPLETED
        self.client.post(
            f"/staff/manager/reservations/{res.pk}/status/",
            {"status": Reservation.Status.CONFIRMED},
        )
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.CONFIRMED)
        self.assertIsNotNone(res.confirmed_at)

        self.client.post(
            f"/staff/manager/reservations/{res.pk}/status/",
            {"status": Reservation.Status.COMPLETED},
        )
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.COMPLETED)

        # Invalid: COMPLETED -> CONFIRMED (terminal state)
        self.client.post(
            f"/staff/manager/reservations/{res.pk}/status/",
            {"status": Reservation.Status.CONFIRMED},
        )
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.COMPLETED)

    def test_manager_phone_reservation_validates_table_and_email(self) -> None:
        from reservations.models import Reservation

        self.client.force_login(self.manager)
        # Out-of-range table rejected
        self.client.post(
            "/staff/manager/reservations/phone/",
            {
                "name": "Bad Table",
                "phone": "+380991112233",
                "date": "2026-12-29",
                "time": "19:00",
                "guests": "2",
                "table_number": "15",
            },
        )
        self.assertFalse(Reservation.objects.filter(name="Bad Table").exists())

        # Malformed email rejected
        self.client.post(
            "/staff/manager/reservations/phone/",
            {
                "name": "Bad Email",
                "email": "not-an-email",
                "date": "2026-12-29",
                "time": "19:00",
                "guests": "2",
                "table_number": "3",
            },
        )
        self.assertFalse(Reservation.objects.filter(name="Bad Email").exists())

        # Valid phone reservation without email succeeds as CONFIRMED
        self.client.post(
            "/staff/manager/reservations/phone/",
            {
                "name": "Phone VIP",
                "phone": "+380991112233",
                "date": "2026-12-29",
                "time": "19:00",
                "guests": "4",
                "table_number": "3",
            },
        )
        created = Reservation.objects.get(name="Phone VIP")
        self.assertEqual(created.status, Reservation.Status.CONFIRMED)
        self.assertEqual(created.source, Reservation.Source.MANAGER_PHONE)
        self.assertEqual(created.created_by, self.manager)

    def test_manager_cannot_escalate_roles_or_reassign_superuser(self) -> None:
        orphan_su = User.objects.create_superuser(
            username="iter6_orphan_su",
            email="su6@savoure.example",
            password="StrongPassword123!",
        )
        self.client.force_login(self.manager)

        # Cannot appoint Superadmin
        self.client.post(
            "/staff/manager/staff/create/",
            {
                "username": "new_boss",
                "email": "boss@example.com",
                "role": UserProfile.Role.SUPERADMIN,
            },
        )
        self.assertFalse(User.objects.filter(username="new_boss").exists())

        # Cannot reassign profile-less superuser to Chef
        self.client.post(
            "/staff/manager/staff/create/",
            {"username": orphan_su.username, "role": UserProfile.Role.CHEF},
        )
        self.assertFalse(UserProfile.objects.filter(user=orphan_su).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                actor=self.manager,
                action="privilege_escalation_attempt",
            ).exists()
        )


class Iteration7KitchenWorkspaceTests(TestCase):
    def setUp(self) -> None:
        self.chef = User.objects.create_user(
            username="iter7_chef",
            email="chef7@savoure.example",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=self.chef, role=UserProfile.Role.CHEF)

        self.sous_chef = User.objects.create_user(
            username="iter7_sous",
            email="sous7@savoure.example",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=self.sous_chef, role=UserProfile.Role.SOUS_CHEF)

    def test_kitchen_dashboard_hides_guest_pii_and_special_requests(self) -> None:
        from datetime import date, time

        from reservations.models import Reservation

        Reservation.objects.create(
            name="Secret VIP Guest",
            email="secret.vip@example.com",
            phone="+380991234567",
            date=date(2026, 12, 30),
            time=time(19, 30),
            guests=6,
            table_number=8,
            occasion=Reservation.Occasion.BIRTHDAY,
            special_request="Private allergy note do not leak",
            status=Reservation.Status.CONFIRMED,
        )

        for staff_user in (self.chef, self.sous_chef):
            self.client.force_login(staff_user)
            resp = self.client.get("/staff/kitchen/")
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "№8")
            self.assertNotContains(resp, "Secret VIP Guest")
            self.assertNotContains(resp, "secret.vip@example.com")
            self.assertNotContains(resp, "+380991234567")
            self.assertNotContains(resp, "Private allergy note do not leak")

    def test_chef_appoint_sous_chef_validates_email_and_denies_sous_chef(self) -> None:
        # Sous-Chef cannot appoint another Sous-Chef
        self.client.force_login(self.sous_chef)
        self.client.post(
            "/staff/kitchen/sous-chef/appoint/",
            {"username": "unauthorized_sous", "email": "unauth@savoure.example"},
        )
        self.assertFalse(User.objects.filter(username="unauthorized_sous").exists())

        # Chef cannot appoint with malformed email
        self.client.force_login(self.chef)
        self.client.post(
            "/staff/kitchen/sous-chef/appoint/",
            {"username": "bad_email_sous", "email": "not-an-email"},
        )
        self.assertFalse(User.objects.filter(username="bad_email_sous").exists())

        # Chef appoints valid Sous-Chef
        self.client.post(
            "/staff/kitchen/sous-chef/appoint/",
            {"username": "valid_sous", "email": "valid.sous@savoure.example"},
        )
        appointed = User.objects.get(username="valid_sous")
        self.assertFalse(appointed.is_staff)
        self.assertFalse(appointed.is_superuser)
        self.assertEqual(appointed.profile.role, UserProfile.Role.SOUS_CHEF)
        self.assertEqual(appointed.profile.appointed_by, self.chef)


class Iteration8ContentAndGuestTests(TestCase):
    def setUp(self) -> None:
        self.content_mgr = User.objects.create_user(
            username="iter8_content",
            email="content8@savoure.example",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(
            user=self.content_mgr,
            role=UserProfile.Role.CONTENT_MANAGER,
        )

    def test_content_manager_creates_and_deletes_post_with_audit(self) -> None:
        from blog.models import BlogPost

        self.client.force_login(self.content_mgr)
        self.client.post(
            "/staff/content/post/create/",
            {
                "title_en": "Autumn Truffle Season",
                "title_uk": "Сезон осінніх трюфелів",
                "category": BlogPost.Category.NEWS,
                "description_en": "Fresh white truffles.",
                "section_subtitle_en[]": ["Harvest"],
                "section_body_en[]": ["Arriving daily from Alba."],
            },
        )
        post = BlogPost.objects.get(title_en="Autumn Truffle Season")
        self.assertEqual(post.sections.count(), 1)

        self.client.post(f"/staff/content/post/{post.pk}/delete/")
        self.assertFalse(BlogPost.objects.filter(pk=post.pk).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                actor=self.content_mgr,
                action="content_post_deleted",
                target_model="BlogPost",
            ).exists()
        )

    def test_guest_register_validates_email_and_cabinet_isolates_reservations(self) -> None:
        from datetime import date, time

        from reservations.models import Reservation

        # Malformed email rejected
        self.client.post(
            "/guest/register/",
            {
                "username": "bad_email_guest",
                "email": "not-an-email",
                "password": "VeryStrongPassword987!",
            },
        )
        self.assertFalse(User.objects.filter(username="bad_email_guest").exists())

        # Valid registration creates GUEST with is_staff=False
        resp = self.client.post(
            "/guest/register/",
            {
                "username": "iter8_guest",
                "email": "guest8@savoure.example",
                "password": "VeryStrongPassword987!",
            },
        )
        self.assertEqual(resp.status_code, 302)
        guest = User.objects.get(username="iter8_guest")
        self.assertFalse(guest.is_staff)
        self.assertEqual(guest.profile.role, UserProfile.Role.GUEST)

        # Cabinet shows only own reservations (strict IDOR isolation)
        other_user = User.objects.create_user(
            username="other_guest8",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=other_user, role=UserProfile.Role.GUEST)
        Reservation.objects.create(
            user=guest,
            name="My Booking",
            email="guest8@savoure.example",
            date=date(2026, 12, 30),
            time=time(19, 0),
            guests=2,
            table_number=1,
            status=Reservation.Status.CONFIRMED,
        )
        Reservation.objects.create(
            user=other_user,
            name="Other Secret Booking",
            email="other8@savoure.example",
            date=date(2026, 12, 30),
            time=time(20, 0),
            guests=4,
            table_number=2,
            status=Reservation.Status.CONFIRMED,
        )

        cab_resp = self.client.get("/guest/cabinet/")
        self.assertEqual(cab_resp.status_code, 200)
        self.assertContains(cab_resp, "№1")
        self.assertNotContains(cab_resp, "Other Secret Booking")


class Iteration9StaffChatSecurityTests(TestCase):
    def setUp(self) -> None:
        self.manager = User.objects.create_user(
            username="iter9_mgr",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=self.manager, role=UserProfile.Role.MANAGER)

        self.chef = User.objects.create_user(
            username="iter9_chef",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=self.chef, role=UserProfile.Role.CHEF)

        self.content = User.objects.create_user(
            username="iter9_content",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(
            user=self.content,
            role=UserProfile.Role.CONTENT_MANAGER,
        )

        self.guest = User.objects.create_user(
            username="iter9_guest",
            password="StrongPassword123!",
        )
        UserProfile.objects.create(user=self.guest, role=UserProfile.Role.GUEST)

    def test_unread_api_denies_anonymous_guest_and_blocked_staff(self) -> None:
        # Anonymous -> 403
        self.assertEqual(self.client.get("/staff/chat/unread-count/").status_code, 403)

        # Guest -> 403
        self.client.force_login(self.guest)
        self.assertEqual(self.client.get("/staff/chat/unread-count/").status_code, 403)

        # Blocked staff -> 403
        self.chef.profile.is_blocked = True
        self.chef.profile.save(update_fields=["is_blocked"])
        self.client.force_login(self.chef)
        self.assertEqual(self.client.get("/staff/chat/unread-count/").status_code, 403)

        # Active staff -> 200 JSON
        self.client.force_login(self.manager)
        resp = self.client.get("/staff/chat/unread-count/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"unread": 0})

    def test_chat_rejects_malformed_recipient_self_dm_and_oversized_body(self) -> None:
        from core.models import StaffMessage

        self.client.force_login(self.manager)

        # Non-integer recipient must not 500
        resp_bad = self.client.post("/staff/chat/", {"recipient": "not-an-id", "body": "Hi"})
        self.assertEqual(resp_bad.status_code, 302)
        self.assertEqual(StaffMessage.objects.count(), 0)

        # Self-DM rejected
        self.client.post("/staff/chat/", {"recipient": str(self.manager.pk), "body": "Self"})
        self.assertEqual(StaffMessage.objects.count(), 0)

        # Guest recipient rejected
        self.client.post("/staff/chat/", {"recipient": str(self.guest.pk), "body": "To guest"})
        self.assertEqual(StaffMessage.objects.count(), 0)

        # Oversized body (>4000 chars) rejected
        self.client.post("/staff/chat/", {"body": "A" * 4001})
        self.assertEqual(StaffMessage.objects.count(), 0)

    def test_direct_message_privacy_between_staff(self) -> None:
        # Manager sends DM strictly to Chef
        self.client.force_login(self.manager)
        self.client.post(
            "/staff/chat/",
            {"recipient": str(self.chef.pk), "subject": "Private DM", "body": "Secret menu note"},
        )

        # Chef sees 1 unread
        self.client.force_login(self.chef)
        self.assertEqual(self.client.get("/staff/chat/unread-count/").json(), {"unread": 1})

        # Content Manager sees 0 unread and cannot see the DM in chat
        self.client.force_login(self.content)
        self.assertEqual(self.client.get("/staff/chat/unread-count/").json(), {"unread": 0})
        chat_resp = self.client.get("/staff/chat/")
        self.assertNotContains(chat_resp, "Secret menu note")


class Iteration10CrossProjectSecurityAuditTests(TestCase):
    def test_no_raw_safe_filter_and_all_target_blank_have_noopener(self) -> None:
        import re
        from pathlib import Path

        from django.conf import settings

        templates_dir = Path(settings.BASE_DIR) / "templates"
        target_blank_re = re.compile(r'<a\b[^>]*target="_blank"[^>]*>', re.IGNORECASE | re.DOTALL)

        for html_file in templates_dir.rglob("*.html"):
            content = html_file.read_text(encoding="utf-8", errors="ignore")
            rel_path = html_file.relative_to(settings.BASE_DIR)
            self.assertNotIn(
                "|safe",
                content,
                f"Avoid raw |safe filter in {rel_path}; use json_script or autoescaping.",
            )
            for match in target_blank_re.finditer(content):
                tag = match.group(0).lower()
                self.assertIn(
                    "noopener",
                    tag,
                    f"Missing rel='noopener noreferrer' on target=_blank in {rel_path}",
                )
                self.assertIn(
                    "noreferrer",
                    tag,
                    f"Missing rel='noopener noreferrer' on target=_blank in {rel_path}",
                )

    def test_all_staff_endpoints_deny_anonymous_and_guest(self) -> None:
        guest = User.objects.create_user(username="iter10_guest", password="StrongPassword123!")
        UserProfile.objects.create(user=guest, role=UserProfile.Role.GUEST)

        staff_get_urls = (
            "/staff/manager/",
            "/staff/kitchen/",
            "/staff/content/",
            "/staff/chat/",
        )
        for url in staff_get_urls:
            anon_resp = self.client.get(url)
            self.assertEqual(anon_resp.status_code, 302, f"Anonymous should be redirected on {url}")

        self.client.force_login(guest)
        for url in staff_get_urls:
            guest_resp = self.client.get(url)
            self.assertEqual(guest_resp.status_code, 302, f"Guest should be denied on {url}")


class RateLimitSecurityTests(TestCase):
    def setUp(self) -> None:
        from django.core.cache import cache

        cache.clear()

    def tearDown(self) -> None:
        from django.core.cache import cache

        cache.clear()

    def test_staff_login_rate_limited_after_five_attempts(self) -> None:
        for _ in range(5):
            resp = self.client.post(
                "/staff/login/",
                {"username": "nonexistent", "password": "wrong"},
            )
            self.assertEqual(resp.status_code, 200)

        blocked = self.client.post(
            "/staff/login/",
            {"username": "nonexistent", "password": "wrong"},
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked["Retry-After"], "60")
        self.assertTrue(
            SecurityAuditLog.objects.filter(action="rate_limit_exceeded").exists()
        )

    def test_newsletter_ajax_rate_limited_returns_json_429(self) -> None:
        for i in range(5):
            resp = self.client.post(
                "/reservations/newsletter/",
                {"email": f"rl{i}@example.com"},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            self.assertIn(resp.status_code, (200, 400))

        blocked = self.client.post(
            "/reservations/newsletter/",
            {"email": "rl_extra@example.com"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.json()["status"], "error")


class SuperadminHandoverTests(TestCase):
    def setUp(self) -> None:
        self.owner = User.objects.create_superuser(
            username="handover_owner",
            email="owner@savoure.example",
            password="OwnerPassword123!",
        )
        UserProfile.objects.create(user=self.owner, role=UserProfile.Role.SUPERADMIN)

        self.tech = User.objects.create_user(
            username="handover_tech",
            email="tech@savoure.example",
            password="TechPassword123!",
            is_staff=True,
            is_superuser=False,
        )
        UserProfile.objects.create(user=self.tech, role=UserProfile.Role.TECH_ADMIN)

        self.manager = User.objects.create_user(
            username="handover_mgr",
            email="mgr@savoure.example",
            password="MgrPassword123!",
            is_staff=False,
        )
        UserProfile.objects.create(user=self.manager, role=UserProfile.Role.MANAGER)

    def test_full_three_step_atomic_handover_happy_path(self) -> None:
        from core.models import SuperadminHandover

        # Step 1: Owner initiates handover to Tech-Admin, choosing outgoing_role=TECH_ADMIN
        self.client.force_login(self.owner)
        resp_init = self.client.post(
            "/staff/superadmin/handover/initiate/",
            {
                "recipient_id": str(self.tech.pk),
                "outgoing_role": UserProfile.Role.TECH_ADMIN,
                "current_password": "OwnerPassword123!",
            },
        )
        self.assertEqual(resp_init.status_code, 302)
        handover = SuperadminHandover.objects.get(initiator=self.owner, recipient=self.tech)
        self.assertEqual(handover.status, SuperadminHandover.Status.PENDING_ACCEPTANCE)

        # Cannot confirm before recipient accepts
        self.client.post(
            f"/staff/superadmin/handover/{handover.pk}/confirm/",
            {"current_password": "OwnerPassword123!", "confirm_transfer": "yes"},
        )
        handover.refresh_from_db()
        self.assertEqual(handover.status, SuperadminHandover.Status.PENDING_ACCEPTANCE)

        # Step 2: Recipient explicitly accepts with password re-authentication
        self.client.force_login(self.tech)
        resp_accept = self.client.post(
            f"/staff/superadmin/handover/{handover.pk}/accept/",
            {"current_password": "TechPassword123!"},
        )
        self.assertEqual(resp_accept.status_code, 302)
        handover.refresh_from_db()
        self.assertEqual(handover.status, SuperadminHandover.Status.ACCEPTED)

        # Step 3: Owner confirms atomically with password re-authentication
        self.client.force_login(self.owner)
        resp_confirm = self.client.post(
            f"/staff/superadmin/handover/{handover.pk}/confirm/",
            {"current_password": "OwnerPassword123!", "confirm_transfer": "yes"},
        )
        self.assertEqual(resp_confirm.status_code, 302)

        handover.refresh_from_db()
        self.owner.refresh_from_db()
        self.tech.refresh_from_db()
        self.assertEqual(handover.status, SuperadminHandover.Status.COMPLETED)
        self.assertEqual(self.owner.profile.role, UserProfile.Role.TECH_ADMIN)
        self.assertFalse(self.owner.is_superuser)
        self.assertTrue(self.owner.is_staff)
        self.assertEqual(self.tech.profile.role, UserProfile.Role.SUPERADMIN)
        self.assertTrue(self.tech.is_superuser)
        self.assertTrue(self.tech.is_staff)
        self.assertEqual(
            UserProfile.objects.filter(role=UserProfile.Role.SUPERADMIN, is_blocked=False).count(),
            1,
        )
        self.assertTrue(
            SecurityAuditLog.objects.filter(action="superadmin_handover_completed").exists()
        )

    def test_tech_admin_cannot_initiate_or_bypass_handover(self) -> None:
        from core.models import SuperadminHandover

        self.client.force_login(self.tech)
        self.assertEqual(self.client.get("/staff/superadmin/handover/").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/staff/superadmin/handover/initiate/",
                {
                    "recipient_id": str(self.manager.pk),
                    "outgoing_role": UserProfile.Role.GUEST,
                    "current_password": "TechPassword123!",
                },
            ).status_code,
            403,
        )
        self.assertFalse(SuperadminHandover.objects.exists())

    def test_wrong_password_and_cancel_leave_ownership_unchanged(self) -> None:
        from core.models import SuperadminHandover

        self.client.force_login(self.owner)
        # Wrong password rejected
        self.client.post(
            "/staff/superadmin/handover/initiate/",
            {
                "recipient_id": str(self.tech.pk),
                "outgoing_role": UserProfile.Role.TECH_ADMIN,
                "current_password": "WrongPassword!",
            },
        )
        self.assertFalse(SuperadminHandover.objects.exists())

        # Valid initiate then cancel
        self.client.post(
            "/staff/superadmin/handover/initiate/",
            {
                "recipient_id": str(self.tech.pk),
                "outgoing_role": UserProfile.Role.TECH_ADMIN,
                "current_password": "OwnerPassword123!",
            },
        )
        handover = SuperadminHandover.objects.get()
        self.client.post(f"/staff/superadmin/handover/{handover.pk}/cancel/")
        handover.refresh_from_db()
        self.assertEqual(handover.status, SuperadminHandover.Status.CANCELLED)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.profile.role, UserProfile.Role.SUPERADMIN)


class ReservationFormAndRegisterFixTests(TestCase):
    def test_reservation_form_phone_optional_and_guests_max_eight(self) -> None:
        from datetime import date, timedelta

        from django.urls import reverse

        from reservations.forms import ReservationForm

        future_date = (date.today() + timedelta(days=20)).isoformat()
        form_no_phone = ReservationForm(
            data={
                "name": "Oleksii Boiko",
                "email": "guest@example.com",
                "phone": "",
                "date": future_date,
                "time": "19:00",
                "guests": "2",
                "table_number": "1",
            }
        )
        self.assertTrue(form_no_phone.is_valid(), form_no_phone.errors)
        self.assertNotIn("required", form_no_phone.fields["phone"].widget.attrs)

        page_resp = self.client.get(reverse("reservations:reserve"))
        self.assertEqual(page_resp.status_code, 200)
        html = page_resp.content.decode()
        self.assertIn('id="phone" name="phone"', html)
        phone_tag = html.split('id="phone"')[1].split(">")[0]
        self.assertNotIn("required", phone_tag)
        guests_tag = html.split('id="guests"')[1].split(">")[0]
        self.assertIn('max="8"', guests_tag)

        form_too_many = ReservationForm(
            data={
                "name": "Big Party",
                "email": "party@example.com",
                "phone": "",
                "date": future_date,
                "time": "19:00",
                "guests": "9",
                "table_number": "1",
            }
        )
        self.assertFalse(form_too_many.is_valid())
        self.assertIn("guests", form_too_many.errors)

    def test_guest_register_accepts_first_and_last_name_with_space(self) -> None:
        from django.core.cache import cache

        cache.clear()
        resp = self.client.post(
            "/guest/register/",
            {
                "username": "Oleksii Boiko",
                "email": "oleksii@savoure.example",
                "password": "VeryStrongPassword987!",
            },
        )
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(username="Oleksii_Boiko")
        self.assertEqual(user.first_name, "Oleksii")
        self.assertEqual(user.last_name, "Boiko")
        self.assertEqual(user.profile.role, UserProfile.Role.GUEST)

    def test_email_outbox_registered_readonly_and_500_logs_system_error(self) -> None:
        from django.contrib.auth.models import AnonymousUser

        from config.urls import custom_server_error
        from reservations.models import EmailOutbox

        self.assertTrue(admin.site.is_registered(EmailOutbox))

        factory = RequestFactory()
        req = factory.get("/broken-test-path/")
        req.user = AnonymousUser()
        resp = custom_server_error(req)
        self.assertEqual(resp.status_code, 500)
        self.assertTrue(
            SystemErrorLog.objects.filter(
                error_code="500",
                path="/broken-test-path/",
            ).exists()
        )


class SecurityHardeningAuditTests(TestCase):
    def setUp(self) -> None:
        from django.core.cache import cache

        cache.clear()

    def tearDown(self) -> None:
        from django.core.cache import cache

        cache.clear()

    def test_open_redirect_blocked_on_contact_and_newsletter_referer(self) -> None:
        evil_referer = "https://evil.example/phish"
        contact_resp = self.client.post(
            "/reservations/contact/",
            {
                "name": "Guest",
                "email": "guest@example.com",
                "message": "Hello",
            },
            HTTP_REFERER=evil_referer,
        )
        self.assertEqual(contact_resp.status_code, 302)
        self.assertEqual(contact_resp["Location"], "/")

        news_resp = self.client.post(
            "/reservations/newsletter/",
            {"email": "safe@example.com"},
            HTTP_REFERER=evil_referer,
        )
        self.assertEqual(news_resp.status_code, 302)
        self.assertEqual(news_resp["Location"], "/")

    def test_backstage_login_rate_limited_and_csp_header_present(self) -> None:
        home_resp = self.client.get("/")
        self.assertIn("Content-Security-Policy", home_resp)
        self.assertIn("frame-ancestors 'none'", home_resp["Content-Security-Policy"])
        self.assertIn("base-uri 'self'", home_resp["Content-Security-Policy"])

        for _ in range(5):
            resp = self.client.post(
                "/backstage/login/",
                {"username": "admin_brute", "password": "wrong"},
            )
            self.assertIn(resp.status_code, (200, 302))

        blocked = self.client.post(
            "/backstage/login/",
            {"username": "admin_brute", "password": "wrong"},
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked["Retry-After"], "60")
        self.assertIn("Content-Security-Policy", blocked)


class Iteration16MapCspAndMenuLanguageTests(TestCase):
    def test_location_page_csp_allows_google_maps_and_blocks_framing(self) -> None:
        resp = self.client.get("/location/")
        self.assertEqual(resp.status_code, 200)
        csp = resp["Content-Security-Policy"]
        self.assertIn("https://maps.googleapis.com", csp)
        self.assertIn("https://maps.gstatic.com", csp)
        self.assertIn("frame-src 'self' https://www.google.com https://maps.google.com", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("object-src 'none'", csp)

    def test_menu_shows_only_active_language_for_categories_and_weight(self) -> None:
        from decimal import Decimal

        from menu.models import Category, Dish

        cat = Category.objects.create(
            name="Закуски (Appetizers)",
            slug="appetizers-i16",
            order=1,
        )
        Dish.objects.create(
            title="Spicy Tuna Tartare",
            slug="spicy-tuna-tartare-i16",
            description="Fresh tuna.",
            price=Decimal("14.00"),
            weight_grams=250,
            category=cat,
            is_available=True,
        )

        en_resp = self.client.get("/menu/")
        self.assertEqual(en_resp.status_code, 200)
        en_html = en_resp.content.decode()
        self.assertIn("Appetizers", en_html)
        self.assertIn("(250 g)", en_html)
        self.assertNotIn("Закуски (Appetizers)", en_html)
        self.assertNotIn("(вага 250 г)", en_html)

        uk_resp = self.client.get("/uk/menu/")
        self.assertEqual(uk_resp.status_code, 200)
        uk_html = uk_resp.content.decode()
        self.assertIn("Закуски", uk_html)
        self.assertIn("(вага 250 г)", uk_html)
        self.assertNotIn("Закуски (Appetizers)", uk_html)
        self.assertNotIn("(250 g)", uk_html)


class Iteration17BackstageUxTests(TestCase):
    def setUp(self) -> None:
        self.owner = User.objects.create_superuser(
            username="owner_i17",
            email="owner17@example.com",
            password="StrongPassword123!",
        )
        UserProfile.objects.update_or_create(
            user=self.owner,
            defaults={"role": UserProfile.Role.SUPERADMIN, "is_blocked": False},
        )
        self.manager = User.objects.create_user(
            username="mgr_i17",
            email="mgr17@example.com",
            password="StrongPassword123!",
        )
        UserProfile.objects.update_or_create(
            user=self.manager,
            defaults={"role": UserProfile.Role.MANAGER, "is_blocked": False},
        )
        self.chef = User.objects.create_user(
            username="chef_i17",
            email="chef17@example.com",
            password="StrongPassword123!",
        )
        UserProfile.objects.update_or_create(
            user=self.chef,
            defaults={"role": UserProfile.Role.CHEF, "is_blocked": False},
        )
        self.guest = User.objects.create_user(
            username="guest_i17",
            email="guest17@example.com",
            password="StrongPassword123!",
        )
        UserProfile.objects.update_or_create(
            user=self.guest,
            defaults={"role": UserProfile.Role.GUEST, "is_blocked": False},
        )

    def test_role_proxy_admin_changelists_filter_users_by_role(self) -> None:
        self.client.force_login(self.owner)

        mgr_resp = self.client.get("/backstage/auth/user/?profile__role__exact=manager")
        self.assertEqual(mgr_resp.status_code, 200)
        mgr_html = mgr_resp.content.decode()
        self.assertIn("mgr_i17", mgr_html)
        self.assertNotIn("chef_i17", mgr_html)
        self.assertNotIn("guest_i17", mgr_html)

        chef_resp = self.client.get("/backstage/auth/user/?profile__role__exact=chef")
        self.assertEqual(chef_resp.status_code, 200)
        chef_html = chef_resp.content.decode()
        self.assertIn("chef_i17", chef_html)
        self.assertNotIn("mgr_i17", chef_html)

        guest_resp = self.client.get("/backstage/auth/user/?profile__role__exact=guest")
        self.assertEqual(guest_resp.status_code, 200)
        guest_html = guest_resp.content.decode()
        self.assertIn("guest_i17", guest_html)
        self.assertNotIn("mgr_i17", guest_html)

    def test_floorplan_today_default_occasion_badges_and_sidebar_counters(self) -> None:
        import json
        from datetime import date, time, timedelta

        from reservations.models import ContactMessage, Reservation

        Reservation.objects.create(
            name="Rom Guest",
            email="rom@example.com",
            date=date.today() + timedelta(days=5),
            time=time(19, 0),
            guests=2,
            status=Reservation.Status.PENDING,
            special_request="romantic dinner",
        )
        Reservation.objects.create(
            name="Anniv Guest",
            email="anniv@example.com",
            date=date.today() + timedelta(days=6),
            time=time(20, 0),
            guests=2,
            status=Reservation.Status.AWAITING_CONFIRMATION,
            special_request="Заручини",
        )
        ContactMessage.objects.create(
            name="New Contact",
            email="c@example.com",
            message="Hello",
            is_processed=False,
        )
        SystemErrorLog.objects.create(
            error_code="500",
            path="/err/",
            method="GET",
            status=SystemErrorLog.Status.NEW,
        )

        self.client.force_login(self.owner)
        resp = self.client.get("/backstage/reservations/reservation/")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()

        self.assertIn('id="admin-floorplan-date-select" data-today="', html)
        self.assertIn("occasion-badge--romantic", html)
        self.assertIn("occasion-badge--anniversary", html)

        marker = '<script id="backstage-badges-data" type="application/json">'
        self.assertIn(marker, html)
        raw_json = html.split(marker)[1].split("</script>")[0]
        badges = json.loads(raw_json)
        self.assertEqual(badges["/backstage/reservations/reservation/"], 2)
        self.assertEqual(badges["/backstage/reservations/contactmessage/"], 1)
        self.assertEqual(badges["/backstage/core/systemerrorlog/"], 1)

    def test_backstage_changelist_expires_stale_awaiting_confirmation_reservations(self) -> None:
        from datetime import date, time, timedelta

        from django.utils import timezone

        from reservations.models import Reservation

        stale = Reservation.objects.create(
            name="Stale Guest",
            email="stale@example.com",
            date=date.today() + timedelta(days=10),
            time=time(20, 0),
            guests=2,
            status=Reservation.Status.AWAITING_CONFIRMATION,
        )
        Reservation.objects.filter(pk=stale.pk).update(
            created_at=timezone.now() - timedelta(hours=13)
        )

        self.client.force_login(self.owner)
        resp = self.client.get("/backstage/reservations/reservation/")
        self.assertEqual(resp.status_code, 200)
        stale.refresh_from_db()
        self.assertEqual(stale.status, Reservation.Status.EXPIRED)

    def test_backstage_list_editable_save_without_contact(self) -> None:
        from datetime import date, time, timedelta

        from reservations.models import Reservation

        walkin = Reservation.objects.create(
            name="Walkin Taras",
            source=Reservation.Source.MANAGER_PHONE,
            email="",
            phone="",
            date=date.today() + timedelta(days=7),
            time=time(18, 0),
            guests=2,
            status=Reservation.Status.PENDING,
        )
        self.client.force_login(self.owner)
        post_resp = self.client.post(
            "/backstage/reservations/reservation/",
            {
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "1",
                "form-MIN_NUM_FORMS": "0",
                "form-MAX_NUM_FORMS": "1000",
                "form-0-id": str(walkin.pk),
                "form-0-table_number": "3",
                "form-0-status": Reservation.Status.CONFIRMED,
                "_save": "Save",
            },
        )
        self.assertEqual(post_resp.status_code, 302)
        walkin.refresh_from_db()
        self.assertEqual(walkin.status, Reservation.Status.CONFIRMED)
        self.assertEqual(walkin.table_number, 3)


class Iteration18BilingualI18nTests(TestCase):
    def test_public_pages_render_active_language_en_and_uk(self) -> None:
        en_home = self.client.get("/").content.decode()
        self.assertIn("Contact Us", en_home)
        self.assertIn("Opening Hours", en_home)

        uk_home = self.client.get("/uk/").content.decode()
        self.assertIn("Зв'яжіться з нами", uk_home)
        self.assertIn("Години роботи", uk_home)

        en_loc = self.client.get("/location/").content.decode()
        self.assertIn("Our Restaurant Location", en_loc)
        self.assertIn("Route to restaurant", en_loc)

        uk_loc = self.client.get("/uk/location/").content.decode()
        self.assertIn("Розташування нашого ресторану", uk_loc)
        self.assertIn("Маршрут до ресторану", uk_loc)

        en_res = self.client.get("/reservations/").content.decode()
        self.assertIn("Savoure Restaurant Floor Plan", en_res)
        self.assertNotIn("План зали ресторану Savoure", en_res)

        uk_res = self.client.get("/uk/reservations/").content.decode()
        self.assertIn("План зали ресторану Savoure", uk_res)
        self.assertIn("Бронювання столика", uk_res)

    def test_backstage_includes_language_switcher(self) -> None:
        owner = User.objects.create_superuser(
            username="owner_i18",
            email="owner18@example.com",
            password="StrongPassword123!",
        )
        UserProfile.objects.update_or_create(
            user=owner,
            defaults={"role": UserProfile.Role.SUPERADMIN, "is_blocked": False},
        )
        self.client.force_login(owner)
        resp = self.client.get("/backstage/")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('class="admin-lang-switch"', html)
        self.assertIn('action="/i18n/setlang/"', html)

        # Switching to UK via /i18n/setlang/ must actually render /backstage/ in Ukrainian
        set_uk = self.client.post("/i18n/setlang/", {"language": "uk", "next": "/backstage/"})
        self.assertEqual(set_uk.status_code, 302)
        uk_resp = self.client.get("/backstage/")
        self.assertEqual(uk_resp.status_code, 200)
        self.assertEqual(uk_resp.headers.get("Content-Language"), "uk")
        uk_html = uk_resp.content.decode()
        self.assertIn("Бронювання", uk_html)
        self.assertIn("Гості", uk_html)

    def test_no_hardcoded_cyrillic_in_html_templates(self) -> None:
        import re
        from pathlib import Path

        from django.conf import settings

        cyrillic_re = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")
        templates_dir = Path(settings.BASE_DIR) / "templates"
        offenders: list[str] = []
        for html_file in sorted(templates_dir.rglob("*.html")):
            text = html_file.read_text(encoding="utf-8")
            if cyrillic_re.search(text):
                offenders.append(str(html_file.relative_to(settings.BASE_DIR)))
        self.assertEqual(
            offenders,
            [],
            f"Hardcoded Cyrillic found in HTML templates (use i18n trans tags): {offenders}",
        )
