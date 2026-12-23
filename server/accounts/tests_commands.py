import hashlib
import io
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.models import ROLE_ADMIN, UserProfile


class CreateInitialAdminCommandTests(TestCase):
    def test_creates_superuser_with_admin_role_and_random_password(self):
        out = io.StringIO()
        call_command(
            'create_initial_admin', '--email', 'root@example.org', stdout=out
        )
        user = get_user_model().objects.get(username='admin')
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertEqual(user.email, 'root@example.org')
        self.assertEqual(UserProfile.objects.get(user=user).role, ROLE_ADMIN)
        self.assertTrue(user.groups.filter(name='Администратор').exists())
        password = next(
            line.split(': ', 1)[1]
            for line in out.getvalue().splitlines()
            if line.startswith('Пароль: ')
        )
        self.assertTrue(user.check_password(password))
        self.assertNotIn(
            'root@example.org', out.getvalue().split('Смените')[0]
        )

    def test_existing_superuser_is_not_changed(self):
        user = get_user_model().objects.create_superuser(
            'admin', 'a@b.c', 'Old-password-123'
        )
        out = io.StringIO()
        err = io.StringIO()
        call_command(
            'create_initial_admin',
            '--username',
            'admin',
            stdout=out,
            stderr=err,
        )
        user.refresh_from_db()
        self.assertTrue(user.check_password('Old-password-123'))
        self.assertEqual(out.getvalue(), '')
        self.assertIn('не изменён', err.getvalue())

    def test_existing_regular_user_blocks_creation(self):
        get_user_model().objects.create_user(
            'admin', password='Old-password-123'
        )
        with self.assertRaisesMessage(CommandError, 'Логин уже занят'):
            call_command(
                'create_initial_admin',
                '--username',
                'admin',
                stdout=io.StringIO(),
            )
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_invalid_username_rejected(self):
        for username in ('', 'bad name', 'x' * 200):
            with self.assertRaises(CommandError):
                call_command(
                    'create_initial_admin',
                    '--username',
                    username,
                    stdout=io.StringIO(),
                )
        self.assertFalse(get_user_model().objects.exists())

    def test_custom_username_and_role(self):
        out = io.StringIO()
        call_command(
            'create_initial_admin', '--username', 'root90', stdout=out
        )
        user = get_user_model().objects.get(username='root90')
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.profile.role, ROLE_ADMIN)
        self.assertTrue(user.groups.filter(name='Администратор').exists())
        self.assertIn('Логин: root90', out.getvalue())


class BackupDatabaseCommandTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name) / 'backup.dump'
        self.connection = mock.MagicMock()
        self.connection.settings_dict = {
            'ENGINE': 'django.db.backends.postgresql',
            'HOST': '127.0.0.1',
            'PORT': '5432',
            'USER': 'wsc',
            'NAME': 'wsc',
            'PASSWORD': 'test-password',
        }
        patcher = mock.patch(
            'accounts.management.commands.backup_database.connection',
            self.connection,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, side_effect, stdout=None):
        with mock.patch(
            'accounts.management.commands.backup_database.subprocess.run',
            side_effect=side_effect,
        ) as run:
            call_command(
                'backup_database',
                '--output',
                str(self.output),
                stdout=stdout or io.StringIO(),
            )
        return run

    def test_success_writes_private_temp_then_atomic_replace(self):
        def fake_run(cmd, **kwargs):
            self.assertNotIn('test-password', ' '.join(cmd))
            self.assertEqual(kwargs['env']['PGPASSWORD'], 'test-password')
            kwargs['stdout'].write(b'PGDMP\x01\x0e\x00\x08\x0b')
            return subprocess.CompletedProcess(cmd, 0, stderr=b'')

        out = io.StringIO()
        self._run(fake_run, out)
        self.assertEqual(
            self.output.read_bytes(), b'PGDMP\x01\x0e\x00\x08\x0b'
        )
        self.assertIn('создана', out.getvalue())
        self.assertNotIn('test-password', out.getvalue())

    def test_failure_removes_temp_and_does_not_create_target(self):
        def fake_run(cmd, **kwargs):
            kwargs['stdout'].write(b'partial')
            return subprocess.CompletedProcess(
                cmd, 1, stderr=b'connection failed test-password'
            )

        with self.assertRaises(CommandError) as ctx:
            self._run(fake_run)
        message = str(ctx.exception)
        self.assertIn('connection failed ***', message)
        self.assertNotIn('test-password', message)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_empty_or_non_pgdmp_output_rejected(self):
        for payload in (b'', b'not-a-dump'):

            def fake_run(cmd, **kwargs):
                kwargs['stdout'].write(payload)
                return subprocess.CompletedProcess(cmd, 0, stderr=b'')

            with self.assertRaises(CommandError):
                self._run(fake_run)
            self.assertFalse(self.output.exists())

    def test_requires_absolute_existing_directory(self):
        with self.assertRaises(CommandError):
            call_command(
                'backup_database',
                '--output',
                'relative.dump',
                stdout=io.StringIO(),
            )
        with self.assertRaises(CommandError):
            call_command(
                'backup_database',
                '--output',
                str(Path(self.tmp.name) / 'missing' / 'x.dump'),
                stdout=io.StringIO(),
            )

    def test_rejects_sqlite(self):
        self.connection.settings_dict = {
            'ENGINE': 'django.db.backends.sqlite3'
        }
        with mock.patch(
            'accounts.management.commands.backup_database.subprocess.run'
        ) as run:
            with self.assertRaisesMessage(
                CommandError, 'только для PostgreSQL'
            ):
                call_command(
                    'backup_database',
                    '--output',
                    str(self.output),
                    stdout=io.StringIO(),
                )
            run.assert_not_called()

    def test_existing_target_not_overwritten_when_dump_fails(self):
        self.output.write_bytes(b'PGDMP\x01\x0e\x00\x08\x0bold-data')

        def fake_run(cmd, **kwargs):
            kwargs['stdout'].write(b'partial')
            return subprocess.CompletedProcess(cmd, 1, stderr=b'boom')

        with self.assertRaises(CommandError):
            self._run(fake_run)
        self.assertEqual(
            self.output.read_bytes(), b'PGDMP\x01\x0e\x00\x08\x0bold-data'
        )


class MigrateTokensCommandTests(TestCase):
    def test_hashes_plaintext_and_skips_sha256_hex(self):
        user_model = get_user_model()
        plain_user = user_model.objects.create_user('plain', password='x')
        hashed_user = user_model.objects.create_user('hashed', password='x')
        hex_hash = 'a' * 64
        UserProfile.objects.update_or_create(
            user=plain_user, defaults={'auth_token_hash': 'legacy-token'}
        )
        UserProfile.objects.update_or_create(
            user=hashed_user, defaults={'auth_token_hash': hex_hash}
        )
        out = io.StringIO()
        call_command('migrate_tokens', stdout=out)
        plain_user.profile.refresh_from_db()
        hashed_user.profile.refresh_from_db()
        self.assertEqual(
            plain_user.profile.auth_token_hash,
            hashlib.sha256(b'legacy-token').hexdigest(),
        )
        self.assertEqual(hashed_user.profile.auth_token_hash, hex_hash)
        self.assertIn('1 токенов обработано, 1 пропущено', out.getvalue())
