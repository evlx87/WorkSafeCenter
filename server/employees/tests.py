from django.contrib.auth.models import User
from django.test import TestCase

import uuid

from employees.models import Employee
from organization.models import Department, Position


class EmployeesModelsTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(
            name=f"Отдел тестирования {uuid.uuid4()}")
        self.position = Position.objects.create(
            name=f"Инженер-рабочий {uuid.uuid4()}", department=self.department)

    def test_employee_str(self):
        employee = Employee.objects.create(
            first_name="Иван",
            last_name="Петров",
            middle_name="Сергеевич",
            position=self.position,
            department=self.department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )
        self.assertEqual(str(employee), "Петров Иван Сергеевич")

    def test_termination_date_deactivates_employee(self):
        employee = Employee.objects.create(
            first_name="Мария",
            last_name="Сидорова",
            position=self.position,
            department=self.department,
            birth_date="1988-05-05",
            hire_date="2023-03-03",
            is_active=True,
        )
        employee.termination_date = "2025-01-01"
        employee.save()
        self.assertFalse(Employee.objects.get(pk=employee.pk).is_active)

    def test_employee_form_accepts_minimal_data(self):
        from employees.forms import EmployeeForm

        form = EmployeeForm(
            data={
                "first_name": "Олег",
                "last_name": "Кузнецов",
                "birth_date": "1991-02-02",
                "hire_date": "2024-02-02",
                "position": self.position.pk,
                "department": self.department.pk,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)


class EmployeesViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            "admin", "admin@example.com", "pass")
        self.client.login(username="admin", password="pass")
        self.department = Department.objects.create(name="Отдел ИТ")
        self.position = Position.objects.create(
            name="Программист", department=self.department)

    def test_employee_list_view(self):
        from django.urls import reverse

        Employee.objects.create(
            first_name="Анна",
            last_name="Иванова",
            position=self.position,
            department=self.department,
            birth_date="1992-03-03",
            hire_date="2024-03-03",
        )
        response = self.client.get(reverse("employees:employee_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Иванова")

    def test_employee_detail_view(self):
        from django.urls import reverse

        employee = Employee.objects.create(
            first_name="Пётр",
            last_name="Васечкин",
            position=self.position,
            department=self.department,
            birth_date="1993-04-04",
            hire_date="2024-04-04",
        )
        response = self.client.get(
            reverse("employees:employee_detail", args=[employee.pk]))
        self.assertEqual(response.status_code, 200)

    def test_employee_create_view(self):
        from django.urls import reverse

        response = self.client.post(
            reverse("employees:employee_create"),
            {
                "first_name": "Новый",
                "last_name": "Сотрудник",
                "birth_date": "1995-06-06",
                "hire_date": "2025-06-06",
                "department": self.department.pk,
                "position": self.position.pk,
            },
        )
        self.assertEqual(Employee.objects.filter(
            last_name="Сотрудник").count(), 1)
        self.assertEqual(response.status_code, 302)

    def test_employee_delete_view(self):
        from django.urls import reverse

        employee = Employee.objects.create(
            first_name="Удаляемый",
            last_name="Тестов",
            position=self.position,
            department=self.department,
            birth_date="1990-07-07",
            hire_date="2024-07-07",
        )
        response = self.client.post(
            reverse("employees:employee_delete", args=[employee.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Employee.objects.filter(pk=employee.pk).count(), 0)
