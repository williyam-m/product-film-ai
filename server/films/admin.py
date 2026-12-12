from django.contrib import admin

from .models import Comment, DocsSection, DocsSource, Feature, Film, Post, RecordRequest, Runner, RunnerJob, Take, Version


@admin.register(Film)
class FilmAdmin(admin.ModelAdmin):
    list_display = ("title", "public_id", "brand", "visibility", "stale", "updated_at", "deleted_at")
    search_fields = ("title", "public_id", "slug")
    list_filter = ("visibility", "stale")


@admin.register(Version)
class VersionAdmin(admin.ModelAdmin):
    list_display = ("id", "take", "number", "status", "stage", "progress", "awaiting_publish", "created_at")
    list_filter = ("status",)


admin.site.register([Take, Feature, DocsSource, DocsSection, Comment, RecordRequest, Runner, RunnerJob, Post])
