from django.test import TestCase

import uuid

from organization.models import Department, OrganizationSafetyInfo, Position, Site


class OrganizationModelsTests(TestCase):
    def test_department_str(self):
        department_name = f"Отдел кадров {uuid.uuid4()}"
        department = Department.objects.create(name=department_name)
        self.assertEqual(str(department), department_name)

    def test_position_str(self):
        department = Department.objects.create(name=f"Отдел {uuid.uuid4()}")
        position_name = f"Бухгалтер {uuid.uuid4()}"
        position = Position.objects.create(
            name=position_name, department=department)
        self.assertEqual(str(position), position_name)

    def test_site_str(self):
        org = OrganizationSafetyInfo.objects.create(
            name_full="ООО Тест", ogrn="1027700000002")
        site = Site.objects.create(
            organization=org,
            name="Склад",
            address="ул. Складская, 1",
            ot_responsible_name="Петров П.П.",
        )
        self.assertIn("Склад", str(site))

    def test_organization_load_singleton(self):
        first = OrganizationSafetyInfo.load_organization()
        second = OrganizationSafetyInfo.load_organization()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.pk, 1)


class OrganizationViewsTests(TestCase):
    def test_organization_info_view(self):
        from django.urls import reverse

        response = self.client.get(reverse("organization:organization_info"))
        self.assertEqual(response.status_code, 200)
