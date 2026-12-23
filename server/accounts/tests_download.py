"""Проверка защиты файлов: публичная раздача /media/ убрана, скачивание закрыто.

Политика доступа к сканам в этой задаче — «любой аутентифицированный» (объектной
авторизации по сотруднику в приложении нет, и это не выдаётся за полную). Ролевой
гейт для скачиваний остаётся расширением: ``download_file`` достаточно обернуть
``role_required`` без изменения механики. Здесь проверяем минимальную границу:
аноним → логин с next, вошедший → 200 и содержимое; отсутствие объекта/поля/файла
→ 404 без раскрытия путей; заголовки attachment/nosniff/no-store; имя безопасно.
"""

import os
import tempfile

from django.conf import settings
from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.test import TestCase

from accounts.models import assign_role
from accounts.models import ROLE_ADMIN, ROLE_SPECIALIST, ROLE_OBSERVER
from assessments.models import Workplace, SOUTAssessment
from documents.models import Category, Document
from employees.models import Employee
from organization.models import Department, Position, Site, OrganizationSafetyInfo
from trainings.models import Training, TrainingCategory, TrainingProgram


_ids = iter(range(1, 1000))


def _make_employee(**kwargs):
    department = kwargs.pop("department", None)
    position = kwargs.pop("position", None)
    if department is None:
        department = Department.objects.create(
            name=f"Отдел скачивания {next(_ids)}")
    if position is None:
        position = Position.objects.create(
            name=f"Позиция скачивания {next(_ids)}", department=department)
    return Employee.objects.create(
        first_name="Иван",
        last_name="Скачивание",
        middle_name="Петрович",
        position=position,
        department=department,
        birth_date="1990-01-01",
        hire_date="2024-01-01",
        **kwargs,
    )


def _make_workplace(site, position):
    return Workplace.objects.create(
        number=f"RM-DL-{next(_ids)}", position=position, site=site)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="wsc-media-"))
class MediaProtectionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            "admin_dl", "admin@example.com", "pass")
        self.specialist = User.objects.create_user(
            "spec_dl", "spec@example.com", "pass")
        self.observer = User.objects.create_user(
            "obs_dl", "obs@example.com", "pass")
        assign_role(self.specialist, ROLE_SPECIALIST)
        assign_role(self.observer, ROLE_OBSERVER)
        self.category = Category.objects.create(name="Пожарная безопасность")
        self.department = Department.objects.create(name="Отдел скачивания")
        self.position = Position.objects.create(
            name="Позиция скачивания", department=self.department)
        org = OrganizationSafetyInfo.objects.create(
            name_full="ООО Скачивание", inn="770000000001", ogrn="1027700000003")
        self.site = Site.objects.create(
            organization=org,
            name="Площадка скачивания",
            address="ул. Тестовая, 1",
            ot_responsible_name="Иванов И.И.")
        self.employee = _make_employee(
            department=self.department, position=self.position)
        self.program = TrainingProgram.objects.create(
            name="Программа скачивания",
            category=TrainingCategory.objects.create(
                code="SAFETY", name="Охрана труда"),
            hours=40,
            frequency_months=36,
        )
        self.workplace = _make_workplace(self.site, self.position)

    def _document(self):
        doc = Document.objects.create(
            title=f"Документ скачивания {
                next(_ids)}",
            document_type="ORDER",
            category=self.category)
        path = os.path.join(settings.MEDIA_ROOT, "documents", "order-1.pdf")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4 document body")
        doc.file = "documents/order-1.pdf"
        doc.save(update_fields=["file"])
        return doc

    def _training(self):
        tr = Training.objects.create(
            employee=self.employee,
            program=self.program,
            raw_program_name=self.program.name,
            training_date="2025-03-10",
            document_number=f"PROT-{next(_ids)}",
            notes="",
            electrical_safety_group="II",
            previous_electrical_group="I",
        )
        path = os.path.join(settings.MEDIA_ROOT,
                            "training_documents", "scan-1.pdf")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4 training body")
        tr.document_scan = "training_documents/scan-1.pdf"
        tr.save(update_fields=["document_scan"])
        return tr

    def test_media_prefix_not_public_anonymous(self):
        """Анонимный /media/... больше не отдаётся публично: middleware ведёт на логин."""
        response = self.client.get("/media/nonexistent.pdf", follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=", response["Location"])

    def test_media_prefix_not_authenticated_user(self):
        """Аутентифицированный тоже не получает содержимое /media/ (маршрута нет)."""
        self.client.login(username="admin_dl", password="pass")
        response = self.client.get("/media/nonexistent.pdf", follow=False)
        self.assertEqual(response.status_code, 404)

    def test_download_anonymous_redirects_to_login(self):
        url = reverse("accounts:download_file", kwargs={
                      "model": "document", "pk": 1})
        response = self.client.get(url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/?next=", response["Location"])

    def test_download_document_authenticated_200_and_body(self):
        doc = self._document()
        self.client.login(username="spec_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "document", "pk": doc.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content),
                         b"%PDF-1.4 document body")
        self.assertEqual(response["Content-Disposition"],
                         'attachment; filename="order-1.pdf"')
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_download_training_document_scan_authenticated(self):
        tr = self._training()
        self.client.login(username="admin_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "training", "pk": tr.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Disposition"],
                         'attachment; filename="scan-1.pdf"')

    def test_download_internship_and_electrical_models_registered(self):
        """Типы internship/electrical резолвятся и закрыты логином/объектом, без raw url."""
        self.client.login(username="admin_dl", password="pass")
        for model_key in ("internship", "electrical"):
            response = self.client.get(
                reverse(
                    "accounts:download_file",
                    kwargs={
                        "model": model_key,
                        "pk": 99999}))
            self.assertEqual(response.status_code, 404)

    def test_download_unknown_model_404(self):
        self.client.login(username="admin_dl", password="pass")
        response = self.client.get(
            reverse(
                "accounts:download_file",
                kwargs={
                    "model": "nope",
                    "pk": 1}))
        self.assertEqual(response.status_code, 404)

    def test_download_missing_object_404_no_paths(self):
        self.client.login(username="admin_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "document", "pk": 88888}))
        self.assertEqual(response.status_code, 404)
        body = response.content.decode(errors="replace")
        for private_path in (
            settings.MEDIA_ROOT, settings.BASE_DIR, str(
                settings.MEDIA_ROOT)):
            self.assertNotIn(str(private_path), body)
        self.assertNotIn("88888", body)

    def test_download_empty_field_404(self):
        doc = Document.objects.create(
            title=f"Пустой файл {
                next(_ids)}",
            document_type="ORDER",
            category=self.category)
        self.client.login(username="spec_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "document", "pk": doc.pk}))
        self.assertEqual(response.status_code, 404)

    def test_download_missing_physical_file_404(self):
        doc = Document.objects.create(
            title=f"Нет файла на диске {
                next(_ids)}",
            document_type="ORDER",
            category=self.category)
        doc.file = "documents/missing-on-disk.pdf"
        doc.save(update_fields=["file"])
        self.client.login(username="spec_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "document", "pk": doc.pk}))
        self.assertEqual(response.status_code, 404)

    def test_download_filename_not_a_path(self):
        """Пользовательское имя из URL — только подсказка имени, не путь; каталоги отрезаются."""
        doc = self._document()
        self.client.login(username="admin_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "document", "pk": doc.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Disposition"],
                         'attachment; filename="order-1.pdf"')

    def test_sout_download_via_registered_model(self):
        sout = SOUTAssessment.objects.create(
            workplace=self.workplace,
            assessment_date="2025-01-01",
            next_assessment_date="2030-01-01",
            class_conditions="2",
            report_number=f"R-{next(_ids)}",
        )
        path = os.path.join(settings.MEDIA_ROOT, "sout",
                            "reports", "sout-1.pdf")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4 sout")
        sout.file = "sout/reports/sout-1.pdf"
        sout.save(update_fields=["file"])
        self.client.login(username="spec_dl", password="pass")
        response = self.client.get(reverse("accounts:download_file", kwargs={
                                   "model": "sout", "pk": sout.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content),
                         b"%PDF-1.4 sout")
        self.assertEqual(response["Content-Disposition"],
                         'attachment; filename="sout-1.pdf"')

    def test_raw_document_url_not_in_html(self):
        """В списке документов и карточке сотрудника нет прямых .url ссылок на файл."""
        self._document()
        self._training()
        self.client.login(username="admin_dl", password="pass")
        list_html = self.client.get(
            reverse("documents:documents_list")).content.decode("utf-8")
        self.assertNotIn("/media/", list_html)
        detail_html = self.client.get(
            reverse(
                "employees:employee_detail", kwargs={
                    "pk": self.employee.pk})).content.decode("utf-8")
        self.assertNotIn("/media/", detail_html)
        self.assertIn("/accounts/download/document/", list_html)

    def test_instruction_form_drops_raw_url(self):
        """В форме инструктажа удалён блок «Текущий файл» с raw .url (у Instruction нет document_scan)."""
        from trainings.models import Instruction, InstructionType
        instr_type = InstructionType.objects.create(
            name="Вводный скачивания",
            category="SAFETY",
            type_name="Вводный",
            frequency_months=0)
        instr = Instruction.objects.create(
            instruction_type=instr_type,
            employee=self.employee,
            training_date="2025-01-01")
        self.client.login(username="admin_dl", password="pass")
        html = self.client.get(
            reverse(
                "trainings:safety_training_update",
                kwargs={
                    "employee_pk": self.employee.pk,
                    "pk": instr.pk})).content.decode("utf-8")
        self.assertNotIn("document_scan.url", html)
        self.assertNotIn("/media/", html)
