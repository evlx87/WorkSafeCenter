"""Тесты B.2: эндпоинт /accounts/api/unread/ и флаг CLIENT_MODE.

Эндпоинт аутентифицируется токеном агента (не кукой, не ролью): 401 без
валидного Bearer-токена, 200 с контрактом {'count', 'unread'} при валидном.
Маршрут регистрируется только при включённом CLIENT_MODE (проверка на
импорте в accounts/urls.py). Middleware пропускает /accounts/api/ дальше —
до собственного гейта эндпоинта (иначе анонимный токен-запрос получал бы
302 на логин вместо JSON).
"""
import importlib
import json
import os
from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from accounts.api import client_mode_enabled, unread_count
from accounts.middleware import LoginRequiredMiddleware


def _env_without(*keys):
    """Копия окружения без указанных ключей (для детерминированных тестов)."""
    return {
        key: value
        for key, value in os.environ.items()
        if key not in keys
    }


class ClientModeFlagTests(SimpleTestCase):
    def test_truthy_values_enable_mode(self):
        for value in ('true', '1', 't', 'yes', 'y', 'on', 'TRUE', ' True '):
            with mock.patch.dict(os.environ, {'CLIENT_MODE': value}):
                self.assertTrue(client_mode_enabled(), msg=repr(value))

    def test_falsy_values_disable_mode(self):
        for value in ('false', '0', 'f', 'no', 'n', 'off', '', 'maybe'):
            with mock.patch.dict(os.environ, {'CLIENT_MODE': value}):
                self.assertFalse(client_mode_enabled(), msg=repr(value))

    def test_missing_variable_disables_mode(self):
        with mock.patch.dict(
            os.environ, _env_without('CLIENT_MODE'), clear=True
        ):
            self.assertFalse(client_mode_enabled())


class UnreadCountViewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _get(self, authorization=None):
        extra = {}
        if authorization is not None:
            extra['HTTP_AUTHORIZATION'] = authorization
        return self.factory.get('/accounts/api/unread/', **extra)

    def test_unauthorized_without_header(self):
        with mock.patch.dict(os.environ, {'WSC_AGENT_TOKEN': 'secret'}):
            response = unread_count(self._get())
        self.assertEqual(response.status_code, 401)

    def test_unauthorized_with_wrong_token(self):
        with mock.patch.dict(os.environ, {'WSC_AGENT_TOKEN': 'secret'}):
            response = unread_count(self._get('Bearer wrong'))
        self.assertEqual(response.status_code, 401)

    def test_unauthorized_with_non_bearer_scheme(self):
        with mock.patch.dict(os.environ, {'WSC_AGENT_TOKEN': 'secret'}):
            response = unread_count(
                self._get('Basic c2VjcmV0OnNlY3JldA==')
            )
        self.assertEqual(response.status_code, 401)

    def test_unauthorized_when_server_token_not_configured(self):
        # Заголовок есть, но WSC_AGENT_TOKEN на сервере не задан — 401.
        with mock.patch.dict(
            os.environ, _env_without('WSC_AGENT_TOKEN'), clear=True
        ):
            response = unread_count(self._get('Bearer secret'))
        self.assertEqual(response.status_code, 401)

    def test_authorized_returns_empty_contract(self):
        with mock.patch.dict(os.environ, {'WSC_AGENT_TOKEN': 'secret'}):
            response = unread_count(self._get('Bearer secret'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(response.content), {'count': 0, 'unread': []}
        )

    def test_post_is_not_allowed(self):
        with mock.patch.dict(os.environ, {'WSC_AGENT_TOKEN': 'secret'}):
            request = self.factory.post('/accounts/api/unread/')
            response = unread_count(request)
        self.assertEqual(response.status_code, 405)


class MiddlewareApiPassthroughTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = LoginRequiredMiddleware(
            lambda request: HttpResponse('PASSED')
        )

    def _anonymous_request(self, path):
        request = self.factory.get(path)
        request.user = AnonymousUser()
        return request

    def test_api_path_passes_through_for_anonymous(self):
        response = self.middleware(
            self._anonymous_request('/accounts/api/unread/')
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'PASSED')

    def test_other_accounts_route_still_redirects(self):
        response = self.middleware(
            self._anonymous_request('/accounts/profile/'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/?next=', response['Location'])

    def test_login_page_is_public(self):
        response = self.middleware(self._anonymous_request('/accounts/login/'))
        self.assertEqual(response.status_code, 200)


class UnreadUrlRegistrationTests(SimpleTestCase):
    def test_unread_url_registered_only_with_client_mode(self):
        from accounts import urls as accounts_urls

        def routes():
            return [str(pattern.pattern)
                    for pattern in accounts_urls.urlpatterns]

        env = _env_without('CLIENT_MODE')
        with mock.patch.dict(os.environ, env, clear=True):
            importlib.reload(accounts_urls)
            self.assertNotIn('api/unread/', routes())
            with mock.patch.dict(os.environ, {'CLIENT_MODE': 'true'}):
                importlib.reload(accounts_urls)
                self.assertIn('api/unread/', routes())
        # Восстановление состояния модуля для остальных тестов.
        importlib.reload(accounts_urls)
        self.assertNotIn('api/unread/', routes())
