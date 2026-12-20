from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class UserProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile'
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
