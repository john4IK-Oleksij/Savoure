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
