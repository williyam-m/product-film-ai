# Product Film AI · Product and market assessment

21 December 2026 · Code review, local verification and vendor research

## Where to compete

**Start with teams maintaining technical walkthroughs for products that change every week.**
A developer tools company may need a browser demo of its dashboard, a terminal tutorial for the
CLI and a desktop installation guide. A docs lead owns the accuracy of all three. Developers can
reproduce each workflow locally. A release manager needs to know which instructions changed,
who checked the new recording and whether the existing links still work.

The strongest sales demonstration is a second release. Publish an invoice walkthrough, change
the checkout flow, show the affected docs sections, capture the change, compare the draft with
the live version, then update the existing embed. Finish by rolling back and proving the original
link still works. This tests a recurring job that a polished first video alone cannot demonstrate.

The likely champion is a developer advocate or technical writer. A head of developer experience,
support or engineering could fund it if the team can show fewer hours spent on re-recording and
less time with inaccurate instructions. The main adoption risks are getting a realistic demo
environment running, the cost of maintaining it and trust in unattended capture. These are
hypotheses to test with teams. No customer interviews, usage dataset or revenue figures were
available for this assessment.

## What the market already offers

The comparisons below use first-party descriptions. They establish advertised capabilities.
They do not measure recording quality, uptime, adoption or relative speed.

