import logging

from django.contrib.auth import authenticate, login
from django.conf import settings
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.forms import LoginForm

logger = logging.getLogger('accounts.login')


def _csrf_failure_detail(request, form):
    """Точный текст отказа CSRF из 403-ответа (при DEBUG_LOGIN Django отдаёт его в теле).

    Возвращаем строку для [login_audit] detail= без токена/пароля: только признак (CSRF token
    missing/incorrect | Origin … is not in CSRF_TRUSTED_ORIGINS | Referer checking failed | …).
    """
    from django.middleware.csrf import get_token  # noqa: PLC0415
    # token из формы (не сам токен, а признак пустоты — не логируем значение)
    token_in_form = 'csrfmiddlewaretoken' in (request.POST or {})
    token_in_cookie = 'csrftoken' in request.COOKIES
    origin = request.META.get('HTTP_ORIGIN', '-')
    referer = request.META.get('HTTP_REFERER', '-') or '-'
    if not token_in_cookie:
        return 'csrf_cookie_missing'
    if not token_in_form:
        return 'csrf_token_field_missing'
    # Origin логируем как факт совпадения с trusted (не само значение — оно и так в origin=)
    trusted = settings.CSRF_TRUSTED_ORIGINS
    if origin != '-' and origin not in trusted:
        return f'origin_not_trusted (trusted={",".join(trusted)})'
    if referer != '-' and not referer.startswith(('http://', 'https://')):
        return 'referer_absent'
    return 'csrf_token_invalid_or_referer_mismatch'


def _login_audit(request, form, user, phase, detail=''):
    """Структурированный аудит входа (без пароля/токена в логе — только диагностика CSRF/формы).

    Поля: phase (got_POST|form_invalid|auth_failed|auth_ok|logged_in), username, http_origin,
    http_referer, host, is_secure, has_csrf_cookie, has_csrf_token_field, form_errors, auth_result,
    detail (точный текст отказа CSRF из ответа, если это 403-фаза). Пароль и файл-ключ НЕ логируем.
    """
    req = request.META or {}
    logger.info(
        '[login_audit] phase=%s user=%s origin=%s referer=%s host=%s secure=%s '
        'csrf_cookie=%s csrf_field=%s form_valid=%s auth_result=%s detail=%s',
        phase,
        (form.data.get('username') if form and hasattr(form, 'data') and form.data else ''),
        req.get('HTTP_ORIGIN', '-'),
        (req.get('HTTP_REFERER', '-') or '-')[:120],
        request.get_host(),
        request.is_secure(),
        ('yes' if 'csrftoken' in request.COOKIES else 'NO'),
        ('yes' if 'csrfmiddlewaretoken' in (request.POST or {}) else 'NO'),
        (form.is_valid() if form is not None else '-'),
        ('user' if user else 'None'),
        detail or '',
    )


def login_view(request):
    """Вход с 2FA-файлом-ключом. CSRF работает стандартно (не отключаем — @csrf_exempt дыра).
    Диагностика 403: все причины (cookie не сохранился, Origin не в CSRF_TRUSTED_ORIGINS,
    Referer не совпал, токен формы пуст) логируются [login_audit] в logs/deploy_login.log
    (уровень INFO, пишется всегда на проде — не DEBUG, чтобы не залить журнал). При DEBUG_LOGIN
    (production.py) Django отдаёт 403-тело с точным текстом (origin not trusted / token missing);
    сам вход при этом не меняем — только видимость причины в браузере и в [login_audit]."""
    if request.method == 'POST':
        form = LoginForm(request.POST, request.FILES)
        if form.is_valid():
            user = authenticate(
                request,
                username=form.cleaned_data['username'],
                password=form.cleaned_data['password'],
                auth_file=request.FILES.get('auth_file'))
            if user:
                _login_audit(request, form, user, 'auth_ok')
                login(request, user)
                _login_audit(request, form, user, 'logged_in')
                next_url = request.POST.get('next') or request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(
                        url=next_url,
                        allowed_hosts={request.get_host()},
                        require_https=request.is_secure(),):
                    return redirect(next_url)
                return redirect('index')
            else:
                _login_audit(request, form, None, 'auth_failed', 'authenticate returned None (пароль/2FA-файл)')
                form.add_error(None, "Ошибка: неверные данные или файл-ключ")
        else:
            errs = '; '.join([f'{k}: {v[0]}' for k, v in (form.errors or {}).items()])
            _login_audit(request, form, None, 'form_invalid', errs or 'form.is_valid()=False')
            if not form.is_bound or not errs:
                # Пустой POST/битая форма — CSRF-проверка в Django 5 делает это до is_valid:
                # логируем отдельный признак, чтобы отличить «форма не прошла CSRF» от «поля пустые».
                _login_audit(request, form, None, 'csrf_check_failed', _csrf_failure_detail(request, form))
    else:
        form = LoginForm()
    next_url = request.GET.get('next', '')
    response = render(request, 'accounts/login.html', {'form': form, 'next': next_url})
    # Если на GET не выставился csrf-cookie (Secure-флаг/сеть) — это видно в логе до POST:
    _login_audit(request, form, None, 'got_GET', 'GET login page rendered')
    return response
