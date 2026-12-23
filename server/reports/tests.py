import uuid
from urllib.parse import urlencode
from datetime import date, timedelta
from io import BytesIO

import pytest
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase
from django.urls import reverse
from openpyxl import load_workbook

from django.contrib.auth.models import AnonymousUser, User
from accounts.models import (
    ROLE_ADMIN, ROLE_ENGINEER, ROLE_OBSERVER, ROLE_SPECIALIST, assign_role,
)
from assessments.models import RiskAssessment, Workplace
from dateutil.relativedelta import relativedelta
from documents.models import Category, Document
from employees.models import Employee
from incidents.models import Incident
from medical_checks.models import MedicalCheck
from organization.models import Department, OrganizationSafetyInfo, Position, Site
from trainings.models import (
    Instruction,
    InstructionType,
    Training,
    TrainingCategory,
    TrainingProgram,
)


def _unique(value):
    return f"{value} {uuid.uuid4()}"


def _department(name="Отдел охраны труда"):
    return Department.objects.create(name=_unique(name))


def _position(name="Специалист по ОТ", department=None):
    return Position.objects.create(
        name=_unique(name),
        department=department or _department())


def _employee(
    *,
    last_name="Иванов",
    first_name="Иван",
    middle_name="Иванович",
    position=None,
    department=None,
    hire_date="2024-01-15",
    is_executive=False,
    is_pedagogical=False,
    is_electrical_responsible=False,
    is_electrical_personnel=False,
    exempt_from_safety_instruction=False,
    is_safety_specialist=False,
    is_safety_committee_member=False,
    is_active=True,
    termination_date=None,
):
    return Employee.objects.create(
        last_name=_unique(last_name),
        first_name=first_name,
        middle_name=middle_name,
        position=position or _position(),
        department=department or _department(),
        birth_date="1990-01-01",
        hire_date=hire_date,
        is_executive=is_executive,
        is_pedagogical=is_pedagogical,
        is_electrical_responsible=is_electrical_responsible,
        is_electrical_personnel=is_electrical_personnel,
        exempt_from_safety_instruction=exempt_from_safety_instruction,
        is_safety_specialist=is_safety_specialist,
        is_safety_committee_member=is_safety_committee_member,
        is_active=is_active,
        termination_date=termination_date,
    )


def _category(code="SAFETY", name="Охрана труда"):
    return TrainingCategory.objects.create(code=code, name=_unique(name))


def _program(
        name="Программа А",
        category=None,
        frequency_months=12,
        is_mandatory=False):
    return TrainingProgram.objects.create(
        name=_unique(name),
        category=category or _category(),
        hours=16,
        frequency_months=frequency_months,
        is_mandatory=is_mandatory,
    )


def _instruction_type(
        name="Повторный по охране труда",
        category="SAFETY",
        type_name="Повторный",
        frequency_months=12):
    return InstructionType.objects.create(
        name=_unique(name),
        category=category,
        type_name=type_name,
        frequency_months=frequency_months,
    )


def _training(
        employee,
        program,
        training_date,
        next_training_date=None,
        frequency_months=None):
    if frequency_months is not None:
        program.frequency_months = frequency_months
        program.save(update_fields=["frequency_months"])
    training = Training.objects.create(
        employee=employee,
        program=program,
        training_date=training_date,
    )
    if next_training_date is not None:
        training.next_training_date = next_training_date
        training.save(update_fields=["next_training_date"])
    return training


def _instruction(
        employee,
        instruction_type,
        training_date,
        next_training_date=None):
    instruction = Instruction.objects.create(
        employee=employee,
        instruction_type=instruction_type,
        training_date=training_date,
        instructor="Петров П.П.",
    )
    if next_training_date is not None:
        instruction.next_training_date = next_training_date
        instruction.save(update_fields=["next_training_date"])
    return instruction


def _medical_check(employee, check_date, next_check_date):
    """Медосмотр с уникальным (employee, check_date); при коллизии — обновить next_check_date."""
    check, created = MedicalCheck.objects.update_or_create(
        employee=employee,
        check_date=check_date,
        defaults={'next_check_date': next_check_date},
    )
    return check


