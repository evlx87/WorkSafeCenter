"""Безопасная выдача сохранённых файлов (скачивание вместо публичной раздачи /media/).

Политика доступа: любой аутентифицированный пользователь; роль здесь не требуется
(объектной авторизации по сотруднику в приложении нет — это не выдаётся за полную
авторизацию). Расширение до ролей делается оборачиванием ``download_file`` в
``role_required`` без изменения механики скачивания.

Путь/имя из URL не используются: только зарегистрированный тип модели и pk.
Отсутствие объекта, поля или физического файла — 404 без раскрытия абсолютных путей.
"""

import os

from django.apps import apps
from django.core.files.storage import storages
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.urls import reverse
from urllib.parse import urlencode


_ALLOWED = {
    "document": ("documents", "Document", "file"),
    "sout": ("assessments", "SOUTAssessment", "file"),
    "training": ("trainings", "Training", "document_scan"),
    "internship": ("trainings", "Internship", "document_scan"),
    "electrical": ("trainings", "ElectricalSafetyGroup", "document_scan"),
}


def _safe_basename(name):
    """Только имя файла из хранимого значения, без каталогов и пользовательского ввода."""
    if not name:
        return ""
    return os.path.basename(str(name).replace("\\", "/")).rsplit("/", 1)[-1]


def _open_field_file(instance, field_name):
    """Открыть сохранённый файл поля или вернуть None, если файла нет.

    Не доверяет truthiness поля: проверяет реальное наличие объекта, имени и
    физического файла в хранилище. Абсолютный путь наружу не раскрывается.
    """
    field = getattr(instance, field_name, None)
    if field is None or not getattr(field, "name", None):
        return None
    storage = storages["default"]
    if not storage.exists(field.name):
        return None
    try:
        return storage.open(field.name, "rb")
    except FileNotFoundError:
        return None


def download_field_file(instance, field_name, filename=None):
    """Вернуть FileResponse с прикреплённым безопасным именем и заголовками.

    ``filename`` не используется как путь — только подсказка имени скачивания;
    реальное имя всегда берётся из сохранённого имени поля (basename).
    """
    file_obj = _open_field_file(instance, field_name)
    if file_obj is None:
        raise Http404("Файл не найден.")
    safe_name = _safe_basename(
        getattr(file_obj, "name", "") or filename or "download")
    response = FileResponse(file_obj, as_attachment=True, filename=safe_name)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Cache-Control", "private, no-store")
    return response


def _resolve_model(model_key):
    entry = _ALLOWED.get(model_key)
    if entry is None:
        return None
    app_label, model_name, field_name = entry
    model = apps.get_model(app_label, model_name)
    if model is None:
        return None
    return model, field_name


def download_file(request, model, pk, filename=""):
    """Скачивание сохранённого файла только по зарегистрированному типу и pk.

    Неавторизованный — на логин с ``next`` (как остальные закрытые маршруты).
    Имя из URL не является путём: им не открывают файл, оно лишь подсказка имени.
    """
    if not request.user.is_authenticated:
        target = request.get_full_path() if request.method == "GET" else request.path
        return HttpResponseRedirect(
            f"{reverse('accounts:login')}?{urlencode({'next': target})}"
        )
    resolved = _resolve_model(model)
    if resolved is None:
        raise Http404("Неизвестный тип файла.")
    model, field_name = resolved
    instance = model.objects.filter(pk=pk).first()
    if instance is None:
        raise Http404("Файл не найден.")
    return download_field_file(instance, field_name, filename=filename or None)
