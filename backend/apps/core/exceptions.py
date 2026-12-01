from django.db.models import ProtectedError
from rest_framework.response import Response
from rest_framework.views import exception_handler


class DomainError(Exception):
    """A business-rule violation. The API reports it as HTTP 400."""

    def __init__(self, message, field=None):
        super().__init__(message)
        self.message = message
        self.field = field


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        body = {exc.field: [exc.message]} if exc.field else {"detail": exc.message}
        return Response(body, status=400)
    if isinstance(exc, ProtectedError):
        return Response(
            {"detail": "This record cannot be deleted because other records refer to it."},
            status=409,
        )
    return exception_handler(exc, context)
