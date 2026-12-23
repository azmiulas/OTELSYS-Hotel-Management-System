from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse


class CentralUserManagementTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="central-admin",
            email="admin@example.test",
            password="Central!AdminPassword2026",
        )
        self.client.force_login(self.admin)

    def test_superuser_can_open_user_management_for_cheya(self):
        response = self.client.get(reverse("user_management"), {"hotel": "default"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Yeni kullanıcı tanımla")
        self.assertContains(response, "Cheya Hotel")
        self.assertContains(response, "Aston Hotel")

    def test_superuser_can_create_a_receptionist_account_with_role(self):
        response = self.client.post(reverse("user_management"), {
            "hotel": "default",
            "action": "create",
            "first_name": "Deniz",
            "last_name": "Kaya",
            "username": "deniz.resepsiyon",
            "email": "deniz@example.test",
            "password": "Cedar!Moon#2026Hotel",
            "role": "receptionist",
        })
        self.assertRedirects(response, reverse("user_management") + "?hotel=default")
        user = get_user_model().objects.get(username="deniz.resepsiyon")
        self.assertTrue(user.check_password("Cedar!Moon#2026Hotel"))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.groups.filter(name="receptionist").exists())


    def test_central_admin_can_assign_housekeeping_manager_role(self):
        response = self.client.post(reverse("user_management"), {
            "hotel": "aston",
            "action": "create",
            "first_name": "Furkan",
            "username": "FURKAN.hkmanager.test",
            "password": "Cedar!Moon#2026Hotel",
            "role": "housekeeping_manager",
        })
        self.assertRedirects(response, reverse("user_management") + "?hotel=aston")
        user = get_user_model().objects.get(username="FURKAN.hkmanager.test")
        self.assertTrue(user.groups.filter(name="housekeeping_manager").exists())

    def test_superuser_can_deactivate_and_reactivate_staff_account(self):
        staff = get_user_model().objects.create_user(
            username="staff-toggle",
            password="Cedar!Moon#2026Hotel",
        )
        url = reverse("user_management")
        response = self.client.post(url, {
            "hotel": "default",
            "action": "toggle",
            "user_id": staff.pk,
        })
        self.assertRedirects(response, url + "?hotel=default")
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)

        self.client.post(url, {
            "hotel": "default",
            "action": "toggle",
            "user_id": staff.pk,
        })
        staff.refresh_from_db()
        self.assertTrue(staff.is_active)

    def test_non_superuser_cannot_open_central_user_management(self):
        self.client.force_login(get_user_model().objects.create_user(
            username="ordinary-staff",
            password="Cedar!Moon#2026Hotel",
        ))
        response = self.client.get(reverse("user_management"))
        self.assertEqual(response.status_code, 403)

    def test_receptionist_role_is_blocked_from_cash_module(self):
        staff = get_user_model().objects.create_user(
            username="restricted-receptionist",
            password="Cedar!Moon#2026Hotel",
        )
        role = Group.objects.create(name="receptionist")
        staff.groups.add(role)
        self.client.force_login(staff)
        response = self.client.get(reverse("cash_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_receptionist_role_can_access_reservations(self):
        staff = get_user_model().objects.create_user(
            username="reservation-receptionist",
            password="Cedar!Moon#2026Hotel",
        )
        role = Group.objects.create(name="receptionist")
        staff.groups.add(role)
        self.client.force_login(staff)
        response = self.client.get(reverse("reservation_list"))
        self.assertNotEqual(response.status_code, 403)


    def test_central_admin_can_edit_existing_staff_role(self):
        staff = get_user_model().objects.create_user(
            username="DILOR",
            password="Cedar!Moon#2026Hotel",
            first_name="Dilor",
            last_name="Mirzayeva",
            email="dilor@example.test",
        )
        staff.groups.add(Group.objects.create(name="housekeeping"))
        response = self.client.post(reverse("user_management"), {
            "hotel": "aston",
            "action": "edit",
            "user_id": staff.pk,
            "first_name": "Dilor",
            "last_name": "Mirzayeva",
            "email": "dilor@example.test",
            "role": "housekeeping_manager",
        })
        self.assertRedirects(response, reverse("user_management") + "?hotel=aston")
        staff.refresh_from_db()
        self.assertTrue(staff.groups.filter(name="housekeeping_manager").exists())
        self.assertFalse(staff.groups.filter(name="housekeeping").exists())
        self.assertTrue(staff.check_password("Cedar!Moon#2026Hotel"))


class HotelManagerUserManagementTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(username="aston-manager", password="Cedar!Moon#2026Hotel")
        self.manager.groups.add(Group.objects.create(name="hotel_manager"))
        self.client.force_login(self.manager)

    def test_hotel_manager_can_open_own_user_management_screen(self):
        response = self.client.get(reverse("user_management"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Yeni kullanıcı tanımla")
        self.assertNotContains(response, "user-hotel-select")
        self.assertContains(response, "Housekeeping Müdürü")
        self.assertContains(response, "Teknik")
        self.assertContains(response, "Servis")
        self.assertContains(response, "Bellboy")

    def test_hotel_manager_can_create_receptionist_in_own_hotel(self):
        response = self.client.post(reverse("user_management"), {
            "hotel": "aston", "action": "create", "first_name": "Deniz",
            "last_name": "Kaya", "username": "aston.resepsiyon",
            "password": "Cedar!Moon#2026Hotel", "role": "receptionist",
        })
        self.assertRedirects(response, reverse("user_management"))
        created = get_user_model().objects.get(username="aston.resepsiyon")
        self.assertTrue(created.groups.filter(name="receptionist").exists())
        self.assertFalse(created.is_superuser)

    def test_hotel_manager_cannot_assign_another_manager_role(self):
        response = self.client.post(reverse("user_management"), {
            "action": "create", "username": "second-manager",
            "password": "Cedar!Moon#2026Hotel", "role": "hotel_manager",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="second-manager").exists())

    def test_hotel_manager_cannot_deactivate_themselves(self):
        response = self.client.post(reverse("user_management"), {"action": "toggle", "user_id": self.manager.pk})
        self.assertRedirects(response, reverse("user_management"))
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)

class SharedRoomPlanLandingTests(TestCase):
    def test_housekeeping_manager_opens_shared_room_plan_not_department_dashboard(self):
        user = get_user_model().objects.create_user(
            username="hk-manager-room-plan",
            password="Cedar!Moon#2026Hotel",
        )
        user.groups.add(Group.objects.create(name="housekeeping_manager"))
        self.client.force_login(user)
        response = self.client.get(reverse("rooms"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hotel/rooms.html")
        self.assertTemplateNotUsed(response, "hotel/housekeeping_manager.html")
