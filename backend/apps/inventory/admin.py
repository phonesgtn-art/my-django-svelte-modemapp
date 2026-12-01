from django.contrib import admin

from .models import Modem, StockMovement


@admin.register(Modem)
class ModemAdmin(admin.ModelAdmin):
    """Status changes go through the API so they are logged, so status is read-only here."""

    list_display = ("serial_number", "model_name", "status", "received_at")
    search_fields = ("serial_number",)
    readonly_fields = ("status",)


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "modem", "movement_type", "to_status", "performed_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
