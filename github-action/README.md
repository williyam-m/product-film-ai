# product-film-ai GitHub Action

A narrated product film of every merged pull request. When a pull request is merged, the
Action asks your product-film-ai server for a film; a **runner** (any machine with a checkout
of the repo and a coding agent, running `pfa runner`) reads the change, records a throwaway
copy of the app with its own coding agent and uploads the take. The Action waits for the
film and comments its link on the pull request.

The coding agent decides what to film from the change itself. A refactor, test, CI or
infrastructure change has nothing a user can see: the agent records nothing and the job
ends as *skipped*.

## Setup

1. In product-film-ai, **Settings → GitHub Action → Make a GitHub Action key**. Add it to the
   repo as the secret `PFA_KEY` (Settings → Secrets and variables → Actions). A key can only
   queue pull-request films; it cannot read films or change anything else.
2. Start a runner on a machine with the repo checked out and Claude Code, Codex or the Copilot
   CLI installed:

   ```bash
   pfa login
   cd ~/code/your-app && pfa runner
   ```

3. Add the workflow:

   ```yaml
   # .github/workflows/product-film.yml
   name: Product film
   on:
     pull_request:
       types: [closed]
   jobs:
     film:
       if: github.event.pull_request.merged == true
       runs-on: ubuntu-latest
       permissions:
         pull-requests: write   # to comment the film's link
       steps:
         - uses: product-film-ai/product-film-ai/github-action@main
           with:
             api-url: https://films.example.com
             key: ${{ secrets.PFA_KEY }}
   ```

## Inputs

| Input | Default | |
|---|---|---|
| `api-url` | (required) | Your product-film-ai server. |
| `key` | (required) | The GitHub Action key. Films go to the brand the key was made for. |
| `runner` | one with this repo | Record on a specific runner (its `run_…` id). |
| `agent` | the runner's first | `claude`, `codex`, `copilot` or `custom`. |
| `wait` | `true` | Wait for the film and comment its link. `false` only queues it. |
| `timeout-minutes` | `45` | How long to wait. |
| `comment` | `true` | Comment the link on the pull request. |
| `fail-on-error` | `false` | Fail the workflow when the film fails. |

## Outputs

`job`, `status` (`succeeded`, `skipped`, `failed`, `cancelled`, or `queued`/`running` when the
wait timed out), `share-url`, `studio-url`.

## What leaves GitHub

The pull request's number, title, description, URL, author and merge commit. The runner
fetches the code from your own remote; nothing else is sent to product-film-ai.

The same flow works without the Action: point a GitHub **webhook** at product-film-ai
(Brand & look → GitHub webhook) and turn on *A film of every merged pull request*.