| Alternative | Evidence and implication for Product Film AI |
| --- | --- |
| Clueso | [Clueso Agents](https://www.clueso.io/agents) connects to project systems including GitHub, Linear and Jira, records browser flows and offers updates and translation. Automated recording and keeping videos current are already competitive features. Demonstrate local control, mixed browser and terminal workflows, and exactly how human review affects a live link. |
| Supademo | [Its analytics](https://supademo.com/product-demo/supademo-analytics) cover step abandonment, replays and unique views. [Chapters](https://supademo.com/features/chapters) support branching and lead capture. Step navigation and measurement matter. A seekable video provides a simpler interaction model, and it cannot answer the same questions as an instrumented simulation. |
| Loom | [Searchable transcripts](https://support.atlassian.com/loom/docs/loom-video-transcription-and-closed-captions) and [links to a moment](https://support.atlassian.com/loom/docs/share-your-recording/) let viewers find a specific answer quickly. A support agent should be able to find an instruction and paste a time link without opening a video editor. |
| Arcade | [Collections](https://www.arcade.software/post/interactive-demos-in-sales) group examples on a page for sales follow-up. A future collection could follow a setup task across several films. Test whether docs visitors need that before investing in a sales portal. |
| Developer tooling | [browser-video-mcp](https://github.com/choyiny/browser-video-mcp) offers automated browser recording through MCP. [PR Preview](https://github.com/QwertyBit-Ventures/pr-preview) generates before and after videos for pull requests. Capture by itself has accessible substitutes. Show how a merged change leads to a reviewed tutorial customers can keep using. |

### Pricing and business model

The retrieved annual offers included [Arcade Lite](https://www.arcade.software/pricing) at
$23 per month with 450 monthly credits and [Supademo Scale](https://supademo.com/pricing) at
$38 per creator per month. [Clueso](https://www.clueso.io/pricing) advertised ten free export
minutes a month and a promotional Solo rate of $30 per month billed yearly. These are USD
snapshots with different usage units, billing terms and promotions. Recheck them before
quoting customers.

Keep the [Apache-licensed core](../LICENSE) useful for self-hosters. Test a paid service for
operating a deployment, supervised runners, backups and support. A price experiment could offer
a small team a managed pilot at $99 per workspace per month with an explicit capacity limit.
That figure is a proposed test. No billing, hosting service or customer commitment is implied.
Interview teams that decline to learn whether the blocker is price, setup, accuracy or data
handling. Track actual CPU minutes, worker idle time, storage, egress, voice costs, failed retries
and support hours per team before setting allowances. Price against verified maintenance time
saved and the cost to serve each workspace.

## System assessment and release decisions

| Area | How it works and where to look | Product consequence |
| --- | --- | --- |
| Capture | [Python agent](../agent/pfa) exposes MCP, CLI and runner entry points. Playwright and Chromium capture web and Electron interactions. A PTY supports terminal demos. A take contains footage, a poster and a manifest with narrated steps. | A reproducible demo account and seeded data matter more than prompt polish. The local review, secret checks and upload confirmation are useful checkpoints. Keep human review for sensitive screens and test the actual pixels and audio. |
| Team and recording control | [Django and DRF](../server) manage roles, tokens, brands, features, takes and versions. SQLite and inline rendering serve local use. The distributed deployment uses PostgreSQL, Temporal workers, Celery, RabbitMQ and Redis. | A single endpoint serves studio, agent and CLI. The distributed setup has more failure modes. Monitor time in queue separately from encoding time, and test recovery with real media. |
| Rendering | [The pipeline](../server/rendering/pipeline.py) resolves brand settings, voice and booth media, plans timed segments, renders frames and assembles FFmpeg outputs. Workers need shared files. | Native macOS narration failed on an unsupported audio format during the first exercise. The corrected path records AIFF before normalization. Compose now honors the setting to disable remote brand fonts. Retain a real speech test alongside silent fixtures. |
| Discovery | [The library](../web/src/pages/Films.tsx) now requests paged summaries, with transcript search, source filters, pending reviews, failures and open thread counts. A new workspace can play the example and start a recording. | Finding a phrase no longer requires knowing the film title. The legacy list remains available. Substring search can still scan many rows. Profile a real large catalog before selecting a database-specific index. |
| Review | [Studio](../web/src/pages/Studio.tsx) separates local undo history, a server-rendered draft and the live cut. The server guards the base version and publishes atomically. Comments select the referenced version. | Previously a routine render could replace a live edit. Studio now requires a publish decision. Compare text, style, duration and actions before release. Different recordings can reuse step IDs, so the comparison deliberately avoids pairing their lines. Watch footage to confirm visual changes. |
| Distribution | [Django share pages](../server/templates/films) use the published timeline for captions, guided playback, step links and the text download. A configured HTTPS action is visible to viewers. [Player events](../server/films/public.py) attach to a page load and cut. | A viewer can follow a task or jump directly to one instruction. Docs section links can follow re-recordings. A seconds-based link stays at that time and can drift. Step reach measures entry, including seeks. It cannot establish task success. |
| Maintenance | [Integrations](../server/integrations) read docs, process changes and deliver notifications and scheduled posts. GitHub events and watched paths inform re-recording decisions. Runners can refresh selected films. | A changed file is a reason to review. An unrelated refactor may leave the instructions correct. Validate stale flags with the docs owner. A refresh that finishes after disconnect now discards its result. |

See [architecture](architecture.md) for control flow and the two migrations, and
[the HTTP API](api.md) for compatibility and the statistics contract. The key separation is between the film's stable
address, a take of the real product and the version currently selected for viewers.

## How to validate the business

Use an opt-in pilot with five teams shipping weekly. Give each team the same three tasks in its
current tool and in Product Film AI. Alternate the order. Include installing a recorder, updating
an existing guide and finding an answer from a viewer's perspective. Collect elapsed and active
editing time separately. Measure failures and abandoned attempts alongside successful sessions.
The thresholds below are proposed decision criteria.

| Question | Pilot measure and decision |
| --- | --- |
| Can a new team start? | Time from a clean checkout to the first playable shared film, including setup. Aim for four of five teams to finish within 15 minutes without help. Investigate each blocked dependency or credential prompt. |
| Does it reduce maintenance? | Compare active minutes from a relevant release to an approved update against the team's current workflow. Target a 30% median reduction. Track false stale alerts and incorrect publications separately. |
| Are guides current? | Divide actionable docs sections with a current published film by all sections the docs owner marks actionable. Audit a sample every release. A high coverage rate with inaccurate walkthroughs fails the test. |
| Can viewers finish the task? | Ask someone unfamiliar with the product to complete the task using the guide. Observe success and time to the right instruction. Compare guided playback with normal playback. Use the reach chart to select steps to investigate. |
| Will teams return and pay? | Look for three of five teams independently updating a second film within four weeks and two willing to pay for a repeat pilot. Record who approves spend and why. Small pilots guide the next experiment and cannot establish market share. |

## Remaining risks and investment order

1. **Reliability and data handling.** Restrict local mode to loopback. Review the [deployment settings](self-hosting.md)
   and [security model](../SECURITY.md) before connecting real accounts. Automatic narration and font
   downloads can access external providers. Measure render failures, media volume growth, tail latency
   and restore time. Establish event retention and abuse controls before opening high-traffic pages.
2. **International use.** Run language-specific reviews of pronunciation, text shaping, right-to-left
   controls, captions and line wrapping. Try a second-language edition with a reviewer responsible for
   synchronization after every take. Current English controls and voice presets leave this work open.
3. **Team scale.** Test simultaneous reviewers and delayed runners. Tab recovery is local and can be
   lost when the tab closes. Consider shared draft ownership and approval logs if pilot teams require
   them. Benchmark large workspaces and test recovery from worker and storage loss.
4. **Distribution.** Publish a repeatable sample showing a browser flow, a CLI flow and a docs change.
   Recruit maintainers through developer documentation and release workflows. Explore collections,
   branching and downstream conversion reporting only when observed viewer tasks justify them.

## Local verification

The [development guide](development.md#local-capture-through-publication) describes the repeatable
browser exercise. The release was checked on a native macOS server and a local Compose stack with
PostgreSQL and a Temporal worker. The checks covered capture, rendering, a simulated microphone,
draft comparison, comments, publishing, playback, action clicks, stats, rollback, trash and restore.
A scripted agent completed an unattended runner job. An authenticated local exercise used an in-memory
mailbox and a fixture docs site.

A separate upgrade check seeded 233 films and 466 legacy play events before migrations 0003 and
0004 on SQLite and PostgreSQL. Both preserved the events, found the existing captions and returned
the expected third page. In that fixture, list requests for 1, 24 and 100 films each issued eight
database queries including authentication. That observation measures query count only.

External agent subscriptions, real inbox delivery, social delivery, production traffic, broad device
accessibility and market demand remain unverified. Local functional tests cannot establish global rank.
