from django.shortcuts import redirect


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not hasattr(request, "user"):
            from django.contrib.auth.middleware import get_user

            get_user(request)

        login_url = "/accounts/login/"
        # Health-check доступен мониторингу и nginx без сессии и не содержит
        # данных.
        if request.path == "/healthz/":
            return self.get_response(request)

        excluded_prefixes = (
            "/admin/",
            "/static/",
            "/accounts/",
            "/organization/",
            "/reports/",
            "/documents/",
            "/incidents/",
            "/medical-checks/",
            "/assessments/",
            "/notifications/",
            "/employees/",
            "/employees",
            "/trainings/",
            "/trainings",
        )

        path = request.path

        # Любые внутренние маршруты /accounts/ кроме страницы входа требуют
        # авторизации и должны уводить на логин с сохранением next.
        if not path.startswith(
                "/accounts/login") and path.startswith("/accounts/"):
            # /accounts/api/ — REST-эндпоинты тонкого клиента: аутентификация
            # собственными средствами (токен агента у unread, role_required у
            # записи), поэтому сессия здесь не требуется. Каждый новый маршрут
            # /accounts/api/<ресурс>/ обязан иметь собственный гейт доступа.
            if path.startswith("/accounts/api/"):
                return self.get_response(request)
            if not request.user.is_authenticated:
                return redirect(f"{login_url}?next={path}")
            return self.get_response(request)

        if (
            request.user.is_authenticated
            or path == login_url
            or path.startswith(excluded_prefixes)
        ):
            return self.get_response(request)

        return redirect(f"{login_url}?next={path}")
