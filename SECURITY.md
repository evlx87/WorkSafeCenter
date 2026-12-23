# Безопасность WorkSafeCenter

## Права на `media/` и `static/` (production)

Локальная проверка (Windows, рабочая станция разработчика) показала корректные ACL:
`NT AUTHORITY\SYSTEM`, `BUILTIN\Administrators` и `EVLX-PC\evlx` имеют полные права
`(F)` на `static/` и `static/fonts/`; посторонних записей нет. Каталог `media/`
в репозитории отсутствует — его создаёт Django при первой загрузке файла, права
на него задаёт деплой-скрипт (deploy_worksafe.sh: `${PROJECT_DIR}` 755 wsc, `secrets/` 700 root,
`initial_credentials` 600 root, `.env` 600/640 root:wsc; слепого `chown -R` по секретам нет).
**Это локальный факт Windows, не Linux-проверка: Linux-права задаёт deploy, не этот документ.**

Для production-пользователя (отдельная учётная запись, от которой работает Gunicorn):

1. `media/` и `static/` принадлежат app-пользователю; группа — только `SYSTEM`
   и `Administrators` (никаких «Everyone», «Users» на запись).
2. `static/` после `collectstatic` — только чтение для app-пользователя
   (запись не нужна); `media/` — чтение+запись (загрузка документов/сканов).
3. Никаких исполняемых прав на `media/`: загруженные файлы никогда не
   исполняются (дополнительно закрывает `validate_file_extension` +
   `validate_pdf_or_image` в `documents/models.py` и `trainings/validators.py`).
4. Проверка после деплоя: `icacls media static static\fonts` (Windows) /
   `namei -l` (Linux) и сверка с ожидаемым владельцем.

## Публичная раздача файлов убрана (сделано в этой сессии)

- `config/urls.py` больше **не** добавляет `static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)`:
  маршрута `/media/...` нет ни в DEBUG, ни в production (проверено resolve: Resolver404; тесты: анонимный
  `/media/` → 302 на логин с `next`, аутентифицированный `/media/` → 404). `MEDIA_URL`/`MEDIA_ROOT` из
  `config/settings/base.py` убраны — storage остаётся, URL-атрибут наружу не выставляется.
- `LoginRequiredMiddleware` больше не исключает `/media/` из белого списка (защита в глубину).
- nginx в `deploy_worksafe.sh` не содержит `location /media/` — только `/static/` (alias staticfiles/)
  и прокси на 127.0.0.1:8000; чужие конфиги не удаляются, конфликт listen — понятная ошибка без `rm`.
- Выдача файлов — только закрытый `accounts:download_file` (зарегистрированные типы document/sout/training/
  internship/electrical; аноним → 302 на логин с `next`; аутентифицированный → 200 `FileResponse`
  `as_attachment=True`, имя = `os.path.basename` сохранённого поля, не пользовательский ввод и не URL;
  `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`; отсутствие объекта/поля/физического
  файла → 404 без раскрытия абсолютных путей и причин). Путь/имя из URL не используются для открытия файла.
- Виджеты `accounts/widgets.SafeClearableFileInput` и `accounts/admin_widgets.SafeAdminFileWidget`
  (+ шаблон `accounts/templates/accounts/widgets/safe_clearable_file_input.html`) не выводят
  `<a href="...url">` — только basename текущего файла, чекбокс очистки и input. Применены в
  `documents/forms.py` (DocumentForm) и `trainings/forms.py` (TrainingForm, InternshipForm);
  обычные ModelForm и админ-inline (SOUTInline на change page Workplace) не имеют raw-ссылки.
- В шаблонах убраны все прямые `.url`: `documents_list.html` (download URL документа), `employee_detail.html`
  (оба блока Training — `training.document_scan` и `employee_documents` `doc.document_scan` → download URL обучения),
  `instruction_form.html` (мёртвый блок «Текущий файл» у `Instruction`, у которого нет `document_scan`).
  `git grep` по `\.file\.url`/`document_scan\.url`/`/media/`/`MEDIA_URL` в py/html вне UPDATE_PLAN/README/SECURITY/deploy чист.

