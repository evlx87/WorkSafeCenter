from django.contrib.auth.models import Group, User
from django.test import TestCase

from accounts.access import _role_from_user, assign_role, role_in, role_required
from accounts.models import ROLE_ADMIN, ROLE_ENGINEER, ROLE_OBSERVER, ROLE_SPECIALIST


class AccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin', 'admin@example.com', 'pass')
        self.specialist = User.objects.create_user('spec', 'spec@example.com', 'pass')
        self.engineer = User.objects.create_user('eng', 'eng@example.com', 'pass')
        self.observer = User.objects.create_user('obs', 'obs@example.com', 'pass')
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
        self.assertTrue(self.engineer.groups.filter(name='Администратор').exists())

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

        response = view(self.fake_request(self.observer))
        self.assertIn('/accounts/login/?next=', response.url)

    def test_role_in_helper(self):
        self.assertTrue(role_in(ROLE_SPECIALIST)(self.specialist))
        self.assertFalse(role_in(ROLE_ENGINEER)(self.specialist))
        self.assertTrue(role_in(ROLE_ADMIN)(self.admin))
        self.assertFalse(role_in(ROLE_OBSERVER)(self.observer))

    def fake_request(self, user):
        from django.test import RequestFactory
        request = RequestFactory().get('/reports/')
        request.user = user
        return request