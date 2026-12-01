from django.contrib import admin

from .models import StockStatement


@admin.register(StockStatement)
class StockStatementAdmin(admin.ModelAdmin):
    """Statements are prepared and approved through the app, so the admin is read-only."""

    list_display = ("label", "period_type", "state", "prepared_by", "approved_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
