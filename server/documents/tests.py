from django.test import TestCase

import uuid

from documents.models import Category, Document


class DocumentsModelsTests(TestCase):
    def test_category_str(self):
        category_name = f"Пожарная безопасность {uuid.uuid4()}"
        category = Category.objects.create(name=category_name)
        self.assertEqual(str(category), category_name)

    def test_document_str_and_overdue(self):
        title = f"Приказ №1 {uuid.uuid4()}"
        document = Document.objects.create(
            title=title,
            document_type="ORDER",
            end_date="2020-01-01",
        )
        self.assertEqual(str(document), title)
        self.assertTrue(document.is_overdue)

    def test_document_list_view(self):
        from django.urls import reverse

        Document.objects.create(
            title=f"Инструкция №1 {uuid.uuid4()}", document_type="INSTRUCTION")
        response = self.client.get(reverse("documents:documents_list"))
        self.assertEqual(response.status_code, 200)
