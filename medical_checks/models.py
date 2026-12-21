from django.db import models
from django.utils import timezone
from encrypted_model_fields.fields import EncryptedTextField

from employees.models import Employee


# Create your models here.
class MedicalCheck(models.Model):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        verbose_name="Работник")
    check_date = models.DateField(verbose_name="Дата осмотра")
    next_check_date = models.DateField(
        null=True, blank=True, verbose_name="Дата следующего осмотра")
    result = EncryptedTextField(blank=True, verbose_name="Результаты осмотра")
    is_valid = models.BooleanField(default=True, verbose_name="Действителен")

    class Meta:
        verbose_name = "Медосмотр"
        verbose_name_plural = "Медосмотры"
        indexes = [
            models.Index(fields=['employee', 'next_check_date']),
            models.Index(fields=['check_date']),
        ]
        unique_together = [
            ('employee', 'check_date'),
        ]

    @property
    def is_overdue(self):
        """Проверяет, просрочен ли медосмотр."""
        if not self.next_check_date:
            return False
        from datetime import date

        next_check_date = self.next_check_date
        if isinstance(next_check_date, str):
            next_check_date = date.fromisoformat(next_check_date)
        return next_check_date < date.today()

    @property
    def days_to_expire(self):
        """Количество дней до истечения срока."""
        if not self.next_check_date:
            return None
        from datetime import date

        next_check_date = self.next_check_date
        if isinstance(next_check_date, str):
            next_check_date = date.fromisoformat(next_check_date)
        return (next_check_date - timezone.now().date()).days
