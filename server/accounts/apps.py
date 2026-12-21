from django.apps import AppConfig
from django.conf import settings
from django.core.checks import Error, Tags, register


class AccountsConfig(AppConfig):
    name = "accounts"
    default_auto_field = "django.db.models.BigAutoField"


@register(Tags.security, deploy=True)
def check_local_mode(app_configs, **kwargs):
    if not settings.PFA_LOCAL_MODE:
        return []
    return [Error(
        "Local mode gives unauthenticated visitors owner access.",
        hint="Set PFA_LOCAL_MODE=false and restart the server before sharing it.",
        id="accounts.E001",
    )]
