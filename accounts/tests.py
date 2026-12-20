import pytest
from django.test import SimpleTestCase
pytestmark = pytest.mark.django_db


class AccountsBasicTests(SimpleTestCase):
    def test_django_is_configured(self):
        from django.conf import settings

        self.assertTrue(settings.configured)

