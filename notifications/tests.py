from django.test import TestCase

from notifications.models import Notification


class NotificationsModelsTests(TestCase):
    def test_notification_str_and_defaults(self):
        notification = Notification.objects.create(
            employee=None,
            notification_type="MEDICAL",
            message="Пройдите медосмотр",
        )
        self.assertEqual(notification.notification_type, "MEDICAL")
        self.assertFalse(notification.is_sent)

    def test_notification_list_view(self):
        from django.urls import reverse

        response = self.client.get(reverse("notifications:notification_list"))
        self.assertEqual(response.status_code, 200)
