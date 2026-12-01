from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ADMIN = "admin", "Administrator"
    STORE_KEEPER = "store_keeper", "Store keeper"
    ENGINEER = "engineer", "Engineer"
    ACCOUNTS = "accounts", "Accounts officer"
    AUDITOR = "auditor", "Read-only auditor"


# Every signed-in user can read. Capabilities below allow writing.
CAPABILITIES = {
    Role.ADMIN: frozenset(
        {
            "inventory.write", "inventory.status", "inventory.cost", "issuing.write",
            "customers.write", "users.manage", "statements.prepare", "statements.approve",
        }
    ),
    Role.STORE_KEEPER: frozenset({"inventory.write", "inventory.status", "issuing.write"}),
    Role.ENGINEER: frozenset({"customers.write", "inventory.status"}),
    Role.ACCOUNTS: frozenset({"statements.prepare", "inventory.cost"}),
    Role.AUDITOR: frozenset(),
}


class User(AbstractUser):
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.AUDITOR)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def capabilities(self):
        if self.is_superuser:
            return CAPABILITIES[Role.ADMIN]
        return CAPABILITIES.get(self.role, frozenset())

    def has_capability(self, capability):
        return capability in self.capabilities
