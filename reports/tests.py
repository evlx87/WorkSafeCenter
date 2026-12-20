from django.test import TestCase

from reports.views import _calculate_priority


class ReportsViewsTests(TestCase):
    def test_reports_index(self):
        from django.urls import reverse

        response = self.client.get(reverse("reports:reports_index"))
        self.assertEqual(response.status_code, 200)

    def test_overdue_trainings_report(self):
        from django.urls import reverse

        response = self.client.get(reverse("reports:overdue_trainings_report"))
        self.assertEqual(response.status_code, 200)

    def test_incident_statistics_report(self):
        from django.urls import reverse

        response = self.client.get(reverse("reports:incident_statistics_report"))
        self.assertEqual(response.status_code, 200)

    def test_calculate_priority(self):
        today = __import__("datetime").date(2025, 1, 1)
        self.assertEqual(_calculate_priority(None, None, None, today), 2)
        self.assertEqual(
            _calculate_priority(None, None, today - __import__("datetime").timedelta(days=1), today),
            1,
        )
        self.assertEqual(
            _calculate_priority(None, None, today + __import__("datetime").timedelta(days=15), today),
            2,
        )
        self.assertEqual(
            _calculate_priority(None, None, today + __import__("datetime").timedelta(days=45), today),
            3,
        )
        self.assertEqual(
            _calculate_priority(None, None, today + __import__("datetime").timedelta(days=75), today),
            4,
        )
        self.assertEqual(
            _calculate_priority(None, None, today + __import__("datetime").timedelta(days=200), today),
            5,
        )
