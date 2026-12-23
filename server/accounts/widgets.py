import os

from django import forms


class SafeClearableFileInput(forms.ClearableFileInput):
    """Виджет файла без публичной ссылки: имя файла (basename), чекбокс очистки, input.

    Наличие определяется по ``FieldFile.name`` (не по ``url`` — MEDIA_URL может быть
    пустым). Никакого ``<a href=...url>`` в выводе нет; переданное пользователем имя
    не подставляется в разметку как путь.
    """

    template_name = "accounts/widgets/safe_clearable_file_input.html"

    def is_initial(self, value):
        return bool(value and getattr(value, "name", None))

    def format_value(self, value):
        # Не возвращаем объект файла (его str даёт полный путь/URL) — только
        # имя.
        if self.is_initial(value):
            name = getattr(value, "name", None)
            if name:
                return os.path.basename(
                    str(name).replace("\\", "/")).rsplit("/", 1)[-1]
        return None

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        # Имя файла без каталогов — в initial_text шаблона подставлять
        # безопасно.
        if self.is_initial(value):
            widget["initial_text"] = self.format_value(value)
        else:
            widget["initial_text"] = ""
        widget["is_initial"] = self.is_initial(value)
        widget["value"] = self.format_value(value)
        return context
