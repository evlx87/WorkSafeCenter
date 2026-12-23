"""Проверки production-настроек и health-check."""
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from config import views


SERVER_DIR = Path(__file__).resolve().parent.parent


def _run_python(code, env_file=None, extra_env=None):
    env = {
        'PATH': os.environ.get('PATH', ''),
        'SYSTEMROOT': os.environ.get('SYSTEMROOT', ''),
        'DJANGO_SETTINGS_MODULE': 'config.settings',
        'DJANGO_ENV': 'production',
    }
    if env_file is not None:
        env['DJANGO_ENV_FILE'] = str(env_file)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, '-c', code],
        cwd=SERVER_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _write_prod_env(env_file, **overrides):
    env = {
        'DJANGO_SECRET_KEY': secrets.token_urlsafe(40),
        'DB_ENGINE': 'django.db.backends.postgresql',
        'DB_NAME': 'worksafecenter_test',
        'DB_USER': 'worksafecenter_test',
        'DB_PASSWORD': secrets.token_urlsafe(24),
        'DB_HOST': '127.0.0.1',
        'DB_PORT': '5432',
        'ALLOWED_HOSTS': 'wsc.example.org,127.0.0.1,localhost',
        'CSRF_TRUSTED_ORIGINS': (
            'https://wsc.example.org,https://localhost,https://127.0.0.1'
        ),
        'FIELD_ENCRYPTION_KEY': Fernet.generate_key().decode(),
        'WSC_STATIC_ROOT': '/tmp/wsc-test-static',
        'WSC_MEDIA_ROOT': '/tmp/wsc-test-media',
        'WSC_KEYS_DIR': '/tmp/wsc-test-keys',
        'WSC_LOG_DIR': '/tmp/wsc-test-logs',
        'HTTPS_READY': 'true',
        'DEBUG': 'True',
        'DEBUG_LOGIN': 'true',
    }
    env.update(overrides)
    env_file.write_text(
        '\n'.join(f'{key}={value}' for key, value in env.items()),
        encoding='utf-8',
    )


class HealthzTests(TestCase):
    def test_healthz_ok_without_login(self):
        response = self.client.get(reverse('healthz'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})
        self.assertEqual(response['Cache-Control'], 'no-store')

    def test_healthz_failure_is_503_without_exception(self):
        import json
        from django.db import DatabaseError
        from django.test import RequestFactory
        request = RequestFactory().get('/healthz/')
        with mock.patch.object(
            views.connection, 'cursor', side_effect=DatabaseError('secret dsn')
        ):
            with self.assertLogs('config.views', level='ERROR') as captured:
                response = views.healthz(request)
            self.assertIn('Проверка готовности', '\n'.join(captured.output))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content),
                         {'status': 'unavailable'})
        self.assertNotIn('secret dsn', response.content.decode())
        self.assertEqual(response['Cache-Control'], 'no-store')

    def test_healthz_methods(self):
        self.assertEqual(self.client.head(reverse('healthz')).status_code, 200)
        self.assertEqual(self.client.post(reverse('healthz')).status_code, 405)


@override_settings(ALLOWED_HOSTS=['testserver'])
class ProductionSettingsTests(SimpleTestCase):
    def test_production_imports_strict_env_file_and_disables_debug(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / 'production.env'
            _write_prod_env(env_file)
            code = (
                'from django.conf import settings\n'
                'assert settings.DEBUG is False\n'
                'assert settings.SECURE_SSL_REDIRECT is True\n'
                'assert settings.SESSION_COOKIE_SECURE is True\n'
                'assert settings.CSRF_COOKIE_SECURE is True\n'
                'assert settings.SECURE_HSTS_SECONDS > 0\n'
                'assert settings.BASE_DIR.as_posix().endswith("/server")\n'
                'assert settings.STATIC_ROOT.as_posix() == "/tmp/wsc-test-static"\n'
                'assert settings.MEDIA_ROOT.as_posix() == "/tmp/wsc-test-media"\n'
                'assert settings.KEYS_DIR.as_posix() == "/tmp/wsc-test-keys"\n'
                'assert not hasattr(settings, "DEBUG_LOGIN")\n'
                'assert settings.MEDIA_URL is None\n'
                'from django.core.files.storage import storages\n'
                'assert Path(storages["default"].location) == settings.MEDIA_ROOT\n'
                'try:\n'
                '    storages["default"].url("documents/a.pdf")\n'
                'except ValueError:\n'
                '    pass\n'
                'else:\n'
                '    raise AssertionError("MEDIA_URL must be disabled")\n'
                'print("production-ok")\n'
            )
            code = 'from pathlib import Path\n' + code
            result = _run_python(code, env_file=env_file)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('production-ok', result.stdout)

    def test_weak_secret_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / 'bad.env'
            _write_prod_env(env_file, DJANGO_SECRET_KEY='short')
            result = _run_python('import config.settings', env_file=env_file)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('DJANGO_SECRET_KEY', result.stderr)
            self.assertNotIn('short', result.stdout)

    def test_https_mode_rejects_http_origins(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / 'http.env'
            _write_prod_env(
                env_file, CSRF_TRUSTED_ORIGINS='http://wsc.example.org')
            result = _run_python('import config.settings', env_file=env_file)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('HTTPS_READY', result.stderr)

    def test_relative_media_root_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / 'rel.env'
            _write_prod_env(env_file, WSC_MEDIA_ROOT='media')
            result = _run_python('import config.settings', env_file=env_file)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('WSC_MEDIA_ROOT', result.stderr)

    def test_wildcard_hosts_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / 'wild.env'
            _write_prod_env(env_file, ALLOWED_HOSTS='*')
            result = _run_python('import config.settings', env_file=env_file)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('ALLOWED_HOSTS', result.stderr)
