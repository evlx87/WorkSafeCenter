import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import ROLE_ADMIN, assign_role


class Command(BaseCommand):
    help = (
        'Создаёт первичного администратора и выводит пароль в stdout. '
        'Направляйте вывод только в защищённый файл, не в терминал или журнал.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--username',
            default='admin',
            help='Логин администратора (по умолчанию admin).',
        )
        parser.add_argument(
            '--email',
            default='',
            help='Необязательный адрес электронной почты.',
        )

    def handle(self, *args, **options):
        user_model = get_user_model()
        username = options['username'].strip()
        max_length = user_model._meta.get_field('username').max_length
        if not username or len(username) > max_length:
            raise CommandError('Недопустимый логин пользователя.')
        try:
            UnicodeUsernameValidator()(username)
        except ValidationError:
            raise CommandError('Недопустимый логин пользователя.') from None

        if user_model.objects.filter(username=username).exists():
            existing = user_model.objects.get(username=username)
            if existing.is_superuser:
                self.stderr.write(
                    'Пользователь уже существует; пароль не изменён.'
                )
                return
            raise CommandError(
                'Логин уже занят обычным пользователем; выберите другой.'
            )

        password = secrets.token_urlsafe(32)
        with transaction.atomic():
            user = user_model.objects.create_superuser(
                username=username,
                email=options['email'],
                password=password,
            )
            assign_role(user, ROLE_ADMIN)

        # Пароль печатается только по явному запросу команды. Деплой
        # перенаправляет этот поток в корневой файл с правами 0600.
        self.stdout.write(f'Логин: {user.username}')
        self.stdout.write(f'Пароль: {password}')
        self.stdout.write(
            'Смените пароль после первого входа; не сохраняйте этот вывод '
            'в журналах и терминале.'
        )
