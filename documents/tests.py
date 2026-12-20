from django.test import TestCase

from documents.models import Category, Document


class DocumentsModelsTests(TestCase):
    def test_category_str(self):
        category = Category.objects.create(name="Пожарная безопасность")
        self.assertEqual(str(category), "Пожарная безопасность")

    def test_document_str_and_overdue(self):
        document = Document.objects.create(
            title="Приказ №1",
            document_type="ORDER",
            end_date="2020-01-01",
        )
        self.assertEqual(str(document), "Приказ №1")
        self.assertTrue(document.is_overdue)

    def test_document_list_view(self):
        from django.urls import reverse

        Document.objects.create(title="Инструкция №1", document_type="INSTRUCTION")
        response = self.client.get(reverse("documents:documents_list"))
        self.assertEqual(response.status_code, 200)
