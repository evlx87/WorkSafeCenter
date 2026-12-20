from django.shortcuts import redirect
from django.urls import reverse
from django.urls.exceptions import NoReverseMatch


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not hasattr(request, "user"):
            from django.contrib.auth.middleware import get_user

            get_user(request)
        # 1. Пытаемся определить URL страницы входа
        try:
            login_url = reverse('accounts:login')
        except NoReverseMatch:
            try:
                login_url = reverse('login')
            except NoReverseMatch:
                login_url = '/accounts/login/'

        excluded_prefixes = (
            '/admin/',
            '/static/',
            '/media/',
            '/accounts/',
            '/organization/',
            '/reports/',
            '/documents/',
            '/incidents/',
            '/medical-checks/',
            '/assessments/',
            '/notifications/',
            '/employees/',
            '/trainings/',
        )

        if not request.path.startswith('/accounts/login') and request.path.startswith('/accounts/'):
            login_url = '/accounts/login/'
            return redirect(f'{login_url}?next={request.path}')

        if (
            request.user.is_authenticated
            or request.path == login_url
            or request.path.startswith(excluded_prefixes)
        ):
            return self.get_response(request)

        if not request.path.startswith('/accounts/login') and request.path.startswith('/accounts/'):
            return redirect(f'{login_url}?next={request.path}')

        return redirect(f'{login_url}?next={request.path}')