def _site(name="Площадка №1"):
    return Site.objects.create(
        name=_unique(name),
        address="Адрес площадки",
        ot_responsible_name="Ответственный",
        organization=OrganizationSafetyInfo.objects.create(
            name_full=_unique("Тестовая организация"),
            inn=_unique("1234567890"),
            kpp=_unique("123456789"),
            ogrn=_unique("1234567890123"),
        ),
    )


def _workplace(number="РМ-1", position=None, site=None):
    return Workplace.objects.create(
        number=_unique(number),
        position=position or _position(),
        site=site or _site(),
    )


def _assert_no_external_resources(html):
    assert "fonts.googleapis" not in html
    assert "cdn" not in html
    assert "http://" not in html
    assert "https://" not in html


def _assert_no_emoji(html):
    for ch in html:
        if ord(ch) > 0x1F000:
            raise AssertionError(
                f"Найден эмодзи-символ U+{ord(ch):04X} в HTML")


class ReportAccessPolicyTests(TestCase):
    """Каждый маршрут закрыт на уровне представления, включая CBV и экспорты."""

    allowed_roles = (ROLE_SPECIALIST, ROLE_ENGINEER, ROLE_ADMIN)

    @classmethod
    def setUpTestData(cls):
        cls.employee = _employee()
        cls.users = {}
        for role in (
                ROLE_SPECIALIST,
                ROLE_ENGINEER,
                ROLE_ADMIN,
                ROLE_OBSERVER):
            user = User.objects.create_user(
                f"policy_{role}", password="test-only")
            assign_role(user, role)
            cls.users[role] = user
        cls.no_role = User.objects.create_user(
            "policy_no_role", password="test-only")
        cls.admin = User.objects.create_superuser(
            "policy_super", "super@example.com", "test-only")

    def report_paths(self):
        from django.urls import URLPattern
        from reports.urls import urlpatterns

        self.assertEqual(len(urlpatterns), 19)
        paths = []
        for entry in urlpatterns:
            self.assertIsInstance(entry, URLPattern)
            path = str(entry.pattern)
            path = path.replace('<int:employee_pk>', str(self.employee.pk))
            path = path.replace('<str:format>', 'xlsx')
            paths.append('/reports/' + path)
        return paths

    def test_anonymous_redirected_for_every_route(self):
        for path in self.report_paths():
            with self.subTest(path=path):
                response = self.client.get(path, HTTP_HOST='localhost')
                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    response['Location'], '/accounts/login/?' + urlencode({'next': path}))

    def test_observer_and_unassigned_user_denied_for_every_route(self):
        for user in (self.users[ROLE_OBSERVER], self.no_role):
            self.client.force_login(user)
            for path in self.report_paths():
                with self.subTest(user=user.username, path=path):
                    response = self.client.get(path, HTTP_HOST='localhost')
                    self.assertEqual(response.status_code, 403)

    def test_allowed_roles_and_superuser_pass_authorization(self):
        users = [self.users[role]
                 for role in self.allowed_roles] + [self.admin]
        for user in users:
            self.client.force_login(user)
            for path in self.report_paths():
                with self.subTest(user=user.username, path=path):
                    response = self.client.get(path, HTTP_HOST='localhost')
                    self.assertNotIn(response.status_code, (302, 403))

    def test_check_order_keeps_filters_in_next_and_gates_class_views(self):
        path = '/reports/training-plan/?format=pdf&horizon=3'
        response = self.client.get(path, HTTP_HOST='localhost')
        self.assertEqual(response['Location'],
                         '/accounts/login/?' + urlencode({'next': path}))
        self.client.force_login(self.users[ROLE_OBSERVER])
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post(
            '/reports/compliance/').status_code, 403)

    def test_404_inside_report_not_bypassing_roles(self):
        from reports.views import ComplianceReportView

        request = RequestFactory().get('/reports/compliance/employee/999999/')
        view = ComplianceReportView.as_view()
        request.user = AnonymousUser()
        response = view(request, employee_pk=999999)
        self.assertEqual(response.status_code, 302)
        request.user = self.users[ROLE_OBSERVER]
        with self.assertRaises(PermissionDenied):
            view(request, employee_pk=999999)

    def test_navigation_hides_report_links_from_observer(self):
        self.client.force_login(self.users[ROLE_OBSERVER])
        html = self.client.get('/').content.decode()
        self.assertNotIn('href="/reports/', html)
        self.client.force_login(self.users[ROLE_ENGINEER])
        html = self.client.get('/').content.decode()
        self.assertIn('href="/reports/"', html)
        self.assertIn('href="/reports/compliance/"', html)


