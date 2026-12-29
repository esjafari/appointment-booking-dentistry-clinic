from django.contrib import admin

from .models import Service


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "business", "category", "duration_minutes", "price", "is_active")
    list_filter = ("is_active", "business", "category")
    search_fields = ("name", "business__name")
    raw_id_fields = ("business", "category")
