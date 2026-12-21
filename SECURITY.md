# Безопасность WorkSafeCenter

## Права на `media/` и `static/` (production)

Локальная проверка (Windows, рабочая станция разработчика) показала корректные ACL:
`NT AUTHORITY\SYSTEM`, `BUILTIN\Administrators` и `EVLX-PC\evlx` имеют полные права
`(F)` на `static/` и `static/fonts/`; посторонних записей нет. Каталог `media/`
в репозитории отсутствует — его создаёт Django при первой загрузке файла, права
на него выдаются при деплое.

Для production-пользователя (отдельная учётная запись, от которой работает
Gunicorn/uWSGI/celery worker):

1. `media/` и `static/` принадлежат app-пользователю; группа — только `SYSTEM`
   и `Administrators` (никаких «Everyone», «Users» на запись).
2. `static/` после `collectstatic` — только чтение для app-пользователя
   (запись не нужна); `media/` — чтение+запись (загрузка документов/сканов).
3. Никаких исполняемых прав на `media/`: загруженные файлы никогда не
   исполняются (дополнительно закрывает `validate_file_extension` +
   `validate_pdf_or_image` в `documents/models.py`).
4. Проверка после деплоя: `icacls media static static\fonts` (Windows) /
   `namei -l` (Linux) и сверка с ожидаемым владельцем.

Проверка локально выполнена в сессии 2026-12-21; результат зафиксирован в
`UPDATE_PLAN.md` (раздел 2, пункт «Проверить права на media/ и static/»).