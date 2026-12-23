import os

from django import forms
from django.contrib.admin.widgets import AdminFileWidget


class SafeAdminFileWidget(AdminFileWidget):
    """Админский виджет файла без публичной ссылки (использует безопасный шаблон).

    Наследует раскладку админки (``use_fieldset``/``<p class="file-upload">``), но
    вместо ``<a href="{{ widget.value.url }}">`` выводит только имя файла (basename).
    """

    template_name = "accounts/widgets/safe_clearable_file_input.html"

    def is_initial(self, value):
        return bool(value and getattr(value, "name", None))

    def format_value(self, value):
        if self.is_initial(value):
            name = getattr(value, "name", None)
            if name:
                return os.path.basename(
                    str(name).replace("\\", "/")).rsplit("/", 1)[-1]
        return None

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        if self.is_initial(value):
            widget["initial_text"] = self.format_value(value)
        else:
            widget["initial_text"] = ""
        widget["is_initial"] = self.is_initial(value)
        widget["value"] = self.format_value(value)
        return context
