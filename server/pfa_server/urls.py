from django.contrib import admin
from django.urls import include, path, re_path

from accounts import views as acc
from films import courses, editions, path_guides, paths, public
from films import views as fv
from integrations.views import github_webhook

from . import errors, site

handler500 = "pfa_server.errors.server_error"

api = [
    # health & agents
    path("health", site.health),
    path("agent/sign-up", acc.agent_sign_up),
    path("agent/sign-up/<str:public_id>", acc.agent_sign_up_status),
    path("agent/verify", acc.agent_verify),
    path("agent/approve", acc.agent_approve),
    path("agent/context", fv.agent_context),
    path("agent/status", fv.agent_status),
    path("device/start", acc.device_start),
    path("device/poll", acc.device_poll),
    path("device/approve", acc.device_approve),
    # web sign-in
    path("auth/csrf", acc.csrf),
    path("auth/login", acc.login_request),
    path("auth/verify", acc.login_verify),
    path("auth/logout", acc.logout_view),
    path("me", acc.me),
    path("tokens", acc.tokens),
    path("tokens/<int:pk>", acc.token_revoke),
    path("brands", acc.brands),
    path("brands/<int:pk>", acc.brand_detail),
    path("brands/<int:pk>/read", acc.brand_read),
    path("members", acc.members),
    path("members/<int:pk>", acc.member_detail),
    # features & docs
    path("features", fv.features),
    path("features/<str:feature_id>", fv.feature_detail),
    path("docs/sources", fv.docs_sources),
    path("docs/sources/<str:source_id>", fv.docs_source_action),
    path("docs/sections", fv.docs_sections),
    path("docs/sections/<str:section_id>", fv.docs_section_detail),
    path("docs/todo", fv.docs_todo),
    path("docs/embeds", fv.docs_embeds),
    # films
    path("takes", fv.take_upload),
    path("films", fv.films),
    path("paths", paths.index),
    path("paths/<str:path_id>", paths.detail),
    path("paths/<str:path_id>/check", paths.check),
    path("paths/<str:path_id>/course.zip", courses.download),
    path("films/<str:film_id>", fv.film_detail),
    path("films/<str:film_id>/restore", fv.film_restore),
    path("films/<str:film_id>/plan", fv.film_plan),
    path("films/<str:film_id>/versions", fv.versions),
    path("films/<str:film_id>/versions/<int:version_id>/publish", fv.version_publish),
    path("films/<str:film_id>/share", fv.film_share),
    path("films/<str:film_id>/stats", fv.film_stats),
    path("films/<str:film_id>/changes", fv.film_changes),
    path("films/<str:film_id>/still-accurate", fv.film_still_accurate),
    path("films/<str:film_id>/comments", fv.comments),
    path("films/<str:film_id>/comments/watch", fv.comments_watch),
    path("films/<str:film_id>/comments/<str:comment_id>", fv.comment_action),
    path("films/<str:film_id>/booth", fv.booth),
    path("versions/<int:version_id>", fv.version_detail),
    path("versions/<int:version_id>/guide.zip", editions.download),
    path("versions/<int:version_id>/social.vtt", editions.social_subtitles),
    path("versions/<int:version_id>/social.srt", editions.social_subtitles, {"srt": True}),
    path("versions/<int:version_id>/impact", editions.publication_impact),
    path("versions/<int:version_id>/languages", editions.index),
    path("versions/<int:version_id>/languages/<str:code>", editions.translation),
    path("versions/<int:version_id>/languages/<str:code>/<str:dub_id>.mp4", editions.preview_dub),
    # prompts, runners, posts
    path("record/direction", fv.direction_options),
    path("record/prompt", fv.record_prompt),
    path("record/requests", fv.record_requests),
    path("runners", fv.runners),
    path("runners/<str:runner_id>", fv.runner_detail),
    path("runners/<str:runner_id>/heartbeat", fv.runner_heartbeat),
    path("runner-jobs", fv.runner_jobs),
    path("runner-jobs/<str:job_id>", fv.runner_job_detail),
    # GitHub Action: a film of every merged pull request
    path("ci/keys", fv.ci_keys),
    path("ci/pull-request", fv.ci_pull_request),
    path("ci/jobs/<str:job_id>", fv.ci_job),
    path("posts/postable", fv.postable),
    path("posts", fv.posts),
    path("posts/<str:post_id>", fv.post_detail),
    # integrations
    path("integrations/github/<int:brand_id>", github_webhook),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api)),
    path("example/<path:name>", site.example),
    path("learn/<str:path_id>", paths.page),
    path("learn/<str:path_id>/embed", paths.embed),
    path("learn/<str:path_id>/guide.md", path_guides.guide, {"markdown": True}),
    path("learn/<str:path_id>/guide.json", path_guides.guide),
    path("f/<str:slug>", public.share_page, name="share"),
    path("f/<str:slug>/event", public.event),
    path("f/<str:slug>/guide", public.guide),
    path("f/<str:slug>/tour/<int:version_id>/<int:number>.jpg", public.guide_image, {"tour": True}),
    path("f/<str:slug>/steps/<int:version_id>/<int:number>.jpg", public.guide_image),
    path("f/<str:slug>/dub/<str:code>/<str:dub_id>.mp4", public.dub_asset),
    path("f/<str:slug>/<str:name>", public.film_asset),
    path("embed.js", public.embed_js),
    path("embed/placements", public.embed_placements),
    path("embed/<str:slug>", public.embed_page, name="embed"),
    path("oembed", public.oembed),
    path("api/oembed", public.oembed),
    re_path(r"^api/", errors.api_not_found),  # after every API route: unknown API paths get a JSON 404
    path("unfurl", public.unfurl),
    re_path(r"^media/(?P<path>.+)$", public.media),
    path("skill.md", site.skill_md),
    path("llms.txt", site.llms_txt),
    path("install.sh", site.install_sh),
    path("dist/<str:name>", site.agent_wheel),
    re_path(r"^(?!api/|admin/|static/|media/|dist/).*$", site.spa),
]