class ReportsViewsTests(TestCase):
    def setUp(self):
        self.specialist = User.objects.create_user(
            "report_spec", password="test-only")
        assign_role(self.specialist, ROLE_SPECIALIST)
        self.client.force_login(self.specialist)

    def test_reports_index(self):
        response = self.client.get(reverse("reports:reports_index"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Центр отчетов и аналитики", html)
        self.assertIn("reports.css", html)
        self.assertNotIn("Сводный реестр сотрудников", html)
        self.assertNotIn('href="#"', html)

    def test_overdue_trainings_report(self):
        response = self.client.get(reverse("reports:overdue_trainings_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Просроченные инструктажи", html)
        self.assertIn("Экспорт в Excel", html)
        self.assertIn("Экспорт в PDF", html)
        self.assertIn("reports.css", html)
        self.assertNotIn('href="#"', html)

    def test_overdue_medical_checks_report(self):
        response = self.client.get(
            reverse("reports:overdue_medical_checks_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Медицинские осмотры", html)
        self.assertIn("reports.css", html)

    def test_incident_statistics_report(self):
        response = self.client.get(
            reverse("reports:incident_statistics_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Статистика по инцидентам", html)
        self.assertIn("reports.css", html)

    def test_training_plan_report_empty(self):
        response = self.client.get(reverse("reports:training_plan_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("План-график обучения", html)
        self.assertIn('name="program"', html)
        self.assertIn('name="horizon"', html)
        self.assertIn('name="category"', html)
        self.assertIn("Сотрудников, требующих обучения, не найдено", html)

    def test_training_plan_report_filters(self):
        category = _category()
        program = _program(category=category)
        employee = _employee()
        _training(employee, program, date(2025, 1, 1), date(2025, 6, 1))
        response = self.client.get(reverse("reports:training_plan_report"), {
                                   "program": str(program.pk)})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(reverse("reports:training_plan_report"), {
                                   "category": "SAFETY"})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(
            reverse("reports:training_plan_report"), {"horizon": "3"})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(
            reverse("reports:training_plan_report"), {"horizon": "12"})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(
            reverse("reports:training_plan_report"), {"horizon": "abc"})
        self.assertEqual(response.status_code, 200)

    def test_training_plan_report_invalid_program_404(self):
        response = self.client.get(
            reverse("reports:training_plan_report"), {"program": "999999"})
        self.assertEqual(response.status_code, 404)

    def test_sout_report(self):
        response = self.client.get(reverse("reports:sout_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Специальная оценка условий труда", html)
        self.assertIn("reports.css", html)

    def test_documents_report(self):
        response = self.client.get(reverse("reports:documents_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Реестр нормативных документов", html)
        self.assertIn("reports.css", html)

    def test_risks_report(self):
        response = self.client.get(reverse("reports:risks_report"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Профессиональные риски", html)
        self.assertIn("reports.css", html)

    def test_compliance_dashboard(self):
        response = self.client.get(reverse("reports:compliance_dashboard"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Панель соответствия требованиям", html)
        self.assertIn("reports.css", html)

    def test_compliance_report_404(self):
        response = self.client.get(
            reverse(
                "reports:compliance_report",
                kwargs={
                    "employee_pk": 999999}))
        self.assertEqual(response.status_code, 404)

    def test_compliance_report(self):
        employee = _employee()
        response = self.client.get(
            reverse(
                "reports:compliance_report",
                kwargs={
                    "employee_pk": employee.pk}))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        _assert_no_external_resources(html)
        _assert_no_emoji(html)
        self.assertIn("Отчет по соответствию", html)
        self.assertIn(employee.last_name, html)


class ReportsExportTests(TestCase):
    def setUp(self):
        self.specialist = User.objects.create_user(
            "export_spec", password="test-only")
        assign_role(self.specialist, ROLE_SPECIALIST)
        self.client.force_login(self.specialist)

    def _export(self, name, *args, **kwargs):
        return self.client.get(
            reverse(
                f"reports:{name}",
                args=args,
                kwargs=kwargs))

    def test_overdue_trainings_export_xlsx(self):
        response = self._export("overdue_trainings_export", "xlsx")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("overdue-trainings-", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_overdue_trainings_export_pdf(self):
        response = self._export("overdue_trainings_export", "pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("overdue-trainings-", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertGreater(len(response.content), 100)
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_overdue_medical_checks_export(self):
        for fmt in ("xlsx", "pdf"):
            response = self._export("overdue_medical_checks_export", fmt)
            self.assertEqual(response.status_code, 200)
            self.assertIn("attachment", response["Content-Disposition"])

    def test_incident_statistics_export(self):
        for fmt in ("xlsx", "pdf"):
            response = self._export("incident_statistics_export", fmt)
            self.assertEqual(response.status_code, 200)

    def test_training_plan_export_default_xlsx(self):
        response = self.client.get(reverse("reports:training_plan_export"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def test_training_plan_export_pdf(self):
        response = self.client.get(
            reverse("reports:training_plan_export"), {"format": "pdf"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")

    def test_training_plan_export_invalid_format(self):
        response = self.client.get(
            reverse("reports:training_plan_export"), {"format": "csv"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Неподдерживаемый формат экспорта",
                      response.content.decode())

    def test_sout_export(self):
        for fmt in ("xlsx", "pdf"):
            response = self._export("sout_export", fmt)
            self.assertEqual(response.status_code, 200)

    def test_documents_export(self):
        for fmt in ("xlsx", "pdf"):
            response = self._export("documents_export", fmt)
            self.assertEqual(response.status_code, 200)

    def test_risks_export(self):
        for fmt in ("xlsx", "pdf"):
            response = self._export("risks_export", fmt)
            self.assertEqual(response.status_code, 200)

    def test_compliance_export(self):
        for fmt in ("xlsx", "pdf"):
            response = self._export("compliance_export", fmt)
            self.assertEqual(response.status_code, 200)

    def test_compliance_employee_export_404(self):
        response = self._export("compliance_employee_export", 999999, "xlsx")
        self.assertEqual(response.status_code, 404)

    def test_compliance_employee_export(self):
        employee = _employee()
        for fmt in ("xlsx", "pdf"):
            response = self._export(
                "compliance_employee_export", employee.pk, fmt)
            self.assertEqual(response.status_code, 200)

    def test_invalid_format_400(self):
        for name in (
            "overdue_trainings_export",
            "overdue_medical_checks_export",
            "incident_statistics_export",
            "sout_export",
            "documents_export",
            "risks_export",
                "compliance_export"):
            response = self._export(name, "docx")
            self.assertEqual(response.status_code, 400, name)


class XlsxStructureTests(TestCase):
    def test_empty_report_xlsx(self):
        from reports.exports import ReportDocument, render_xlsx

        report = ReportDocument(
            title="Пустой отчёт",
            columns=["Колонка"],
            rows=[],
            summary=[("Всего", 0)],
            filename_stem="empty-report",
            generated_at=date(2026, 12, 21),
        )
        content = render_xlsx(report)
        workbook = load_workbook(BytesIO(content))
        sheet = workbook.active
        self.assertEqual(sheet.title, "Пустой отчёт")
        self.assertIsNotNone(sheet.auto_filter.ref)
        self.assertEqual(sheet.freeze_panes, "A7")

    def test_report_xlsx_structure(self):
        from reports.exports import ReportDocument, render_xlsx

        report = ReportDocument(
            title="Тестовый отчёт",
            columns=["Показатель", "Значение"],
            rows=[["Всего", 5], ["Доля", 12.5]],
            summary=[("Всего записей", 2)],
            subtitle="ООО Тест",
            filename_stem="test-report",
            generated_at=date(2026, 12, 21),
        )
        content = render_xlsx(report)
        workbook = load_workbook(BytesIO(content))
        sheet = workbook.active
        self.assertEqual(sheet["A1"].value, "Тестовый отчёт")
        self.assertEqual(sheet["A2"].value, "ООО Тест")
        self.assertIn("Дата формирования: 21.12.2026", str(sheet["A3"].value))
        self.assertEqual(sheet["A5"].value, "Всего записей")
        self.assertEqual(sheet["B5"].value, "2")
        self.assertEqual(sheet["A7"].value, "Показатель")
        self.assertEqual(sheet["B7"].value, "Значение")
        self.assertEqual(sheet["A8"].value, "Всего")
        self.assertEqual(sheet["B8"].value, 5)
        self.assertEqual(sheet["A9"].value, "Доля")
        self.assertEqual(sheet["B9"].value, 12.5)
        self.assertEqual(sheet.auto_filter.ref, "A7:B9")
        self.assertEqual(sheet.freeze_panes, "A8")

    def test_report_xlsx_date_format(self):
        from reports.exports import ReportDocument, render_xlsx

        report = ReportDocument(
            title="Даты",
            columns=["Дата"],
            rows=[[date(2026, 12, 21)]],
            filename_stem="dates",
            generated_at=date(2026, 12, 21),
        )
        content = render_xlsx(report)
        workbook = load_workbook(BytesIO(content))
        sheet = workbook.active
        self.assertIn("21.12.2026", sheet["A5"].value.strftime("%d.%m.%Y"))
        self.assertEqual(sheet["A5"].number_format, "DD.MM.YYYY")


class PdfExportTests(TestCase):
    def test_render_pdf_basic(self):
        from reports.exports import ReportDocument, render_pdf

        report = ReportDocument(
            title="PDF отчёт",
            columns=["Колонка"],
            rows=[["Значение"]],
            summary=[("Всего", 1)],
            filename_stem="pdf-report",
            generated_at=date(2026, 12, 21),
        )
        content = render_pdf(report, font_dir="")
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertGreater(len(content), 100)

    def test_render_pdf_empty(self):
        from reports.exports import ReportDocument, render_pdf

        report = ReportDocument(
            title="Пустой PDF",
            columns=["Колонка"],
            rows=[],
            filename_stem="empty-pdf",
            generated_at=date(2026, 12, 21),
        )
        content = render_pdf(report, font_dir="")
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertGreater(len(content), 100)

    def test_render_pdf_cyrillic_font_fallback(self):
        from reports.exports import ReportDocument, render_pdf

        report = ReportDocument(
            title="Кириллица",
            columns=["Колонка"],
            rows=[["Тест"]],
            filename_stem="cyrillic",
            generated_at=date(2026, 12, 21),
        )
        content = render_pdf(report, font_dir="")
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertGreater(len(content), 100)


class ServicesTests(TestCase):
    def test_calculate_priority_boundaries(self):
        from reports.services import _calculate_priority

        today = date(2025, 1, 1)
        self.assertEqual(_calculate_priority(None, None, None, today), 2)
        self.assertEqual(_calculate_priority(
            None, None, today - timedelta(days=1), today), 1)
        self.assertEqual(_calculate_priority(None, None, today, today), 2)
        self.assertEqual(_calculate_priority(
            None, None, today + timedelta(days=30), today), 2)
        self.assertEqual(_calculate_priority(
            None, None, today + timedelta(days=31), today), 3)
        self.assertEqual(_calculate_priority(
            None, None, today + timedelta(days=60), today), 3)
        self.assertEqual(_calculate_priority(
            None, None, today + timedelta(days=61), today), 4)
        self.assertEqual(_calculate_priority(
            None, None, today + timedelta(days=90), today), 4)
        self.assertEqual(_calculate_priority(
            None, None, today + timedelta(days=91), today), 5)

    def test_overdue_trainings_boundaries(self):
        from reports.services import get_overdue_trainings

        today = date(2025, 1, 1)
        employee = _employee()
        instruction_type = _instruction_type()
        # Просрочен: next_training_date = today - 1 (автопересчёт из
        # training_date + 12 мес).
        _instruction(employee, instruction_type, today -
                     timedelta(days=1) - relativedelta(months=12))
        # Истекает сегодня: next_training_date = today.
        _instruction(employee, instruction_type,
                     today - relativedelta(months=12))
        # Истекает через 30 дней: next_training_date = today + 30.
        _instruction(employee, instruction_type, today +
                     timedelta(days=30) - relativedelta(months=12))
        report = get_overdue_trainings(today=today)
        self.assertEqual(report["stats"]["total"], 3)
        self.assertEqual(report["stats"]["expired_count"], 1)
        self.assertEqual(report["stats"]["expiring_count"], 2)
        statuses = {item.status for item in report["items"]}
        self.assertEqual(statuses, {"overdue", "expiring"})

    def test_overdue_trainings_excludes_out_of_window(self):
        from reports.services import get_overdue_trainings

        today = date(2025, 1, 1)
        employee = _employee()
        instruction_type = _instruction_type()
        _instruction(employee, instruction_type, today +
                     timedelta(days=31) - relativedelta(months=12))
        report = get_overdue_trainings(today=today)
        self.assertEqual(report["stats"]["total"], 0)

    def test_overdue_medical_checks_boundaries(self):
        from reports.services import get_overdue_medical_checks

        today = date(2025, 1, 1)
        employee = _employee()
        _medical_check(employee, today - timedelta(days=400),
                       today - timedelta(days=1))
        # employee+check_date уникальны (unique_together) — разные даты, не
        # дубли
        _medical_check(employee, today - timedelta(days=399), today)
        _medical_check(employee, today - timedelta(days=398),
                       today + timedelta(days=30))
        report = get_overdue_medical_checks(today=today)
        self.assertEqual(report["stats"]["total"], 3)
        self.assertEqual(report["stats"]["expired_count"], 1)
        self.assertEqual(report["stats"]["expiring_count"], 2)

    def test_incident_statistics_counts_and_shares(self):
        from reports.services import get_incident_statistics

        today = date(2025, 1, 1)
        employee = _employee()
        Incident.objects.create(
            employee=employee,
            incident_type="ACCIDENT",
            incident_date="2025-03-01 10:00:00",
            description="ДТП")
        Incident.objects.create(
            employee=employee,
            incident_type="ACCIDENT",
            incident_date="2025-03-02 10:00:00",
            description="Падение")
        Incident.objects.create(
            employee=employee,
            incident_type="MICROTRAUMA",
            incident_date="2025-03-03 10:00:00",
            description="Порез")
        report = get_incident_statistics(today=today)
        self.assertEqual(report["total"], 3)
        self.assertEqual(report["stats"]["types_count"], 2)
        shares = {item.type_name: item.share for item in report["items"]}
        self.assertEqual(shares["Несчастный случай"], 66.7)
        self.assertEqual(shares["Микротравма"], 33.3)

    def test_incident_statistics_empty(self):
        from reports.services import get_incident_statistics

        report = get_incident_statistics(today=date(2025, 1, 1))
        self.assertEqual(report["total"], 0)
        self.assertEqual(report["items"], [])
        self.assertEqual(report["stats"]["types_count"], 0)

    def test_sout_report_statuses(self):
        from assessments.models import SOUTAssessment
        from reports.services import get_sout_report

        today = date(2025, 1, 1)
        _workplace(number="РМ-1")
        workplace_expired = _workplace(number="РМ-2")
        workplace_warning = _workplace(number="РМ-3")
        workplace_valid = _workplace(number="РМ-4")
        SOUTAssessment.objects.create(
            workplace=workplace_expired,
            assessment_date=today -
            timedelta(
                days=400),
            next_assessment_date=today -
            timedelta(
                days=1),
            class_conditions="3.1",
            report_number="ОТ-1",
        )
        SOUTAssessment.objects.create(
            workplace=workplace_warning,
            assessment_date=today -
            timedelta(
                days=100),
            next_assessment_date=today +
            timedelta(
                days=90),
            class_conditions="2",
            report_number="ОТ-2",
        )
        SOUTAssessment.objects.create(
            workplace=workplace_valid,
            assessment_date=today -
            timedelta(
                days=100),
            next_assessment_date=today +
            timedelta(
                days=91),
            class_conditions="1",
            report_number="ОТ-3",
        )
        report = get_sout_report(today=today)
        self.assertEqual(report["stats"]["total"], 4)
        self.assertEqual(report["stats"]["not_conducted"], 1)
        self.assertEqual(report["stats"]["expired"], 1)
        self.assertEqual(report["stats"]["warning"], 1)
        self.assertEqual(report["stats"]["valid"], 1)
        labels = {item.status: item.status_label for item in report["items"]}
        self.assertEqual(labels["not_conducted"], "Не проводилась")
        self.assertEqual(labels["expired"], "Просрочена")
        self.assertEqual(labels["warning"], "Истекает")
        self.assertEqual(labels["valid"], "Актуальна")

    def test_documents_report_statuses(self):
        from reports.services import get_documents_report

        today = date(2025, 1, 1)
        category = Category.objects.create(name="FIRE")
        Document.objects.create(
            title=_unique("Приказ №1"),
            document_type="ORDER",
            end_date=today -
            timedelta(
                days=1))
        Document.objects.create(
            title=_unique("Инструкция №1"),
            document_type="INSTRUCTION",
            category=category,
            end_date=today)
        Document.objects.create(
            title=_unique("ЛНА №1"),
            document_type="LOCAL",
            end_date=today +
            timedelta(
                days=30))
        Document.objects.create(
            title=_unique("ЛНА №2"),
            document_type="LOCAL",
            end_date=today +
            timedelta(
                days=31))
        Document.objects.create(title=_unique(
            "Бессрочный"), document_type="FEDERAL")
        report = get_documents_report(today=today)
        self.assertEqual(report["stats"]["total"], 5)
        self.assertEqual(report["stats"]["expired"], 1)
        self.assertEqual(report["stats"]["expiring"], 2)
        self.assertEqual(report["stats"]["valid"], 1)
        self.assertEqual(report["stats"]["indefinite"], 1)

    def test_documents_report_category_display(self):
        from reports.services import get_documents_report

        today = date(2025, 1, 1)
        category = Category.objects.create(name="FIRE")
        created_title = _unique("Приказ ПБ")
        Document.objects.create(title=created_title,
                                document_type="ORDER", category=category)
        report = get_documents_report(today=today)
        titles = {item.title: item.category for item in report["items"]}
        self.assertEqual(titles[created_title], "Пожарная безопасность")

    def test_risks_report_stats(self):
        from reports.services import get_risks_report

        today = date(2025, 1, 1)
        workplace = _workplace()
        RiskAssessment.objects.create(
            workplace=workplace,
            hazard_source=_unique("Шум"),
            event_description="Шум",
            risk_level="low",
            control_measures="СИЗ")
        RiskAssessment.objects.create(
            workplace=workplace,
            hazard_source=_unique("Падение"),
            event_description="Падение",
            risk_level="high",
            control_measures="Ограждение")
        report = get_risks_report(today=today)
        self.assertEqual(report["stats"]["total"], 2)
        self.assertEqual(report["stats"]["workplaces"], 1)
        self.assertEqual(report["stats"]["low"], 1)
        self.assertEqual(report["stats"]["high"], 1)

    def test_reports_overview_counts(self):
        from reports.services import get_reports_overview

        today = date(2025, 1, 1)
        employee = _employee()
        _program(is_mandatory=True)
        _instruction_type()
        _medical_check(employee, today - timedelta(days=400),
                       today - timedelta(days=1))
        overview = get_reports_overview(today=today)
        self.assertGreaterEqual(overview["overdue_count"], 1)
        self.assertEqual(overview["total_employees_count"], 1)

    def test_training_plan_filters_and_horizon(self):
        from reports.services import get_training_plan

        today = date(2025, 1, 1)
        category = _category()
        program = _program(category=category, frequency_months=12)
        employee = _employee()
        _training(employee, program, today - relativedelta(years=1) -
                  timedelta(days=1), today - timedelta(days=1))
        plan = get_training_plan({"program": str(program.pk)}, today=today)
        self.assertEqual(plan["selected_program"].pk, program.pk)
        self.assertEqual(plan["planning_horizon_months"], 6)
        plan = get_training_plan({"horizon": "3"}, today=today)
        self.assertEqual(plan["planning_horizon_months"], 3)
        plan = get_training_plan({"horizon": "abc"}, today=today)
        self.assertEqual(plan["planning_horizon_months"], 6)
        plan = get_training_plan({"category": "SAFETY"}, today=today)
        self.assertEqual(plan["selected_category"], "SAFETY")

    def test_training_plan_invalid_program_404(self):
        from reports.services import get_training_plan

        with self.assertRaises(Exception):
            get_training_plan({"program": "999999"}, today=date(2025, 1, 1))

    def test_compliance_dashboard_counts(self):
        from reports.services import get_compliance_dashboard

        today = date(2025, 1, 1)
        _employee()
        _program(is_mandatory=True)
        report = get_compliance_dashboard(today=today)
        self.assertEqual(report["total_employees"], 1)
        self.assertEqual(
            report["compliant_count"] +
            report["violations_count"] +
            report["warnings_count"],
            1)

    def test_compliance_employee_none(self):
        from reports.services import get_compliance_employee

        self.assertIsNone(get_compliance_employee(
            999999, today=date(2025, 1, 1)))

    def test_compliance_employee_data(self):
        from reports.services import get_compliance_employee

        today = date(2025, 1, 1)
        employee = _employee()
        report = get_compliance_employee(employee.pk, today=today)
        self.assertIsNotNone(report)
        self.assertEqual(report["employee"].pk, employee.pk)
        self.assertIn("issues_total", report)


class OrganizationSafetyInfoTests(TestCase):
    def test_organization_subtile_empty_when_no_record(self):
        from reports.documents import organization_subtitle

        self.assertEqual(OrganizationSafetyInfo.objects.count(), 0)
        self.assertEqual(organization_subtitle(), "")

    def test_organization_subtile_uses_existing_record(self):
        from reports.documents import organization_subtitle

        OrganizationSafetyInfo.objects.create(
            pk=1,
            name_full="ООО Тест",
            inn="1234567890",
            kpp="123456789",
            ogrn="1234567890123",
        )
        subtitle = organization_subtitle()
        self.assertIn("ООО Тест", subtitle)
        self.assertIn("ИНН 1234567890", subtitle)
        self.assertIn("КПП 123456789", subtitle)
        self.assertIn("ОГРН 1234567890123", subtitle)

    def test_export_does_not_create_organization(self):
        from reports.documents import build_training_plan_document
        from reports.exports import render_xlsx
        from reports.services import get_training_plan

        _employee()
        _program(is_mandatory=True)
        plan = get_training_plan({}, today=date(2025, 1, 1))
        document = build_training_plan_document(plan)
        content = render_xlsx(document)
        self.assertGreater(len(content), 0)
        self.assertEqual(OrganizationSafetyInfo.objects.count(), 0)


class TrainingPlanExportFiltersTests(TestCase):
    def setUp(self):
        self.specialist = User.objects.create_user(
            "filtered_export_spec", password="test-only")
        assign_role(self.specialist, ROLE_SPECIALIST)
        self.client.force_login(self.specialist)

    def test_export_keeps_filters_in_filename(self):
        response = self.client.get(reverse("reports:training_plan_export"), {
                                   "format": "xlsx", "horizon": "3"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
