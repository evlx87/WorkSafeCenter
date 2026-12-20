# WorkSafeCenter

**WorkSafeCenter** — автоматизированная информационная система управления охраной труда и техносферной безопасностью. Ведёт учёт сотрудников, медосмотров, обучения и инструктажей, СОУТ, профессиональных рисков, инцидентов, документов и уведомлений.

Проект находится в активной разработке: основная модель данных и CRUD-представления работают, тестовый пакет переведён на SQLite `:memory:` и проходит в полном составе (36 тестов — 36 passed).

## Текущее состояние

- Приложение: Django 5.x, Python 3.15, PostgreSQL в production, SQLite в тестах.
- Модули: `accounts`, `employees`, `organization`, `trainings`, `assessments`, `documents`, `incidents`, `medical_checks`, `notifications`, `reports`.
- Аутентификация: логин/пароль + файл-ключ (2FA), `LoginRequiredMiddleware` с белым списком URL-префиксов.
- Шифрование чувствительных полей через `django-encrypted-model-fields` (`FIELD_ENCRYPTION_KEY` обязателен).
- Тесты запускаются через pytest; корневой `conftest.py` принудительно переключает базу на SQLite `:memory:` и блокирует попытку создать Postgres-тестовую БД.

## Структура репозитория

```
WorkSafeCenter/
├── accounts/            # Пользователи, 2FA, middleware принудительного входа
├── employees/           # Сотрудники, импорт из Excel, шифруемые email/телефон
├── organization/        # Реквизиты, отделы, должности, площадки
├── trainings/           # Программы, обучение, инструктажи, стажировки, группы электробезопасности
├── assessments/         # Рабочие места, СОУТ, оценка рисков
├── documents/           # Документы и категории, контроль сроков действия
├── incidents/           # Несчастные случаи и микротравмы
├── medical_checks/      # Медосмотры, статусы «просрочен / истекает / действует»
├── notifications/       # Генерация уведомлений по срокам
├── reports/             # Панели соответствия, план-графики, статистика
├── config/settings/     # base / development / production
├── conftest.py          # Тестовая маршрутизация: SQLite в памяти, патч имени Postgres-БД
├── pytest.ini           # Настройки pytest и django-find-project
└── UPDATE_PLAN.md       # План развития проекта
```

## Быстрый старт

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp env.sample .env                # заполнить DJANGO_SECRET_KEY и FIELD_ENCRYPTION_KEY
python manage.py migrate
python manage.py setup_categories
python manage.py setup_training_data
python manage.py createsuperuser
python manage.py runserver
```

Для тестов:

```bash
python -m pytest -q
```

## Management-команды

| Команда | Назначение |
|---|---|
| `create_portal_user` | Создать пользователя портала с профилем |
| `generate_keys` | Сгенерировать файл-ключ 2FA для пользователя |
| `migrate_tokens` | Хэшировать существующие токены |
| `import_employee_data` | Импорт сотрудников из Excel (`--dry-run`, `--scans-dir`) |
| `export_employee_template` | Экспорт шаблона Excel |
| `cleanup_categories` | Оставить только 4 основные категории обучения |
| `setup_training_data` | Создать стандартные программы обучения |
| `setup_categories` | Начальные категории документов |
| `load_organization_info` | Загрузить реквизиты и структуру из `.env` |
| `check_sout` | Проверить сроки СОУТ и создать уведомления |
| `generate_notifications` | Сгенерировать уведомления по срокам |

## План развития

Подробный план задач, этапов и критериев готовности — в файле [UPDATE_PLAN.md](UPDATE_PLAN.md).
