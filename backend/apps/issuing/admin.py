from django.contrib import admin

from .models import Issue


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    """Issues are changed through the API so every change is logged. The admin is read-only."""

    list_display = ("id", "modem", "customer", "issue_type", "issued_at", "returned_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