**Ограничение (не выдавать за большее):** это защита *доступа к файлу* (маршрут закрыт, имя безопасно,
заголовки attachment/nosniff/no-store), а не объектная авторизация по сотруднику — её в приложении нет.
Политика скачивания — «любой аутентифицированный»; ролевой гейт — расширение оборачиванием `role_required`
без изменения механики. Валидаторы (`validate_pdf_or_image`/`validate_file_extension`/`validate_file_size`) —
не антивирус и не гарантия безопасного содержимого; только расширение/магическая сигнатура PDF/размер.

## Клиент-сервер: токен агента и `/accounts/api/`

- **Токен агента (`WSC_AGENT_TOKEN`)** — отдельный механизм аутентификации
  эндпоинта уведомлений: не кука, не сессия, не роль и не 2FA-файл-ключ. Живёт в
  `.env` (640 `root:wsc`, читает процесс приложения) и в копии
  `secrets/agent_token` (600 `root:root`) для раздачи клиентским машинам. На
  клиенте — файл `%USERPROFILE%\worksafe-token.txt` (читается только этим
  пользователем). Значение токена нигде не печатается и не логируется.
- **Эндпоинт `/accounts/api/unread/`**: 401 без валидного заголовка
  `Authorization: Bearer <WSC_AGENT_TOKEN>`; 200 только при валидном токене.
  Регистрируется лишь при `CLIENT_MODE=true` — флаг не ослабляет роли и не
  отключает веб-UI (fallback остаётся).
- **Passthrough middleware для `/accounts/api/`**: `LoginRequiredMiddleware`
  пропускает эти маршруты дальше (иначе анонимный токен-запрос получал бы 302 на
  логин вместо JSON). Каждый новый маршрут `/accounts/api/<ресурс>/` обязан иметь
  собственный гейт доступа: токен агента — для уведомлений, `role_required` —
  для записи (B.3). Общий passthrough сам по себе не даёт доступа.
- **Клиент не хранит локальную копию БД/файлов** (офлайн не поддерживается
  осознанно): все данные — только через серверные эндпоинты; файлы — только
  закрытый `accounts:download_file`.
- **Честные ограничения:** токен агента — общий секрет сервера (один токен на
  сервер; пер-пользовательский scope не реализован — scope «выбранный работник»
  фиксируется при выдаче, прямого FK `Employee→User` в проекте нет). Ротация —
  замена `WSC_AGENT_TOKEN` в `.env` + повторная раздача на клиентские машины.
  HTTP-пилот: токен идёт по открытому HTTP до настройки TLS (см. ниже).

## HTTP-пилот (деплой) — честные ограничения

- `HTTPS_READY=false` по умолчанию: до certbot `SECURE_SSL_REDIRECT`/`CSRF_COOKIE_SECURE`/`SESSION_COOKIE_SECURE`
  выключены (иначе 403 CSRF на http-логине после смены пароля — фикс efc20d6). Cookie-флаги Secure и HSTS —
  за флагом; включаются одной строкой `HTTPS_READY=true` в `.env` после DNS+certbot.
- Пароли и cookie в пилоте идут по открытому HTTP (nginx на 80, без TLS) — явное ограничение; автосертификаты
  и HTTPS скриптом не обещаются. Секреты не печатаются в stdout/логах (только путь к `initial_credentials`),
  в `psql`/argv не интерполируются (psql-vars/stdind; `PGPASSWORD` — env процесса).
- Реального деплоя/systemd/nginx/PostgreSQL в этой сессии не было — только `bash -n` и изолированный mock-харнесс
  (9 зондов: /media/ не публикуется, нет rm чужих конфигов, нет set -x/печати секретов, валидация аргументов до
  изменений, fetch+чистота tracked+HEAD, migrate/collectstatic/check каждый запуск, .env только при отсутствии +
  chmod 600, ufw только active без enable, systemd restart+is-active). Не заявлять «сервер развёрнут».

## Прочее

- Срок 2FA-ключа и ротация: файл-ключ обязателен только при ВЫДАННОМ непросроченном токене (пустой/истёкший
  `auth_token_hash` → вход по логину/паролю; не `@csrf_exempt` — CSRF не отключается). «2FA» как законченная
  реализация не заявляется — это файл-ключ по непросроченному токену.
- `CSRF_TRUSTED_ORIGINS` из env — обязательный список Origin (не Host) для POST; деплой пишет
  `http://<server>,http://localhost,http://127.0.0.1` (вторая причина 403 «Origin not trusted» закрыта).
- W001 `employees.Employee.email` `unique=True` на зашифрованном поле — известное предупреждение, не деплой-ошибка.