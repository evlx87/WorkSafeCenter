from django.contrib.auth.models import User
from django.test import TestCase

import uuid

from organization.models import Department, Position
from employees.models import Employee
from notifications.models import Notification


class NotificationsModelsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            "admin", "admin@example.com", "pass")
        self.client.login(username="admin", password="pass")
        self.department = Department.objects.create(
            name=f"Отдел уведомлений {uuid.uuid4()}")
        self.position = Position.objects.create(
            name=f"Специалист {uuid.uuid4()}", department=self.department)
        self.employee = Employee.objects.create(
            first_name="Тест",
            last_name="Уведомление",
            position=self.position,
            department=self.department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )

    def test_notification_str_and_defaults(self):
        notification = Notification.objects.create(
            employee=self.employee,
            notification_type="MEDICAL",
            message="Пройдите медосмотр",
        )
        self.assertEqual(notification.notification_type, "MEDICAL")
        self.assertFalse(notification.is_sent)

    def test_notification_list_view(self):
        from django.urls import reverse

        response = self.client.get(reverse("notifications:notification_list"))
        self.assertEqual(response.status_code, 200)
