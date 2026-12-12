from django.contrib import admin

from .models import ApiToken, Brand, Membership, Workspace


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    list_display = ("prefix", "user", "kind", "brand", "created_at", "last_used_at", "revoked_at")
    exclude = ("key_hash",)


admin.site.register([Workspace, Membership, Brand])
