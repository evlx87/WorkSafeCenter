"""Корневые маршруты приложения."""
from django.contrib import admin
from django.urls import include, path

from .views import healthz, index

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('', index, name='index'),
    path('admin/', admin.site.urls),
    path('accounts/', include(('accounts.urls', 'accounts'), namespace='accounts')),
    path('employees/', include('employees.urls', namespace='employees')),
    path('trainings/', include('trainings.urls', namespace='trainings')),
    path('organization/', include('organization.urls', namespace='organization')),
    path('documents/', include('documents.urls', namespace='documents')),
    path('medical-checks/', include('medical_checks.urls', namespace='medical_checks')),
    path('incidents/', include('incidents.urls', namespace='incidents')),
    path('notifications/', include('notifications.urls', namespace='notifications')),
    path('reports/', include('reports.urls', namespace='reports')),
    path('assessments/', include('assessments.urls', namespace='assessments')),
]
