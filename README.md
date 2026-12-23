# WorkSafeCenter

**WorkSafeCenter** — автоматизированная информационная система управления охраной труда и техносферной безопасностью. Ведёт учёт сотрудников, медосмотров, обучения и инструктажей, СОУТ, профессиональных рисков, инцидентов, документов и уведомлений.

Проект в активной разработке: основная модель данных и CRUD-представления работают; тестовый пакет на SQLite `:memory:` проходит в полном составе — **116 passed, 133 subtests** (`pytest -o addopts='' -q --disable-warnings` в Windows `.venv`; счёт пересчитан в этой сессии, старые «36»/«99» из черновиков не использовать).

## Текущее состояние

- Приложение: **Django 6.0.5**, Python ≥3.12 (в Windows проверен 3.15.2), PostgreSQL в production, SQLite в тестах.
- Модули: `accounts`, `employees`, `organization`, `trainings`, `assessments`, `documents`, `incidents`, `medical_checks`, `notifications`, `reports`.
- Аутентификация: логин/пароль + файл-ключ (обязателен только при выданном непросроченном токене; это не полноценная «двухфакторная реализация» — не обещать как 2FA). `LoginRequiredMiddleware` с белым списком URL-префиксов; `/media/` из исключений убран (защита в глубину).
- Роли: группы Специалист ОТ / Инженер / Наблюдатель / Администратор, `UserProfile.role`, `role_required`/`role_in`; применены к отчётным URL (class-based через `dispatch`). На остальных страницах (employees/edit, admin, ключи) — точечно по выбору, пока только отчёты.
- Шифрование чувствительных полей через `django-encrypted-model-fields` (`FIELD_ENCRYPTION_KEY` обязателен). W001 `Employee.email` `unique=True` на зашифрованном поле — известное предупреждение, не деплой-ошибка.
- **Файлы (сканы документов/СОУТ/обучения/стажировок/групп электробезопасности) не раздаются публично**: в `config/urls.py` нет `static(settings.MEDIA_URL, ...)`, nginx не публикует `/media/` (деплой). Скачивание — только `accounts:download_file/<model>/<pk>/` для аутентифицированного пользователя: `FileResponse` `attachment` + `X-Content-Type-Options: nosniff` + `Cache-Control: private, no-store`; отсутствие объекта/поля/физического файла — 404 без раскрытия путей; имя всегда `basename` сохранённого поля, не пользовательский ввод. Виджеты форм и админки не выводят raw `.url`. Это НЕ объектная авторизация по сотруднику — её в приложении нет; политика «любой аутентифицированный», ролевой гейт — расширение оборачиванием `role_required`.
- **Клиент-сервер (профиль `client`, ветка `dev/client-server`) — трек, не блокирует этап 1.** Сервер остаётся Django (тот же gunicorn/nginx/PostgreSQL/роли/`role_required`, ничего не переписываем на другом стеке). Клиент Windows 10/11 — тонкий клиент-токен + ярлык: `client/install/install_client.ps1` (ярлык на рабочем столе без ввода адреса, 0 правок сервера для ярлыка; задача планировщика `WorkSafeNotify` раз в 15 мин → `curl` к `/accounts/api/unread/` с токеном агента → toast). Системное уведомление — один JSON-эндпоинт `accounts:unread` (токен агента, не кука, не роль; `role_required` его не трогает). REST-слоя (DRF/ViewSet) в проекте нет — REST добавляется точечно (B.2 unread, потом B.3 запись по роли), только когда нужен. `CLIENT_MODE`-флаг — 1 `if` в `accounts/urls.py` (без миграций), включается только если 8.0 подтвердит критерий 6 «без веб-интерфейса»; до подтверждения в README/деплое не обещать. Реального деплоя в этой сессии не было — только `bash -n` + изолированный mock-харнесс.
- Тесты: pytest; корневой `conftest.py` принудительно SQLite `:memory:`, блокирует Postgres-тестовую БД и внешние переменные окружения.

## Структура репозитория

```
WorkSafeCenter/
├── accounts/            # Пользователи, роли/access, middleware входа, защищённое скачивание файлов, безопасные виджеты, B.2 unread (CLIENT_MODE)
├── employees/           # Сотрудники, импорт из Excel, шифруемые email/телефон
├── organization/        # Реквизиты, отделы, должности, площадки
├── trainings/           # Программы, обучение, инструктажи, стажировки, группы электробезопасности
├── assessments/         # Рабочие места, СОУТ, оценка рисков
├── documents/           # Документы и категории, контроль сроков действия
├── incidents/           # Несчастные случаи и микротравмы
├── medical_checks/      # Медосмотры, статусы «просрочен / истекает / действует»
├── notifications/       # Генерация уведомлений по срокам
├── reports/             # Панели соответствия, план-графики, статистика (ролевой гейт)
├── config/settings/     # base / development / production
├── client/install/      # install_client.ps1 — артефакт пилота B.1 (вне Django, не app, не в requirements.txt, не в deploy)
├── conftest.py          # Тестовая маршрутизация: SQLite в памяти, патч имени Postgres-БД
├── pytest.ini           # Настройки pytest и django-find-project
├── deploy_worksafe.sh   # Ubuntu 24.04/26.04: первый запуск настраивает сервер, повторный обновляет весь код
├── env.sample           # Шаблон .env без секретов (DB_ENGINE, DEBUG, CSRF_TRUSTED_ORIGINS, HTTPS_READY)
└── UPDATE_PLAN.md       # План развития проекта (фактический счёт и честные ограничения)
```

