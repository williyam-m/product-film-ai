from __future__ import annotations

from rest_framework import serializers

from .models import ApiToken, Brand, Membership, Workspace, default_style

HEX = r"^#[0-9a-fA-F]{6}$"
FONT_NAME = r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}$"


class BrandSerializer(serializers.ModelSerializer):
    logo_url = serializers.SerializerMethodField()
    look = serializers.SerializerMethodField()
    style = serializers.JSONField(required=False)
    locked = serializers.JSONField(required=False)

    class Meta:
        model = Brand
        fields = [
            "id", "name", "website", "logo_url", "colors", "fonts", "locked", "learned_look", "look", "style", "badge",
            "repo_remotes", "notify_webhook_url", "post_webhook_url", "auto_refresh", "auto_refresh_publish", "pr_films",
            "embed_key", "read_status", "read_error", "created_at",
        ]
        read_only_fields = ["id", "logo_url", "learned_look", "look", "embed_key", "read_status", "read_error", "created_at"]

    def get_logo_url(self, obj: Brand) -> str | None:
        return obj.logo.url if obj.logo else None

    def validate_colors(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("colors must be an object.")
        import re

        for k, v in value.items():
            if k not in ("primary", "accent", "background", "text") or not re.match(HEX, str(v)):
                raise serializers.ValidationError(f"colors.{k} must be one of primary/accent/background/text as #rrggbb.")
        return value

    def validate_style(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("style must be an object.")
        allowed = set(default_style())
        unknown = set(value) - allowed
        if unknown:
            raise serializers.ValidationError(f"Unknown style keys: {', '.join(sorted(unknown))}")
        from rest_framework.exceptions import ValidationError as DRFValidationError

        from films.services import validate_style_values

        try:
            validate_style_values(value)
        except DRFValidationError as exc:
            raise serializers.ValidationError(exc.detail.get("style") if isinstance(exc.detail, dict) else exc.detail)
        return value

    def validate_fonts(self, value):
        import re

        if not isinstance(value, dict):
            raise serializers.ValidationError("fonts must be an object.")
        for k, v in value.items():
            if k not in ("heading", "body") or not isinstance(v, str) or not re.match(FONT_NAME, v.strip()):
                raise serializers.ValidationError(f"fonts.{k} must be heading or body, a font family name such as \"DM Sans\".")
        return {k: v.strip() for k, v in value.items()}

    def validate_locked(self, value):
        from rendering.brand_look import LOCKABLE

        if not isinstance(value, list) or not all(isinstance(v, str) and v in LOCKABLE for v in value):
            raise serializers.ValidationError(f"locked is a list of: {', '.join(LOCKABLE)}.")
        return sorted(set(value))

    def get_look(self, obj: Brand) -> dict:
        return obj.resolved_look()

    def validate_repo_remotes(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise serializers.ValidationError("repo_remotes must be a list of strings.")
        return value[:20]


class WorkspaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Workspace
        fields = ["id", "name", "created_at"]


class MembershipSerializer(serializers.ModelSerializer):
    user = serializers.IntegerField(source="user_id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    name = serializers.CharField(source="user.first_name", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "user", "email", "name", "role"]


class TokenSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True, default=None)

    class Meta:
        model = ApiToken
        fields = ["id", "name", "kind", "client", "prefix", "brand", "brand_name", "created_at", "last_used_at", "expires_at", "revoked_at"]
