from django.test import TestCase

import uuid

from incidents.models import Incident
from employees.models import Employee
from organization.models import Department, Position


class IncidentsModelsTests(TestCase):
    def setUp(self):
        department = Department.objects.create(name=f"Отдел {uuid.uuid4()}")
        position = Position.objects.create(
            name=f"Инженер {uuid.uuid4()}", department=department)
        self.employee = Employee.objects.create(
            first_name="Иван",
            last_name="Тестов",
            position=position,
            department=department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )

    def test_incident_str_fields(self):
        incident = Incident.objects.create(
            employee=self.employee,
            incident_type="ACCIDENT",
            incident_date="2025-01-01 10:00",
            description="Тестовый инцидент",
        )
        self.assertEqual(incident.incident_type, "ACCIDENT")
        self.assertEqual(incident.description, "Тестовый инцидент")

    def test_incident_list_view(self):
        from django.urls import reverse

        response = self.client.get(reverse("incidents:incident_list"))
        self.assertEqual(response.status_code, 200)

    def test_incident_create_view(self):
        from django.urls import reverse

        response = self.client.post(
            reverse("incidents:incident_create"),
            {
                "employee": self.employee.pk,
                "incident_type": "MICROTRAUMA",
                "incident_date": "2025-02-02 09:00",
                "description": "Микротравма",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Incident.objects.count(), 1)
