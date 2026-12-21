from datetime import timedelta

from django.contrib.auth.models import Group, Permission, User
from django.db import models
from django.utils import timezone


ROLE_SPECIALIST = 'safety_specialist'
ROLE_ENGINEER = 'engineer'
ROLE_OBSERVER = 'observer'
ROLE_ADMIN = 'admin'

ROLE_CHOICES = (
    (ROLE_SPECIALIST, 'Специалист ОТ'),
    (ROLE_ENGINEER, 'Инженер'),
    (ROLE_OBSERVER, 'Наблюдатель'),
    (ROLE_ADMIN, 'Администратор'),
)

ROLE_GROUPS = {
    ROLE_SPECIALIST: 'Специалист ОТ',
    ROLE_ENGINEER: 'Инженер',
    ROLE_OBSERVER: 'Наблюдатель',
    ROLE_ADMIN: 'Администратор',
}


def get_role_groups():
    """Группы ролей, создаются при первом обращении (идемпотентно)."""
    groups = {}
    for code, name in ROLE_GROUPS.items():
        group, _ = Group.objects.get_or_create(name=name)
        groups[code] = group
    return groups


def assign_role(user, role):
    """Назначает роль: добавляет в группу роли и снимает остальные ролевые группы."""
    groups = get_role_groups()
    for code, group in groups.items():
        if code == role:
            user.groups.add(group)
        else:
            user.groups.remove(group)
    user.userprofile.role = role
    user.userprofile.save(update_fields=['role'])
    return user


class UserProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile'
    )
    role = models.CharField(
        "Роль",
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_OBSERVER,
    )
    public_key = models.TextField(
        "Публичный ключ (PEM format)",
        blank=True,
        null=True
    )
    auth_token_hash = models.CharField(
        "Хэш токена аутентификации",
        max_length=255,
        blank=True,
        null=True
    )
    auth_token_issued_at = models.DateTimeField(
        "Время выдачи токена",
        blank=True,
        null=True
    )
    auth_token_valid_until = models.DateTimeField(
        "Срок действия токена",
        blank=True,
        null=True
    )

    def is_token_expired(self):
        if not self.auth_token_valid_until:
            return True
        return timezone.now() > self.auth_token_valid_until

    def rotate_token(self, token_hash, ttl_days=90):
        self.auth_token_hash = token_hash
        self.auth_token_issued_at = timezone.now()
        self.auth_token_valid_until = self.auth_token_issued_at + timedelta(days=ttl_days)
        self.save(update_fields=['auth_token_hash', 'auth_token_issued_at', 'auth_token_valid_until'])

    def __str__(self):
        return self.user.username


class LoginAudit(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    ip_address = models.GenericIPAddressField()
    timestamp = models.DateTimeField(auto_now_add=True)
    success = models.BooleanField()
    user_agent = models.CharField(max_length=255, blank=True)
