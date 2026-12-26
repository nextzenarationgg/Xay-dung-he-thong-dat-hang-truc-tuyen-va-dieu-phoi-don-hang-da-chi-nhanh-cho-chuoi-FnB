import json

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import BranchMembership
from branches.models import Branch

User = get_user_model()


class StaffLoginTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Miêu Quán Test", address="Hà Nội",
        )

    def make_member(self, username, password, role, email=None):
        fields = {
            "username": username, "password": password, "role": role,
        }
        if email is not None:
            fields["email"] = email
        user = User.objects.create_user(**fields)
        BranchMembership.objects.create(user=user, branch=self.branch)
        return user

    def test_member_can_login_with_email_case_insensitive(self):
        user = self.make_member(
            "shipper-gmail", "123456a@", "delivery",
            email="Shipper.Gmail@Gmail.com",
        )

        response = self.client.post(
            reverse("login"),
            {"username": "  shipper.gmail@gmail.com  ", "password": "123456a@"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("branch_admin_dashboard"))
        self.assertEqual(str(self.client.session["_auth_user_id"]), str(user.pk))

    def test_login_with_shared_email_uses_matching_password(self):
        self.make_member(
            "shared-a", "pass-a-123", "branch_staff", email="shared@gmail.com",
        )
        second = self.make_member(
            "shared-b", "pass-b-123", "delivery", email="shared@gmail.com",
        )

        response = self.client.post(
            reverse("login"),
            {"username": "SHARED@Gmail.com", "password": "pass-b-123"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("branch_admin_dashboard"))
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(second.pk),
        )

    def test_customer_email_on_staff_login_is_guided_to_customer_portal(self):
        User.objects.create_user(
            username="customer-gmail",
            email="khachhang@gmail.com",
            password="test-password-123",
            role="customer",
        )

        response = self.client.post(
            reverse("login"),
            {"username": "KhachHang@Gmail.com", "password": "test-password-123"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "tài khoản khách hàng")
        self.assertContains(response, reverse("customer_signin_signup"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_password_for_email_shows_generic_error(self):
        self.make_member(
            "shipper-gmail-wrong", "123456a@", "delivery",
            email="shipper-wrong@gmail.com",
        )

        response = self.client.post(
            reverse("login"),
            {"username": "shipper-wrong@gmail.com", "password": "wrong-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "Tên đăng nhập, email hoặc mật khẩu không đúng.",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_delivery_member_can_login_with_trimmed_case_insensitive_username(self):
        user = self.make_member("user5", "123456a@", "delivery")

        response = self.client.post(
            reverse("login"),
            {"username": "  User5  ", "password": "123456a@"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("branch_admin_dashboard"))
        self.assertEqual(str(self.client.session["_auth_user_id"]), str(user.pk))
        self.assertEqual(
            self.client.get(reverse("branch_admin_dashboard")).status_code, 200,
        )

    def test_customer_account_on_staff_login_is_guided_to_customer_portal(self):
        User.objects.create_user(
            username="customer-x",
            password="test-password-123",
            role="customer",
        )

        response = self.client.post(
            reverse("login"),
            {"username": "customer-x", "password": "test-password-123"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "tài khoản khách hàng")
        self.assertContains(response, reverse("customer_signin_signup"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_adds_delivery_member_who_can_login_with_generated_password(self):
        admin = self.make_member("admin-login", "AdminPass123!", "branch_admin")
        self.client.force_login(admin)

        response = self.client.post(
            reverse("branch_member_add"),
            data=json.dumps({
                "username": "shipper-new",
                "full_name": "Shipper Mới",
                "role": "delivery",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["generated_password"])
        temp_password = body["temporary_password"]

        client = Client()
        login_response = client.post(
            reverse("login"),
            {"username": "shipper-new", "password": temp_password},
        )

        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response.url, reverse("branch_admin_dashboard"))
        self.assertEqual(
            client.get(reverse("branch_admin_dashboard")).status_code, 200,
        )

    def test_admin_adds_delivery_member_with_explicit_password_and_login(self):
        admin = self.make_member("admin-login2", "AdminPass123!", "branch_admin")
        self.client.force_login(admin)

        response = self.client.post(
            reverse("branch_member_add"),
            data=json.dumps({
                "username": "shipper-manual",
                "full_name": "Shipper Thủ Công",
                "role": "delivery",
                "password": "123456a@",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["generated_password"])
        self.assertNotIn("temporary_password", body)

        client = Client()
        login_response = client.post(
            reverse("login"),
            {"username": "shipper-manual", "password": "123456a@"},
        )

        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response.url, reverse("branch_admin_dashboard"))
        self.assertEqual(
            client.get(reverse("branch_admin_dashboard")).status_code, 200,
        )
