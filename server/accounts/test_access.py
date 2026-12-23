from django.contrib.auth.models import AnonymousUser, Group, User
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase
from urllib.parse import parse_qs, urlsplit

from accounts.access import _role_from_user, role_in, role_required
from accounts.models import (
    ROLE_ADMIN, ROLE_ENGINEER, ROLE_OBSERVER, ROLE_SPECIALIST,
    UserProfile, assign_role,
)


class AccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            'admin', 'admin@example.com', 'pass')
        self.specialist = User.objects.create_user(
            'spec', 'spec@example.com', 'pass')
        self.engineer = User.objects.create_user(
            'eng', 'eng@example.com', 'pass')
        self.observer = User.objects.create_user(
            'obs', 'obs@example.com', 'pass')
        assign_role(self.specialist, ROLE_SPECIALIST)
        assign_role(self.engineer, ROLE_ENGINEER)
        assign_role(self.observer, ROLE_OBSERVER)

    def test_role_from_profile(self):
        self.assertEqual(_role_from_user(self.specialist), ROLE_SPECIALIST)
        self.assertEqual(_role_from_user(self.engineer), ROLE_ENGINEER)
        self.assertEqual(_role_from_user(self.observer), ROLE_OBSERVER)

    def test_role_from_group_when_profile_empty(self):
        user = User.objects.create_user('grp', 'grp@example.com', 'pass')
        group = Group.objects.get(name='Специалист ОТ')
        user.groups.add(group)
        self.assertEqual(_role_from_user(user), ROLE_SPECIALIST)

    def test_assign_role_switches_groups(self):
        assign_role(self.engineer, ROLE_ADMIN)
        self.assertEqual(_role_from_user(self.engineer), ROLE_ADMIN)
        self.assertFalse(self.engineer.groups.filter(name='Инженер').exists())
        self.assertTrue(self.engineer.groups.filter(
            name='Администратор').exists())

    def test_role_required_allows_allowed_role(self):
        @role_required(ROLE_SPECIALIST)
        def view(request):
            return 'ok'

        self.assertEqual(view(self.fake_request(self.specialist)), 'ok')

    def test_role_required_denies_other_role(self):
        @role_required(ROLE_SPECIALIST)
        def view(request):
            return 'ok'

        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            view(self.fake_request(self.engineer))

    def test_role_required_superuser_bypasses(self):
        @role_required(ROLE_ADMIN)
        def view(request):
            return 'ok'

        self.assertEqual(view(self.fake_request(self.admin)), 'ok')

    def test_role_required_redirects_anonymous(self):
        @role_required(ROLE_SPECIALIST)
        def view(request):
            return 'ok'

        response = view(self.fake_request(AnonymousUser(),
                        '/reports/overdue-trainings/?format=pdf'))
        self.assertEqual(response.status_code, 302)
        parts = urlsplit(response.url)
        self.assertEqual(parts.path, '/accounts/login/')
        self.assertEqual(parse_qs(parts.query), {
                         'next': ['/reports/overdue-trainings/?format=pdf']})

    def test_role_required_observer_gets_403_not_redirect(self):
        response = self.client.get('/reports/', HTTP_HOST='localhost')
        self.assertEqual(response.status_code, 302)  # middleware: anonymous
        self.client.force_login(self.observer)
        self.assertEqual(self.client.get('/reports/').status_code, 403)

    def test_role_in_helper(self):
        self.assertTrue(role_in(ROLE_SPECIALIST)(self.specialist))
        self.assertFalse(role_in(ROLE_ENGINEER)(self.specialist))
        self.assertTrue(role_in(ROLE_ADMIN)(self.admin))
        self.assertTrue(role_in(ROLE_OBSERVER)(self.observer))
        self.assertFalse(role_in(ROLE_SPECIALIST)(self.observer))
        self.assertFalse(role_in(ROLE_ADMIN)(AnonymousUser()))

    def test_assign_role_updates_profile_and_creates_it_only_once(self):
        user = User.objects.create_user('profile_later', password='pass')
        self.assertFalse(UserProfile.objects.filter(user=user).exists())
        assign_role(user, ROLE_ENGINEER)
        user.refresh_from_db()
        self.assertEqual(user.profile.role, ROLE_ENGINEER)
        self.assertEqual(
            list(user.groups.values_list('name', flat=True)), ['Инженер'])
        assign_role(user, ROLE_ADMIN)
        self.assertEqual(UserProfile.objects.get(user=user).role, ROLE_ADMIN)
        self.assertEqual(list(user.groups.values_list(
            'name', flat=True)), ['Администратор'])

    def test_assign_role_rejects_unknown_role_without_changes(self):
        with self.assertRaises(ValueError):
            assign_role(self.observer, 'superuser')
        self.observer.refresh_from_db()
        self.assertEqual(self.observer.profile.role, ROLE_OBSERVER)
        self.assertEqual(list(self.observer.groups.values_list(
            'name', flat=True)), ['Наблюдатель'])

    def fake_request(self, user, path='/reports/'):
        request = RequestFactory().get(path)
        request.user = user
        return request
