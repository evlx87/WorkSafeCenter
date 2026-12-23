import os
import subprocess
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = (
        'Создаёт проверяемую резервную копию PostgreSQL в формате custom. '
        'Пароль передаётся дочернему pg_dump через окружение, не в argv.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--output',
            required=True,
            help='Абсолютный путь к создаваемому файлу резервной копии.',
        )

    def handle(self, *args, **options):
        output = Path(options['output'])
        if not output.is_absolute():
            raise CommandError('Путь резервной копии должен быть абсолютным.')
        if not output.parent.is_dir():
            raise CommandError('Каталог резервных копий не существует.')

        db = connection.settings_dict
        if 'postgresql' not in db.get('ENGINE', ''):
            raise CommandError(
                'Резервное копирование доступно только для PostgreSQL.'
            )
        password = db.get('PASSWORD') or ''
        cmd = [
            'pg_dump',
            '--format=custom',
            '--no-password',
            f'--host={db.get("HOST") or "127.0.0.1"}',
            f'--port={db.get("PORT") or "5432"}',
            f'--username={db.get("USER") or ""}',
            f'--dbname={db.get("NAME") or ""}',
        ]
        env = os.environ.copy()
        env['PGPASSWORD'] = password
        env.setdefault('PGCONNECT_TIMEOUT', '15')
        temp = output.parent / f'.{output.name}.{os.getpid()}.tmp'
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, 'wb') as stream:
                result = subprocess.run(
                    cmd,
                    stdout=stream,
                    stderr=subprocess.PIPE,
                    env=env,
                    check=False,
                )
            if result.returncode != 0:
                details = result.stderr.decode('utf-8', 'replace').strip()
                if password:
                    details = details.replace(password, '***')
                raise CommandError(
                    'pg_dump завершился с кодом '
                    f'{result.returncode}: {details}'
                )
            if temp.stat().st_size <= 5:
                raise CommandError('pg_dump создал пустую резервную копию.')
            with temp.open('rb') as check:
                if check.read(5) != b'PGDMP':
                    raise CommandError(
                        'Файл не является архивом pg_dump custom.'
                    )
            os.replace(temp, output)
        except Exception:
            temp.unlink(missing_ok=True)
            raise
        self.stdout.write(f'Резервная копия создана: {output}')
