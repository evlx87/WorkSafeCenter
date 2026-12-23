import os
from dotenv import load_dotenv

# Явный файл окружения (например, /etc/worksafecenter/worksafecenter.env)
# нужен production-сервису; без него сохраняется прежний поиск .env.
_env_file = os.getenv('DJANGO_ENV_FILE')
if _env_file:
    load_dotenv(dotenv_path=_env_file)
else:
    load_dotenv()

environment = os.getenv('DJANGO_ENV', 'development')

if environment == 'production':
    from .production import *  # noqa: F403
else:
    from .development import *  # noqa: F403
