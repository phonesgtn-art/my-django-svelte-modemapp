from rest_framework.permissions import SAFE_METHODS, BasePermission


class HasCapability(BasePermission):
    """Role check driven by view attributes.

    - `read_capability`: needed for safe methods. None means any signed-in user.
    - `write_capability`: needed for all other methods. A view without it rejects writes.
    """

    message = "Your role does not allow this action."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        if request.method in SAFE_METHODS:
            capability = getattr(view, "read_capability", None)
            return capability is None or user.has_capability(capability)
        capability = getattr(view, "write_capability", None)
        return capability is not None and user.has_capability(capability)
