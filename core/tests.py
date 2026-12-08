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
