import pytest

from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from django.contrib.auth.models import User

pytestmark = pytest.mark.django_db


class AccountsBasicTests(SimpleTestCase):
    def test_django_is_configured(self):
        from django.conf import settings

        self.assertTrue(settings.configured)


class LoginRequiredMiddlewareTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("admin_mw", "admin@example.com", "pass")
        self.client = Client()

    def _get(self, path):
        return self.client.get(path, follow=False)

    def test_admin_prefix_is_public(self):
        response = self._get("/admin/login/")
        self.assertNotEqual(response.status_code, 302)

    def test_static_prefix_is_public(self):
        response = self._get("/static/nonexistent.js")
        self.assertNotEqual(response.status_code, 302)

    def test_media_prefix_is_public(self):
        response = self._get("/media/nonexistent.pdf")
        self.assertNotEqual(response.status_code, 302)

    def test_accounts_login_is_public(self):
        response = self._get("/accounts/login/")
        self.assertNotEqual(response.status_code, 302)

    def test_other_accounts_route_redirects_to_login(self):
        response = self._get("/accounts/profile/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=", response["Location"])

    def test_organization_prefix_is_public(self):
        response = self._get("/organization/")
        self.assertNotEqual(response.status_code, 302)

    def test_reports_prefix_is_public(self):
        response = self._get("/reports/")
        self.assertNotEqual(response.status_code, 302)

    def test_documents_prefix_is_public(self):
        response = self._get("/documents/")
        self.assertNotEqual(response.status_code, 302)

    def test_incidents_prefix_is_public(self):
        response = self._get("/incidents/")
        self.assertNotEqual(response.status_code, 302)

    def test_medical_checks_prefix_is_public(self):
        response = self._get("/medical-checks/")
        self.assertNotEqual(response.status_code, 302)

    def test_assessments_prefix_is_public(self):
        response = self._get("/assessments/")
        self.assertNotEqual(response.status_code, 302)

    def test_notifications_prefix_is_public(self):
        response = self._get("/notifications/")
        self.assertNotEqual(response.status_code, 302)

    def test_employees_route_redirects_to_login(self):
        response = self._get("/employees/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=", response["Location"])

    def test_root_route_redirects_to_login(self):
        response = self._get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=/", response["Location"])

    def test_root_route_redirects_to_login(self):
        response = self._get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=/", response["Location"])

    def test_root_redirects_to_login(self):
        response = self._get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=/", response["Location"])

