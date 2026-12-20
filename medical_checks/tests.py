from django.test import TestCase

from employees.models import Employee
from medical_checks.models import MedicalCheck
from organization.models import Department, Position


class MedicalChecksModelsTests(TestCase):
    def setUp(self):
        department = Department.objects.create(name="Отдел")
        position = Position.objects.create(name="Инженер", department=department)
        self.employee = Employee.objects.create(
            first_name="Мария",
            last_name="Медик",
            position=position,
            department=department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )

    def test_medical_check_properties(self):
        check = MedicalCheck.objects.create(
            employee=self.employee,
            check_date="2025-01-01",
            next_check_date="2026-01-01",
        )
        self.assertFalse(check.is_overdue)
        self.assertIsNotNone(check.days_to_expire)

    def test_medical_check_list_view(self):
        from django.urls import reverse

        response = self.client.get(reverse("medical_checks:medical_check_list"))
        self.assertEqual(response.status_code, 200)
