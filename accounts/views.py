from django.contrib.auth import authenticate, login
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.forms import LoginForm


def login_view(request):
    """Вход с 2FA-файлом-ключом. CSRF работает стандартно: форма отдаёт {% csrf_token %},
    браузер возвращает токен в POST. 403 CSRF у клиента после смены пароля — НЕ «токен неверный»,
    а cookie-флаги: production.py ставил CSRF_COOKIE_SECURE=True и SESSION_COOKIE_SECURE=True,
    а до certbot nginx на 80 отдаёт request.scheme=http → браузер НЕ сохраняет Secure-cookie
    с http-страницы → csrftoken отсутствует в POST → 403 'Ошибка проверки CSRF'. Фикс —
    CSRF_COOKIE_SECURE/SESSION_COOKIE_SECURE за флагом HTTPS_READY в production.py (по умолчанию
    False до реального HTTPS), НЕ @csrf_exempt (отключение CSRF — дыра, не используем)."""
    if request.method == 'POST':
        form = LoginForm(request.POST, request.FILES)
        if form.is_valid():
            user = authenticate(
                request,
                username=form.cleaned_data['username'],
                password=form.cleaned_data['password'],
                auth_file=request.FILES.get('auth_file'))
            if user:
                login(request, user)
                next_url = request.POST.get('next') or request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(
                        url=next_url,
                        allowed_hosts={request.get_host()},
                        require_https=request.is_secure(),):
                    return redirect(next_url)
                return redirect('index')
            else:
                form.add_error(None, "Ошибка: неверные данные или файл-ключ")
    else:
        form = LoginForm()
    next_url = request.GET.get('next', '')
    return render(request, 'accounts/login.html', {'form': form, 'next': next_url})
