from django.test import TestCase

from assessments.models import Workplace
from organization.models import Department, Position, Site


class AssessmentsModelsTests(TestCase):
    def setUp(self):
        from organization.models import OrganizationSafetyInfo

        self.department = Department.objects.create(name="Цех №1")
        self.position = Position.objects.create(name="Оператор", department=self.department)
        self.organization = OrganizationSafetyInfo.objects.create(name_full="ООО Тест оценки")
        self.site = Site.objects.create(
            organization=self.organization,
            name="Площадка А",
            address="ул. Тестовая, 1",
            ot_responsible_name="Иванов И.И.",
        )

    def test_workplace_str(self):
        workplace = Workplace.objects.create(
            number="РМ-001",
            position=self.position,
            site=self.site,
        )
        self.assertIn("РМ-001", str(workplace))

    def test_sout_status_not_conducted(self):
        from organization.models import OrganizationSafetyInfo

        organization = OrganizationSafetyInfo.objects.create(name_full="ООО СОУТ тест", inn="770000000001", ogrn="1027700000003")
        site = Site.objects.create(
            organization=organization,
            name="Площадка СОУТ",
            address="ул. СОУТ, 1",
            ot_responsible_name="Иванов И.И.",
        )
        position = Position.objects.create(name="Оператор СОУТ 2", department=self.department)
        workplace = Workplace.objects.create(
            number="РМ-002",
            position=position,
            site=site,
        )
        self.assertEqual(workplace.sout_status, "not_conducted")

    def test_sout_dashboard_context(self):
        from django.urls import reverse

        from assessments.views import SOUTDashboardView

        Workplace.objects.create(number="РМ-003", position=self.position, site=self.site)
        response = self.client.get(reverse("assessments:workplace_list"))
        self.assertEqual(response.status_code, 200)