## Быстрый старт (локальная разработка, Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt        # runtime-зависимости (Django 6.0.5, gunicorn 27.0.1, psycopg2-binary ...)
pip install -r requirements-dev.txt    # pytest/pytest-django и транзитивные — для тестов
cp env.sample .env                     # заполнить DJANGO_SECRET_KEY и FIELD_ENCRYPTION_KEY
python manage.py migrate
python manage.py setup_categories
python manage.py setup_training_data
python manage.py createsuperuser
python manage.py runserver
```

Для тестов:

```powershell
python -m pytest -o addopts='' -q --disable-warnings
```

Рабочую локальную `db.sqlite3` не менять; проверки схемы (`makemigrations --check`) — только на временной БД (в Windows `makemigrations --check` падает из-за старой несовместимой истории миграций, это не ошибка новых миграций).

## Развёртывание Ubuntu 24.04/26.04 (профиль `web`, HTTP-пилот)

Одна команда — `deploy_worksafe.sh` (от root; реального прогона в этой сессии не было, проверено локально `bash -n` + изолированный mock-харнесс):

```bash
sudo -i
curl -fsSL https://github.com/evlx87/WorkSafeCenter/raw/main/deploy_worksafe.sh -o /tmp/deploy_worksafe.sh
bash /tmp/deploy_worksafe.sh --server-name <имя-или-IP> [--admin-username admin] [--with-test-user]
```

- Первый запуск: системные пакеты при нехватке, пользователь `wsc`, каталоги/права, git clone ветки, venv + `pip install -r requirements.txt` (без dev) + `pip check` + проверка gunicorn, `.env` production **только если отсутствует** (root:root 600; не перезаписывается; значения не печатаются), PostgreSQL (роль/БД только если отсутствуют; пароль через psql-vars, не argv; подключение с `PGPASSWORD` из env), `migrate`/`collectstatic`/`check` каждый запуск, первичные пользователи (пароли только `${PROJECT_DIR}/secrets/initial_credentials`, root:root 600; наблюдатель — только по `--with-test-user`), systemd gunicorn (User/Group wsc, WorkingDirectory APP_DIR, EnvironmentFile .env, `--bind 127.0.0.1:8000`, Restart=on-failure, daemon-reload/enable/restart с диагностикой), nginx (только собственный конфиг; `/static/` alias staticfiles/; **`/media/` не публикуется**; proxy 127.0.0.1:8000 с Host/X-Forwarded-Proto; без autoindex; `nginx -t` до reload; чужие конфиги не удаляются; конфликт listen — понятная ошибка), ufw только если уже active (80, без принудительного enable), health `curl` /accounts/login/ (200/302, не 400/404/500/502/000) + зонд `/media/` не 200 с содержимым; SHA в лог.
- Повторный запуск: git fetch origin + проверка чистоты tracked-файлов (грязно → ненулевой exit без reset/stash) + обновление **всего** репозитория до origin/<branch> (ff или reset --hard после проверки чистоты) + заново зависимости/migrate/collectstatic/check/restart systemd/nginx + health. `.env`, media, logs, secrets, staticfiles, venv вне tracked/ignored — не трогаются.
- **HTTP-пилот, не HTTPS**: `HTTPS_READY=false` по умолчанию; cookie-флаги Secure/HSTS/SSL-redirect выключены до certbot (иначе 403 CSRF на http-входе). Пароли и cookie в пилоте идут по открытому HTTP — явное ограничение. TLS/сертификаты (certbot --nginx после DNS) — вручную, не скриптом; `HTTPS_READY=true` в `.env` включает флаги одной строкой.
- Профиль `client` (клиент-сервер без веб-UI на клиенте) — отдельный трек `dev/windows-client-server`, за флагом `CLIENT_MODE`, только если 8.1 подтвердит критерий 6; в README/деплое не обещать до подтверждения.

## Management-команды

| Команда | Назначение |
|---|---|
| `create_portal_user` | Создать пользователя портала с профилем |
| `generate_keys` | Сгенерировать файл-ключ 2FA для пользователя (по непросроченному токену) |
| `migrate_tokens` | Хэшировать существующие токены |
| `import_employee_data` | Импорт сотрудников из Excel (`--dry-run`, `--scans-dir`) |
| `export_employee_template` | Экспорт шаблона Excel (маркер «с тестовыми данными») |
| `cleanup_categories` | Оставить только 4 основные категории обучения |
| `setup_training_data` | Создать стандартные программы обучения |
| `setup_categories` | Начальные категории документов |
| `load_organization_info` | Загрузить реквизиты и структуру из `.env` |
| `check_sout` | Проверить сроки СОУТ и создать уведомления |
| `generate_notifications` | Сгенерировать уведомления по срокам (идемпотентно) |

## План развития

Подробный план задач, этапов и критериев готовности — в файле [UPDATE_PLAN.md](UPDATE_PLAN.md). Открыто (и только это дальше): профиль `client` за флагом после 8.1, B.1 `install_client.ps1` (первый реальный артефакт пилота, 0 риска серверу для ярлыка), B.2 `/accounts/api/unread/` (только если B выбран и нужен toast — выбран, делаем), B.3 ролевой гейт на REST-запись (после B.2, по матрице 8.0.7), обследование 8.0 (документ без кода — следующий по 8.6 после открытых пунктов этапа 1), Redis/Celery (шаг 9 строго последним, за флагами, staging), W001, `role_required` на остальных страницах, календарь/массовые операции/генерация документов. Реальный деплой/push в этой сессии не выполнялись.