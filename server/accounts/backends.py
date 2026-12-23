import hashlib
import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from accounts.models import UserProfile

UserModel = get_user_model()


class CertificateAuthBackend(ModelBackend):
    """Бэкенд аутентификации по файлу-ключу (2FA). Файл-ключ обязателен ТОЛЬКО когда у
    пользователя выдан токен (auth_token_hash не пуст и не истёк). Если токен не выдавался
    (профиль без ключа — админ, созданный деплоем, до generate_keys) — достаточно логина/пароля:
    вход не блокируется отсутствием файла (иначе после смены пароля нельзя войти вообще).
    """

    def authenticate(
            self,
            request,
            username=None,
            password=None,
            auth_file=None,
            **kwargs):
        # 1. Стандартная проверка логина/пароля
        user = super().authenticate(request, username, password, **kwargs)

        if not user or not user.is_active:
            return None

        try:
            profile = UserProfile.objects.get(user=user)
        except UserProfile.DoesNotExist:
            # Профиля нет — 2FA не включён для пользователя, логин/пароля
            # достаточно.
            return user

        # 2. Токен не выдавался (пусто) или истёк — файл-ключ не требуется:
        # 2FA не активен до первой генерации ключа (generate_keys). Не
        # блокируем вход.
        if not profile.auth_token_hash or profile.is_token_expired():
            return user

        # 3. 2FA активен (выдан непросроченный токен) — файл-ключ обязателен и
        # проверяется.
        if not auth_file:
            return None

        try:
            # Читаем файл-ключ
            file_content = auth_file.read().decode('utf-8')
            auth_file.seek(0)  # Возвращаем указатель в начало

            # Извлекаем токен из файла (формат: KEY=token_value)
            token = None
            for line in file_content.split('\n'):
                if line.startswith('KEY='):
                    token = line.split('=', 1)[1].strip()
                    break

            if not token:
                return None

            # 4. Сравниваем хэши (безопасное сравнение)
            input_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
            stored_hash = profile.auth_token_hash

            if secrets.compare_digest(input_hash, stored_hash):
                return user
            else:
                return None

        except Exception as e:
            import logging
            logging.warning(f"Auth failed for {username}: {str(e)[:50]}")
            return None
