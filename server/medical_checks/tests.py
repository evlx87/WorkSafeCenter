from django.contrib.auth.models import User
from django.test import TestCase

import uuid

from employees.models import Employee
from medical_checks.models import MedicalCheck
from organization.models import Department, Position


class MedicalChecksModelsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            "admin", "admin@example.com", "pass")
        department = Department.objects.create(name=f"Отдел {uuid.uuid4()}")
        position = Position.objects.create(
            name=f"Инженер {uuid.uuid4()}", department=department)
        self.employee = Employee.objects.create(
            first_name="Мария",
            last_name="Медик",
            position=position,
            department=department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )

    def test_medical_check_properties(self):
        from datetime import date

        check = MedicalCheck.objects.create(
            employee=self.employee,
            check_date=date(2025, 1, 1),
            next_check_date=date(2027, 1, 1),
        )
        self.assertFalse(check.is_overdue)
        self.assertIsNotNone(check.days_to_expire)

    def test_medical_check_list_view(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        response = self.client.get(
            reverse("medical_checks:medical_check_list"))
        self.assertEqual(response.status_code, 200)
