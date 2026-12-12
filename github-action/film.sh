#!/usr/bin/env bash
# product-film-ai GitHub Action: queue a film of the merged pull request, wait for it, comment its link.
#
# Reads the pull request from $GITHUB_EVENT_PATH with jq (never interpolated into the script),
# so a title or description cannot inject shell. Needs curl and jq (on every GitHub-hosted runner).
set -euo pipefail

api="${PFA_API_URL%/}"
out="${GITHUB_OUTPUT:-/dev/null}"
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"

fail() { echo "::error::$*"; exit 1; }
[ -n "$api" ] || fail "api-url is required."
[ -n "${PFA_KEY:-}" ] || fail "key is required: make one in product-film-ai (Settings > GitHub Action) and store it as a secret."
echo "::add-mask::$PFA_KEY"
command -v jq >/dev/null || fail "jq is required."

event="${GITHUB_EVENT_PATH:?GITHUB_EVENT_PATH is not set: run this in a pull_request workflow.}"
number=$(jq -r '.pull_request.number // empty' "$event")
if [ -z "$number" ]; then
  echo "::notice::Not a pull_request event: nothing to film."
  exit 0
fi
if [ "$(jq -r '.pull_request.merged // false' "$event")" != "true" ]; then
  echo "::notice::Pull request #$number is not merged: nothing to film."
  exit 0
fi

server="${GITHUB_SERVER_URL:-https://github.com}"
# The film goes to the key's brand (a GitHub Action key is made for one brand).
body=$(jq -n --slurpfile e "$event" --arg server "${server#*://}" \
  --arg runner "${PFA_RUNNER:-}" --arg agent "${PFA_AGENT:-}" '
  $e[0] as $ev | $ev.pull_request as $pr
  | {number: $pr.number, repo: ($server + "/" + $ev.repository.full_name), title: ($pr.title // ""),
     url: ($pr.html_url // ""), mergeCommit: ($pr.merge_commit_sha // ""), body: ($pr.body // ""),
     author: ($pr.user.login // "")}
  + (if $runner != "" then {runner: $runner} else {} end)
  + (if $agent != "" then {agent: $agent} else {} end)')

resp_file=$(mktemp)
trap 'rm -f "$resp_file"' EXIT

# api_call METHOD PATH [JSON]: writes the response body to $resp_file and prints the HTTP status
# (000 when the server cannot be reached). Callers run it in $(...), a subshell, so it can only
# hand back what it prints: never set variables in here.
api_call() {
  local method="$1" path="$2" data="${3:-}"
  local args=(-sS --retry 3 --retry-connrefused -o "$resp_file" -w '%{http_code}' -X "$method" "$api/api/v1/$path"
              -H "Authorization: Bearer $PFA_KEY" -H 'Accept: application/json')
  [ -z "$data" ] || args+=(-H 'Content-Type: application/json' --data "$data")
  : >"$resp_file"
  curl "${args[@]}" || true
}
ok_status() { [ "$1" -ge 200 ] && [ "$1" -lt 300 ]; }

status=$(api_call POST ci/pull-request "$body")
json=$(cat "$resp_file")
if ! ok_status "$status"; then
  msg=$(jq -r '.detail // .runner // .error // tostring' <<<"$json" 2>/dev/null || true)
  [ "$status" != "000" ] || msg="cannot reach $api"
  fail "product-film-ai refused the film ($status): ${msg:-$json}"
fi
job=$(jq -r '.job' <<<"$json")
runner=$(jq -r '.runner // ""' <<<"$json")
job_url=$(jq -r '.jobUrl // ""' <<<"$json")
echo "job=$job" >>"$out"
echo "Queued $job on $runner: $job_url"

if [ "${PFA_WAIT:-true}" != "true" ]; then
  echo "status=queued" >>"$out"
  echo "### product-film-ai: film of #$number queued on $runner ([follow it]($job_url))" >>"$summary"
  exit 0
fi

deadline=$(( $(date +%s) + ${PFA_TIMEOUT_MINUTES:-45} * 60 ))
state="queued"; step=""; share=""; studio=""; error=""
while :; do
  status=$(api_call GET "ci/jobs/$job")
  json=$(cat "$resp_file")
  if ok_status "$status"; then
    state=$(jq -r '.status' <<<"$json"); step=$(jq -r '.step // ""' <<<"$json")
    share=$(jq -r '.shareUrl // ""' <<<"$json"); studio=$(jq -r '.studioUrl // ""' <<<"$json")
    error=$(jq -r '.error // ""' <<<"$json")
    echo "[$(date -u +%H:%M:%S)] $state · $step"
    case "$state" in
      failed|skipped|cancelled) break ;;
      succeeded) [ -n "$share" ] && break ;;  # keep polling while the film renders and publishes
    esac
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "::warning::Stopped waiting after ${PFA_TIMEOUT_MINUTES:-45} minutes (job $state). Follow it at $job_url"
    break
  fi
  sleep 15
done
{ echo "status=$state"; echo "share_url=$share"; echo "studio_url=$studio"; } >>"$out"

case "$state" in
  succeeded)
    link="${share:-$studio}"
    echo "### product-film-ai: [film of #$number]($link)" >>"$summary"
    if [ "${PFA_COMMENT:-true}" = "true" ] && [ -n "${GH_TOKEN:-}" ] && [ -n "$link" ]; then
      text=$(printf '🎬 **A product film of this pull request is ready:** %s\n\nRecorded by a product-film-ai runner with its coding agent. [Edit it in the studio](%s).' "$link" "$studio")
      payload=$(jq -n --arg body "$text" '{body: $body}')
      code=$(curl -sS -o /dev/null -w '%{http_code}' -X POST \
        "${GITHUB_API_URL:-https://api.github.com}/repos/$GITHUB_REPOSITORY/issues/$number/comments" \
        -H "Authorization: Bearer $GH_TOKEN" -H 'Accept: application/vnd.github+json' --data "$payload" || true)
      [ "$code" = "201" ] || echo "::warning::Could not comment on #$number ($code): give the job 'pull-requests: write'."
    fi
    ;;
  skipped)
    echo "::notice::No film for #$number: $error"
    echo "### product-film-ai: no film for #$number ($error)" >>"$summary"
    ;;
  *)
    echo "### product-film-ai: the film of #$number did not finish ($state). [Job log]($job_url)" >>"$summary"
    if [ "$state" = "failed" ] || [ "$state" = "cancelled" ]; then
      msg="The film of #$number $state: ${error:-see $job_url}"
      if [ "${PFA_FAIL_ON_ERROR:-false}" = "true" ]; then fail "$msg"; fi
      echo "::warning::$msg"
    fi
    ;;
esac
