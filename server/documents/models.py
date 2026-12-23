import os

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from employees.models import Employee
from trainings.validators import validate_pdf_or_image


def validate_file_extension(value):
    ext = os.path.splitext(value.name)[1].lower()
    if ext in (
        '.exe',
        '.bat',
        '.cmd',
        '.ps1',
        '.sh',
        '.js',
        '.vbs',
        '.scr',
        '.com',
            '.pif'):
        raise ValidationError('Загрузка исполняемых файлов запрещена.')


def validate_file_size(value, max_bytes=10 * 1024 * 1024):
    """Единый лимит размера: 10 МБ по умолчанию для всех FileField."""
    if value and getattr(value, 'size', 0) > max_bytes:
        raise ValidationError(
            f'Размер файла не должен превышать {max_bytes // 1024 // 1024} МБ')


# Create your models here.
class Category(models.Model):  # Сначала категория
    CATEGORY_CHOICES = (
        ('FIRE', 'Пожарная безопасность'),
        ('ELECTRO', 'Электробезопасность'),
        ('HYGIENE', 'Гигиена и санитария'),
        ('HEIGHT', 'Работы на высоте'),
        ('OFFICE', 'Офисная работа'),
        ('OTHER', 'Прочее'),
    )

    name = models.CharField(
        "Название категории",
        max_length=100,
        choices=CATEGORY_CHOICES)

    class Meta:
        verbose_name = "Категория документов"
        verbose_name_plural = "Категории документов"

    def __str__(self):
        return self.name


class Document(models.Model):
    DOCUMENT_TYPES = (
        ('FEDERAL', 'Нормативно-правовой акт (РФ)'),
        ('LOCAL', 'Локальный нормативный акт (Организация)'),
        ('INSTRUCTION', 'Инструкция по ОТ'),
        ('ORDER', 'Приказ/Распоряжение'),
        ('CERTIFICATE', 'Сертификат/Удостоверение'),
        ('DIPLOMA', 'Диплом профессиональной переподготовки'),
        ('PROTOCOL', 'Протокол проверки знаний'),
        ('CERT_QUAL', 'Удостоверение о повышении квалификации'),
        ('CERT_COMPL', 'Сертификат о повышении квалификации'),
        ('DIPLOMA_RETR', 'Диплом о профессиональной переподготовке'),
    )

    title = models.CharField(max_length=200, verbose_name="Название")
    document_type = models.CharField(
        max_length=20,
        choices=DOCUMENT_TYPES,
        verbose_name="Тип документа")
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Категория")
    file = models.FileField(
        upload_to='documents/',
        verbose_name="Файл",
        null=True,
        blank=True,
        validators=[validate_pdf_or_image,
                    validate_file_extension, validate_file_size],
    )
    external_link = models.URLField(
        verbose_name="Ссылка на ресурс",
        null=True,
        blank=True,
        help_text="Например, на Консультант+")
    # Поля для контроля сроков (важно для ЛНА и инструкций)
    end_date = models.DateField(
        verbose_name="Срок действия до",
        null=True,
        blank=True)
    # Оставляем связь с сотрудником для персональных документов
    employee = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        verbose_name="Работник")
    upload_date = models.DateField(
        auto_now_add=True,
        verbose_name="Дата загрузки")

    class Meta:
        verbose_name = "Документ"
        verbose_name_plural = "Документы"
        indexes = [
            models.Index(fields=['category', 'end_date']),
            models.Index(fields=['end_date']),
            models.Index(fields=['upload_date']),
        ]

    def __str__(self):
        return self.title

    @property
    def is_overdue(self):
        if not self.end_date:
            return False
        from datetime import date

        end_date = self.end_date
        if isinstance(end_date, str):
            end_date = date.fromisoformat(end_date)
        return end_date < timezone.now().date()

    @property
    def days_to_expire(self):
        """Количество дней до истечения срока."""
        if not self.end_date:
            return None
        from datetime import date

        end_date = self.end_date
        if isinstance(end_date, str):
            end_date = date.fromisoformat(end_date)
        return (end_date - timezone.now().date()).days
