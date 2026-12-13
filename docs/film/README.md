# product-film-ai's own product film

| File | What it is |
| --- | --- |
| [`product-film-ai.mp4`](product-film-ai.mp4) | The film: 1080p, 48 seconds, narrated, with burned-in captions, title and end cards and music |
| [`preview.gif`](preview.gif) | The silent preview GIF every film comes with (the README shows this one) |
| [`poster.jpg`](poster.jpg) | The poster frame, taken from the `payoff` beat |
| [`captions.vtt`](captions.vtt), [`chapters.vtt`](chapters.vtt) | WebVTT captions and chapters (Why, How, Studio, Launch) |

## How it was made

The film was made the way any product-film-ai film is made: a coding agent called the film tools
through the shell route (`pfa call`), which runs the same tools as the MCP server, and the server
rendered the result.

1. **A demo instance.** A throwaway copy of the server ran on a free port, with its own SQLite
   database in a temp folder, inline renders and an in-memory cache. Its data was made up: one
   workspace, a brand named product-film-ai, and an Acme Invoices film recorded with
   `scripts/scripted_agent.py` so the Films page and the studio would have something to show.
   The address bar shows `films.example.com`, never localhost.
2. **Signed in off camera.** `film_start` got a Playwright `storageState` file holding a
   session for the demo account, so no sign-in appears in the film.
3. **Seven beats.** The landing page (the headline, the agent session, the safety section),
   then the Films page and the studio (a line being edited, a comment for the agent, the Share
   tab). The agent looked at each beat's picture, cut beats with `film_discard_beat` and
   recorded them again when a line read badly or the screen wasn't right.
4. **Review and upload.** `film_review` found no secrets on screen or in the lines, the outbound
   guard blocked nothing and the repo was unchanged. The upload used the confirmation code it
   printed, and the server voiced and rendered the film in about a minute.

The script:

| Chapter | Line |
| --- | --- |
| Why | Every feature you ship deserves a launch film. Your coding agent can record it for you. |
| How | Ask Claude Code, Copilot or Cursor. It drives a demo copy of your app and writes every line. |
| How | The safety check runs first, and nothing uploads until a review scans every line and screen for secrets. |
| Studio | The film lands in your workspace, voiced, captioned and styled in your brand. |
| Studio | In the studio, your team rewrites any line, changes the voice or music, and renders a new cut. |
| Studio | Pin a comment to any moment and send it to your agent. It records a new take and replies. |
| Launch | Share the link, embed it in your docs, and plan the launch posts. All open source, on your own server. *(payoff)* |

To make a new take after the web app changes, ask your coding agent:

```text
Use product-film-ai to record a new take of the product-film-ai film: the landing page, the
Films page and the studio. Follow docs/film/README.md.
```
