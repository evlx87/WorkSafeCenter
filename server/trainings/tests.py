from django.contrib.auth.models import User
from django.test import TestCase

import uuid

from employees.models import Employee
from organization.models import Department, Position
from trainings.models import (
    Instruction,
    InstructionType,
    Training,
    TrainingCategory,
    TrainingProgram,
)


class TrainingsModelsTests(TestCase):
    def setUp(self):
        self.category = TrainingCategory.objects.create(
            code="SAFETY", name="Охрана труда"
        )
        self.program = TrainingProgram.objects.create(
            name="Программа А",
            category=self.category,
            hours=16,
            frequency_months=12,
        )
        self.instruction_type = InstructionType.objects.create(
            name="Вводный инструктаж",
            category="SAFETY",
            type_name="Вводный",
            frequency_months=0,
        )
        self.department = Department.objects.create(
            name=f"Отдел инструктажей {uuid.uuid4()}")
        self.position = Position.objects.create(
            name=f"Инженер {uuid.uuid4()}", department=self.department)

    def test_training_category_str(self):
        self.assertEqual(str(self.category), "Охрана труда")

    def test_training_program_str(self):
        self.assertEqual(str(self.program), "Программа А (Охрана труда)")

    def test_instruction_str(self):
        employee = Employee.objects.create(
            first_name="Инструктаж",
            last_name="Работник",
            position=self.position,
            department=self.department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )
        instruction = Instruction.objects.create(
            instruction_type=self.instruction_type,
            employee=employee,
            training_date="2025-01-01",
            instructor="Иванов И.И.",
        )
        self.assertIn("Вводный инструктаж", str(instruction))

    def test_training_save_calculates_next_date(self):
        department = Department.objects.create(
            name=f"Отдел обучения {uuid.uuid4()}")
        position = Position.objects.create(
            name=f"Инженер обучения {uuid.uuid4()}", department=department)
        employee = Employee.objects.create(
            first_name="Тест",
            last_name="Обучение",
            position=position,
            department=department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )
        training = Training.objects.create(
            employee=employee,
            program=self.program,
            training_date="2025-01-01",
        )
        self.assertEqual(training.next_training_date.year, 2026)

    def test_instruction_save_calculates_next_date(self):
        employee = Employee.objects.create(
            first_name="Инструктаж",
            last_name="Работник",
            position=self.position,
            department=self.department,
            birth_date="1990-01-01",
            hire_date="2024-01-01",
        )
        instruction = Instruction.objects.create(
            instruction_type=self.instruction_type,
            employee=employee,
            training_date="2025-02-02",
            instructor="Петров П.П.",
        )
        self.assertIsNone(instruction.next_training_date)


class TrainingsServicesTests(TestCase):
    def test_check_employee_compliance_returns_structure(self):
        from employees.models import Employee
        from organization.models import Department, Position
        from trainings.services import check_employee_compliance

        department = Department.objects.create(name="Отдел ОТ")
        position = Position.objects.create(
            name="Специалист", department=department)
        employee = Employee.objects.create(
            first_name="Сергей",
            last_name="Охрана",
            position=position,
            department=department,
            birth_date="1990-03-03",
            hire_date="2024-03-03",
        )
        status = check_employee_compliance(employee)
        self.assertIn("missing_programs", status)
        self.assertIn("expired_programs", status)
        self.assertIn("recommendations", status)
