# WorkSafeCenter

**WorkSafeCenter** — автоматизированная информационная система для управления охраной труда (ОТ) и техносферной безопасностью. Помогает оцифровать учёт сотрудников, планирование медосмотров, оценку профессиональных рисков, управление инцидентами и контроль обучения.

## 📋 Оглавление

- [Основной функционал](#основной-функционал)
- [Архитектура проекта](#архитектура-проекта)
- [Модули системы](#модули-системы)
- [Management-команды](#management-команды)
- [Безопасность и аутентификация](#безопасность-и-аутентификация)
- [Производительность и масштабирование](#производительность-и-масштабирование)
- [Технологический стек](#технологический-стек)
- [Установка и запуск](#установка-и-запуск)
- [Настройка окружения](#настройка-окружения)
- [API и URL-маршруты](#api-и-url-маршруты)
- [Тестирование](#тестирование)
- [План развития](#план-развития)

---

## Основной функционал

### 👥 Управление персоналом (employees)
- Иерархическая структура подразделений и должностей.
- Карточки сотрудников с ФИО, датами, статусами (активен, уволен, декрет, и.о. директора, специалист по ОТ и др.).
- Привязка к рабочим местам для оценки рисков.
- Шифрование email и телефона (`encrypted_model_fields`).
- Массовый импорт из Excel с режимом проверки (`--dry-run`) и поддержкой загрузки сканов.

### 🎓 Обучение и инструктажи (trainings)
- Программы обучения с категориями (ОТ, ПБ, Первая помощь, Электробезопасность).
- Журнал инструктажей (вводный, первичный, повторный, целевой).
- Автоматический контроль сроков и проверка соответствия по 4 основным категориям.
- Учёт групп по электробезопасности (Приказ № 811) с проверкой последовательности.
- Стажировки на рабочем месте для рабочих профессий.
- Загрузка сканов документов с валидацией форматов (PDF, JPG, PNG) и размера (до 10 МБ).

### 🏥 Медицинские осмотры (medical_checks)
- Учёт периодических и предварительных осмотров.
- Ручное задание даты следующего осмотра; автоматическое вычисление статусов («просрочен», «истекает», «действует»).
- Результаты осмотров хранятся в зашифрованном виде.

### ⚖️ СОУТ и Риски (assessments)
- Реестр рабочих мест с классами условий труда (1, 2, 3.1–3.4, 4).
- Автоматический расчёт даты следующей СОУТ (5 лет).
- Регистрация профессиональных рисков с уровнями (низкий, средний, высокий, критический).
- Экспорт плана СОУТ в Excel.
- Статусы: «Не проводилась», «Просрочена», «Срок подходит», «Актуальна».

### 📂 Документооборот (documents)
- Категоризированное хранилище приказов, инструкций, НПА, ЛНА, сертификатов, дипломов, протоколов.
- Контроль сроков действия документов.
- Фильтрация по названию, типу, категории, сотруднику.

### 🚨 Инциденты (incidents)
- Регистрация несчастных случаев и микротравм.
- Классификация по типу.
- Статистика по типам и частоте инцидентов.

### 🏢 Организация (organization)
- Хранение реквизитов организации (ИНН, КПП, ОГРН, адрес).
- Иерархия отделов и должностей.
- Учёт филиалов и производственных площадок.
- Назначение директора, специалиста по ОТ, членов комиссии.

### 📊 Отчёты (reports)
- Панель соответствия требованиям по обучению.
- Списки просроченных медосмотров и инструктажей.
- План-график обучения с приоритетами и фильтрами.
- Статистика инцидентов, статус СОУТ, анализ профессиональных рисков.

### 🔔 Уведомления (notifications)
- Автоматическая генерация уведомлений о приближающихся сроках (медосмотры, инструктажи, СОУТ).
- Период оповещения: 30–60 дней до истечения срока.

---
## Архитектура проекта

```
WorkSafeCenter/
├── accounts/ # Аутентификация (2FA по файлу-ключу)
│ ├── management/ # Команды: create_portal_user, generate_keys, migrate_tokens
│ ├── backends.py # CertificateAuthBackend
│ ├── middleware.py # LoginRequiredMiddleware
│ └── models.py # UserProfile, LoginAudit
├── employees/ # Сотрудники и структура
│ ├── management/ # Импорт/экспорт, настройка данных
│ ├── models.py # Employee (с шифрованием)
│ └── views.py # CRUD
├── trainings/ # Обучение, инструктажи, стажировки
│ ├── models.py # TrainingProgram, Training, Instruction и др.
│ ├── services.py # check_employee_compliance
│ ├── forms.py # Валидация групп электробезопасности
│ └── validators.py # validate_pdf_or_image
├── medical_checks/ # Медосмотры
│ └── models.py # MedicalCheck
├── assessments/ # СОУТ и риски
│ ├── models.py # Workplace, SOUTAssessment, RiskAssessment
│ └── services.py # check_sout_deadlines, экспорт Excel
├── documents/ # Документы
│ └── models.py # Document, Category
├── incidents/ # Инциденты
│ └── models.py # Incident
├── organization/ # Организация
│ ├── models.py # OrganizationSafetyInfo, Department, Position, Site
│ └── management/ # load_organization_info
├── reports/ # Отчёты и аналитика
│ ├── views.py # ComplianceDashboardView, training_plan_report
│ └── templates/
├── notifications/ # Уведомления
│ └── management/ # generate_notifications
├── config/ # Настройки Django
│ ├── settings/ # base, development, production
│ └── urls.py
└── static/ # CSS, JS, favicon
```
---
---

## Модули системы

### accounts (Аутентификация)

**Модели:**
- `UserProfile` — расширение пользователя (auth_token_hash, public_key)
- `LoginAudit` — журнал попыток входа

**Бэкенды:**
- `CertificateAuthBackend` — двухфакторная аутентификация по файлу-ключу
  - Проверяет логин/пароль
  - Читает токен из .key файла
  - Сравнивает SHA-256 хэш токена с сохранённым в БД (используется `secrets.compare_digest`)

**Middleware:**
- `LoginRequiredMiddleware` — принудительная авторизация (исключения: /admin/, /static/, /media/, /accounts/login/)

**Команды:**

| Команда| Описание | Пример |
|---------|----------|--------|
| `create_portal_user` | Создание пользователя с профилем | `python manage.py create_portal_user` |
| `generate_keys` | Генерация файла-ключа для 2FA | `python manage.py generate_keys username --force` |
| `migrate_tokens` | Хэширование существующих токенов | `python manage.py migrate_tokens` |

---

### employees (Сотрудники)

**Модель Employee** содержит все поля для кадрового учёта и ОТ (см. код).

**Команды:**

| Команда | Описание | Параметры |
|---------|----------|-----------|
| `import_employee_data` | Импорт из Excel | `file_path`, `--scans-dir`, `--dry-run` |
| `export_employee_template` | Экспорт шаблона Excel | — |
| `cleanup_categories` | Очистка категорий обучения | `--dry-run`, `--force-all`, `--reassign-training`, `--show-remaining` |
| `setup_training_data` | Создание стандартных программ | — |

**Примеры импорта:**
```bash
# Режим проверки (без сохранения)
python manage.py import_employee_data data.xlsx --dry-run

# С загрузкой сканов из папки
python manage.py import_employee_data data.xlsx --scans-dir ./scans
```

---

### trainings (Обучение)

**Модели:**
- `TrainingCategory` — Категории (SAFETY, FIRE, FIRST_AID, ELECTRICAL)
- `TrainingProgram` — Программы обучения (часы, периодичность, обязательность)
- `Training` — Записи о прохождении обучения
- `InstructionType` — Типы инструктажей
- `Instruction` — Проведённые инструктажи
- `TrainingCenter` — Учебные центры
- `Internship` — Стажировки на рабочем месте
- `ElectricalSafetyGroup` — Группы по электробезопасности (устаревает, используется поле в Training)

**Сервисы:**
- `check_employee_compliance()` — Проверяет соответствие требованиям по 4 категориям, учитывая статус сотрудника.

**Валидация:**
- `validate_pdf_or_image` — Разрешены только .pdf, .jpg, .png (макс. 10 МБ)
- Проверка последовательности групп по электробезопасности (нельзя повысить более чем на одну группу за раз, нельзя понизить).
- Проверка минимальной группы для ответственных за электрохозяйство (IV группа)

**URL-маршруты:**
```
/trainings/                                 # Список программ
/trainings/programs/create/                 # Создать программу
/trainings/employee/<pk>/training/add/      # Добавить обучение
/trainings/employee/<pk>/instruction/add/   # Добавить инструктаж
/trainings/centers/                         # Учебные центры
/trainings/internships/                     # Стажировки
```

---

### medical_checks (Медосмотры)

**Модель MedicalCheck:** содержит все поля для медосмотров (см. код).

*Свойства:*
- `is_overdue` — просрочен ли (на основе next_check_date)
- `days_to_expire` — дней до истечения

- **URL-маршруты:**
```
/medical-checks/              # Список
/medical-checks/create/       # Добавить
/medical-checks/<pk>/update/  # Редактировать
/medical-checks/<pk>/delete/  # Удалить
```

---

### assessments (СОУТ и Риски)

**Модели:**
- `Workplace` — Рабочее место
- `SOUTAssessment` — Результаты СОУТ
- `RiskAssessment` — Оценка рисков

**Классы условий труда:**
- 1 (Оптимальный)
- 2 (Допустимый)
- 3.1-3.4 (Вредный 1-4 ст.)
- 4 (Опасный)

**Уровни рисков:**
- low (Низкий)
- medium (Средний)
- high (Высокий)
- critical (Критический)

**Команды:**

| Команда | Описание |
|---------|----------|
| `check_sout` | Проверка сроков СОУТ и генерация уведомлений |

**Сервисы:**
- `check_sout_deadlines()` — Проверка сроков и создание уведомлений
- `export_sout_plan_to_excel()` — Экспорт плана в Excel

**URL-маршруты:**
```
/assessments/workplaces/                   # Реестр РМ
/assessments/workplaces/create/            # Создать РМ
/assessments/workplaces/<pk>/sout/manage/  # Управление СОУТ
/assessments/planning/                     # Планирование СОУТ
```

---

### documents (Документы)

**Модели:**
- `Category` — Категории документов (Пожарная, Электробезопасность, и т.д.)
- `Document` — Документы с контролем сроков

**Типы документов:**
- FEDERAL (НПА РФ)
- LOCAL (Локальные акты)
- INSTRUCTION (Инструкции по ОТ)
- ORDER (Приказы)
- CERTIFICATE (Сертификаты)
- DIPLOMA (Дипломы)
- PROTOCOL (Протоколы)

**Команды:**

| Команда | Описание |
|---------|----------|
| `setup_categories` | Создание начальных категорий документов |

**URL-маршруты:**
```
/documents/              # Список
/documents/upload/       # Загрузить
/documents/<pk>/delete/  # Удалить
```

---

### incidents (Инциденты)

**Модель Incident:** — типы: `ACCIDENT` (несчастный случай), `MICROTRAUMA` (микротравма).


**URL-маршруты:**
```
/incidents/              # Журнал
/incidents/create/       # Зарегистрировать
/incidents/<pk>/update/  # Редактировать
/incidents/<pk>/delete/  # Удалить
```

---

### organization (Организация)

**Модели:**

- `OrganizationSafetyInfo` — Реквизиты организации (синглтон, pk=1)
- `Department` — Отделы (с иерархией parent)
- `Position` — Должности
- `Site` — Площадки/филиалы

**Команды:**

| Команда | Описание |
|---------|----------|
| `load_organization_info` | Загрузка из .env (ORG_NAME_FULL, ORG_STRUCTURE_JSON) |

**Пример ORG_STRUCTURE_JSON:**
```json
{
  "Руководство": ["Директор", "Заместитель директора"],
  "Отдел №1": ["Руководитель отдела", "Работник"],
  "Отдел №2": ["Руководитель отдела", "Работник"]
}
```

**URL-маршруты:**
```
/organization/                    # Структура и реквизиты
/organization/safety-info/edit/   # Редактировать реквизиты
/organization/department/create/  # Добавить отдел
/organization/position/create/    # Добавить должность
/organization/site/create/        # Добавить площадку
```

---

### reports (Отчёты)

**Виды отчётов:**

| Отчёт | URL | Описание |
|-------|-----|----------|
| Главная отчётов | `/reports/` | Индекс всех отчётов |
| Просроченные инструктажи | `/reports/overdue-trainings/` | Сотрудники с просрочкой |
| Просроченные медосмотры | `/reports/overdue-medical-checks/` | Сотрудники с просрочкой |
| Статистика инцидентов | `/reports/incident-statistics/` | По типам инцидентов |
| План-график обучения | `/reports/training-plan/` | С фильтрами и приоритетами |
| СОУТ отчёт | `/reports/sout/` | Статус по рабочим местам |
| Документы | `/reports/documents/` | Реестр документов |
| Риски | `/reports/risks/` | Профессиональные риски |
| Панель соответствия | `/reports/compliance/` | % соответствия требованиям |
| Отчёт сотрудника | `/reports/compliance/employee/<pk>/` | Детальный отчёт |

**Панель соответствия:** показывает: общее число сотрудников, соответствующих, с нарушениями, с предупреждениями, процент соответствия.

**План-график обучения:** позволяет фильтровать по категории, программе и горизонту планирования (3/6/12 мес). Приоритеты: 1 (просрочено), 2 (истекает через месяц), 3–5 (плановое).

---

### notifications (Уведомления)

**Модель Notification:** — типы: MEDICAL, TRAINING.

**Команды:**

| Команда | Описание                                                                               |
|---------|----------------------------------------------------------------------------------------|
| `generate_notifications` | генерация уведомлений за 30 дней для медосмотров и инструктажей, за 60 дней для СОУТ.  |

---

## Management-команды (Полный список)

### 🔐 Безопасность и пользователи (accounts)

| Команда | Описание | Пример                                |
|---------|---------|---------------------------------------|
| `create_portal_user` | Создание пользователя с профилем | `python manage.py create_portal_user` |
| `generate_keys` | Генерация файла-ключа для 2FA | `python manage.py generate_keys ivanov --force` |
| `migrate_tokens` | Хэширование существующих токенов | `python manage.py migrate_tokens` |

### 📥 Импорт и экспорт данных (employees)

| Команда | Описание | Пример                                |
|---------|---------|---------------------------------------|
| `import_employee_data` | Импорт из Excel (только из шаблона) | `python manage.py import_employee_data data.xlsx --scans-dir ./scans --dry-run` |
| `export_employee_template` | Создание Excel-шаблона для заполнения | `python manage.py export_employee_template` |
| `cleanup_categories` | Очистка категорий обучения (оставляет только 4 основных) | `python manage.py cleanup_categories --dry-run --show-remaining` |
| `setup_training_data` | Создание стандартных программ обучения | `python manage.py setup_training_data` |

### 📋 Документы и организация

| Команда | Описание | Пример                                |
|---------|---------|---------------------------------------|
| `setup_categories` | Создание начальных категорий документов | `python manage.py setup_categories` |
| `load_organization_info` | Загрузка реквизитов и структуры из .env | `python manage.py load_organization_info` |

### 🔍 Проверки и уведомления

| Команда | Описание | Пример                                |
|---------|---------|---------------------------------------|
| `check_sout` | Проверка сроков СОУТ, создание уведомлений | `python manage.py check_sout` |
| `generate_notifications` | Генерация уведомлений о приближающихся сроках | `python manage.py generate_notifications` |

Рекомендация: Настройте ежедневный запуск generate_notifications и check_sout через cron, например:
```bash
0 2 * * * /path/to/venv/bin/python /path/to/manage.py generate_notifications
0 3 * * * /path/to/venv/bin/python /path/to/manage.py check_sout
```

## Безопасность и аутентификация

### 🔐 Двухфакторная аутентификация

- Пользователь вводит логин, пароль и загружает файл-ключ (.key).
- Система читает токен, вычисляет SHA-256 и сравнивает с хэшем в БД.
- Файлы ключей генерируются командой generate_keys или через админку.

### 🛡 Защита данных

- Шифрование чувствительных полей (Employee.email, Employee.phone, MedicalCheck.result) с использованием django-encrypted-model-fields.
- Настройка FIELD_ENCRYPTION_KEY обязательна.

### 🧪 Валидация загружаемых файлов
- Для обучения, стажировок и инструктажей применяется валидатор `validate_pdf_or_image`, который проверяет:
  - Расширение файла (только .pdf, .jpg, .png).
  - Размер (не более 10 МБ).
  - Магическое число (для PDF проверяется заголовок %PDF).
- Для документов (Document) валидация пока не реализована — планируется добавить.

### 🛡 Защита от несанкционированного доступа
- `LoginRequiredMiddleware` принудительно перенаправляет неавторизованных пользователей на страницу входа.
- В production рекомендуется использовать HTTPS с настройками `SECURE_SSL_REDIRECT`, `CSRF_COOKIE_SECURE` и `SESSION_COOKIE_SECURE` (уже заданы в `settings/production.py`).

## Производительность и масштабирование
### Оптимизация запросов
- В ряде мест используются `select_related` и `prefetch_related` для уменьшения количества SQL-запросов.
- Добавлены индексы на часто фильтруемые поля (например, в `Employee`, `Training`, `Instruction`).

### Планируемые улучшения
- Кэширование — для главной страницы и отчётов планируется использовать Redis.
- Фоновые задачи — генерация уведомлений и проверка СОУТ будут вынесены в Celery для асинхронного выполнения.
- Пагинация — все списки (сотрудники, инциденты, обучение) планируется дополнить пагинацией для работы с большими объёмами данных.

## Технологический стек

| Компонент             | Технология                                        |
|-----------------------|---------------------------------------------------|
| Backend               | Python 3.10+                                      |
| Framework             | Django 4.2+ / 5.x                                 |
| Database              | PostgreSQL 13+                                    |
| ORM                   | Django ORM                                        |
| Шифрование            | django-encrypted-model-fields                     |
| Excel                 | openpyxl                                          |
| Работа с датами       | python-dateutil                                   |
| Переменные окружения  | python-dotenv                                     |
| Frontend              | Django Templates, CSS (Design Tokens), Vanilla JS |

---

## Установка и запуск

### Шаг 1. Клонирование и окружение
```bash
git clone https://github.com/your-repo/worksafe-center.git
cd worksafe-center
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Шаг 2. Настройка .env
```bash
cp env.sample .env
```
Заполните переменные (см. раздел «Настройка окружения»).

### Шаг 3. Инициализация БД
```bash
python manage.py migrate
python manage.py load_organization_info
python manage.py setup_categories
python manage.py setup_training_data
```

### Шаг 4. Создание пользователей
```bash
# Суперпользователь (админка)
python manage.py createsuperuser

# Пользователь портала
python manage.py create_portal_user

# Генерация ключа для пользователя
python manage.py generate_keys <username>
```
### Шаг 5. Настройка периодических задач (cron)
Рекомендуется добавить в crontab:

```bash
# Ежедневно в 2:00
0 2 * * * /path/to/venv/bin/python /path/to/manage.py generate_notifications
0 3 * * * /path/to/venv/bin/python /path/to/manage.py check_sout
```

### Шаг 6. Запуск
```bash
# Разработка
python manage.py runserver

# Продакшн (gunicorn)
gunicorn config.wsgi:application --bind 0.0.0.0:8000
```
Для продакшена также настройте веб-сервер (Nginx/Apache) для проксирования HTTPS и статики.

## Настройка окружения
Обязательные переменные в .env:
```dotenv
# Django
DJANGO_SECRET_KEY='ваш_секретный_ключ'
DJANGO_ENV=development   # или production
ALLOWED_HOSTS=127.0.0.1,localhost

# База данных
DB_NAME=worksafe_db
DB_USER=postgres
DB_PASSWORD=ваш_пароль
DB_HOST=localhost
DB_PORT=5432

# Шифрование (обязательно! 32 символа)
FIELD_ENCRYPTION_KEY='ваш_32-символьный_ключ_для_шифрования'

# Организация
ORG_NAME_FULL="ООО «Пример»"
ORG_INN="0000000000"
ORG_KPP="000000000"
ORG_OGRN="0000000000000"
ORG_ADDRESS_LEGAL="000000, город, улица, д. 1"
ORG_CONTACT_PHONE="+7 (000) 000-00-00"
ORG_STRUCTURE_JSON='{"Руководство": ["Директор"], "Отдел": ["Работник"]}'
```
Для продакшена добавьте также настройки логирования (см. config/settings/production.py).

---

## API и URL-маршруты

### Основные маршруты

| Префикс            | Модуль         | Описание        |
|--------------------|----------------|-----------------|
| `/`                | config         | Главная панель  |
| `/admin/`          | Django Admin   | Админ-панель    |
| `/accounts/`       | accounts       | Аутентификация  |
| `/employees/`      | employees      | Сотрудники      |
| `/trainings/`      | trainings      | Обучение        |
| `/medical-checks/` | medical_checks | Медосмотры      |
| `/incidents/`      | incidents      | Инциденты       |
| `/documents/`      | documents      | Документы       |
| `/organization/`   | organization   | Организация     |
| `/assessments/`    | assessments    | СОУТ и риски    |
| `/reports/`        | reports        | Отчёты          |
| `/notifications/`  | notifications  | Уведомления     |

### Примеры детальных маршрутов:

```
/employees/<pk>/                             # Карточка сотрудника
/trainings/employee/<pk>/training/add/       # Добавить обучение
/reports/compliance/                         # Панель соответствия
/reports/training-plan/?category=SAFETY      # Фильтр по категории
```

---

## Тестирование
В настоящее время тесты находятся в стадии разработки. Планируется покрытие:
- Моделей (методы, свойства, валидация).
- Форм (кастомная валидация).
- Представлений (доступ, контекст, редиректы).
- Management-команд (импорт, генерация ключей).
- Сервисных функций (check_employee_compliance и др.).

Для запуска существующих тестов (если появятся):
```bash
python manage.py test
```

## План развития (Roadmap)

### 🎯 Ближайшие задачи
- [ ] **Дашборд аналитики** — визуализация статистики (Chart.js).
- [ ] **Ролевая модель** — права доступа (Специалист ОТ, Инженер, Наблюдатель).
- [ ] **Валидация файлов для всех моделей** (включая Document).

### 📋 В разработке
- [ ] **Календарь событий**: Визуальное отображение сроков
- [ ] **Массовые операции**: Проведение инструктажей для групп
- [ ] **Генерация документов**: Приказы и распоряжения из шаблонов

### 🔮 Долгосрочные цели
- [ ] **Машинное обучение**: Предсказание рисков травматизма