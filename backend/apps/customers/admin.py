from django.contrib import admin

from .models import Customer, DslService, Office, PhoneNumber

admin.site.register([Office, Customer, DslService, PhoneNumber])
