# Publish a learning path

A learning path puts several walkthroughs behind one link. A customer setting up invoicing
can follow the whole sequence or search for “payment link” and jump straight to that step.
Each lesson follows the film's current published version.

![An Acme Invoices tour inside the learning path viewer](screens/learning-path.jpg)

## Create and review

1. Open **Learning paths → New path**. Give it a specific outcome, such as “Get paid with
   Acme Invoices”. The introduction can explain what someone should have ready.
2. Search the brand's published films by title or script. Add up to 24 distinct films and
   use the up and down controls to order them. Private, trashed and unpublished films are
   excluded. Review unlisted films carefully because sharing the path shares their links too.
3. Select **Save draft**. Drafts are visible to the workspace. The live path stays unchanged.
   Unsaved edits can survive a reload in the same tab when browser storage is available.
4. **Release check** inspects the saved draft or the live list. Select a language to check
   for missing translations on the current cuts. Open an affected film in Studio or copy a
   review prompt for your coding agent. Recheck after making changes.
5. Select **Publish path** and confirm. Choose **Open path**, **Copy link** or **Copy embed**.
   A language with full coverage also gets a language link in the release check.

![Path editor showing a missing Spanish translation](screens/path-editor.jpg)

Owners and editors can save, restore the published selection, publish, withdraw and delete
a path. Viewers can read the workspace copy. If two editors or agents save the same revision,
the second receives a conflict. Copy your edits, reload the saved path and merge the changes.

## What the viewer sees

- The viewer can watch, take an available interactive tour or open the illustrated guide.
  Search matches titles, chapter headings and the visible text of timed steps. Selecting a
  matching step opens the film at that time. **Copy lesson link** preserves the selected
  lesson, format, language and current video time. The timestamp is absolute and may refer
  to a different moment after a new cut.
- The language menu combines published translations across the path. Lessons without the
  selected translation fall back to their original text and carry an **Original** label.
  Lessons with a [released voice](publishing.md#dub-a-film) in that language play it automatically.
  The path title and introduction remain as authored.
- Finishing a video or tour, or using **Mark complete**, checks off the lesson. The viewer
  remembers the last lesson, each video's position and completed version IDs in local browser storage.
  Publishing a different cut clears completion for that lesson on the next load. **Reset**
  clears the path's progress. Storage may be unavailable or partitioned inside another site.
- **Path activity** counts player loads, plays, video finishes, tours, tour finishes and
  action clicks across all versions and previous lessons. Opening another format reloads
  the player. These are event counts. Manual completion, searches and saved positions
  stay in the browser. The same plays also count in each film's Studio stats.

**Live lesson completion** breaks the activity down by each current cut in teaching order.
Switch between **Video** and **Tour**. For example, three finishes from twelve starts
shows 25%. Repeat visits count separately. Use the figures to find steps worth reviewing.
They cannot tell you how many people learned a skill.
Use `pfa paths show "$PATH_ID" --json` to read the same counts in `activity`.

![Tour completion per lesson and a ready course export](screens/path-activity.jpg)

To distribute a fixed copy with videos, guides and practice, [export a course](courses.md).
Offline viewing and LMS activity are separate from these counters.

## Give a path to an AI assistant

Choose **Copy for AI** on a published path, in the editor or in the path list. Pick all
lessons or one lesson and choose a language. Review the Markdown preview before sharing.

- **Copy guide** copies the text and timed links to your clipboard. Paste it into your
  assistant if it cannot reach the server, for example when the server runs on localhost.
- **Copy Markdown link** and **Copy JSON link** follow the latest published content.
  Anyone with either link can access the entire path, even when you select one lesson.
  A selection filters the response. It provides no access restriction.

Copying sends nothing to an AI service. Withdrawing a path disables its guide links.
Text already pasted elsewhere and individual film links can remain available.
Guide requests do not count as playback. Following a link into the player can count.

Try asking “How do I prepare an invoice for review? Cite the step where I should stop.
Leave the invoice unsent.” A path provides reference material. An assistant still needs
its own access to the product and your permission to act.

### Add task notes

In the editor, expand **Task notes for AI** to explain prerequisites, required inputs,
decisions, side effects and how to verify success. For example, describe when to choose
**Save draft** and what the invoice list shows afterward. Use field names and examples
that are safe to share. Each optional field accepts up to 600 characters.

Save a draft, review the notes alongside the lessons, then publish. Notes stay in the
language you write them in. A new published cut or an unavailable lesson hides the notes
from the AI guide. Review the current sequence and publish again to update them. Restoring
the exact reviewed sequence also restores its notes. The offline course omits task notes.

### Read from a terminal or agent

Use the path ID from the shared link on your configured server. No workspace login is
needed to read a published guide.

```bash
pfa paths read "$PATH_ID" --outline --json
pfa paths read "$PATH_ID" --search "payment link"
pfa paths read "$PATH_ID" --film "$LESSON_SLUG" --lang es --json
```

With MCP, call `film_read_path` with `pathId`. Set `outline=true` to get lesson slugs,
`query` to search or `film` to read one lesson. The tool returns an outline for long
results so you can request individual lessons. Check warnings before relying on a
step and cite its `url`. See the [guide API](api.md#published-path-guides).

## Access and withdrawal

The published path is unlisted. Anyone with its link can open or embed it. A film that
becomes private, is removed or loses its published cut disappears on the next request.
Restoring access can make it appear again. A path with no available lessons returns 404.
To keep a lesson out permanently, remove it and publish the new selection.

**Withdraw path** disables the link and embed while preserving the saved draft. Publishing
again reuses the link. **Delete path** also removes the draft and its activity breakdown.
Neither operation revokes individual film links or removes copies already downloaded.
To restrict an individual film, change that film's visibility in Studio.

## Automate a release check

Use a session or personal token with access to the brand. Prompt capture tokens and
GitHub Action keys cannot manage paths. Replace the sample IDs with values from the CLI.

```bash
pfa films --shareable
pfa paths create --title "Get paid" --films film_first film_second
pfa paths
pfa paths show "$PATH_ID"                       # review the revision before publishing
pfa paths check "$PATH_ID" --draft
pfa paths publish "$PATH_ID" --revision 1
pfa paths check "$PATH_ID" --lang es --json     # verify the live Spanish path
```

A check exits with 0 when ready and 1 for a failed check or API failure. Check the exit
status and parse the JSON report on standard output. A report with `ready: false` identifies
the affected lessons. An unpublished path returns `code: "unpublished"` unless you request
the saved draft. The checks look for a stored video, stale flags and published language
tracks. Playback quality and factual accuracy still need a reviewer.

`pfa paths edit` accepts `--title`, `--description` and `--films` in the desired order.
For edits, publication, `revert`, `withdraw` and `delete`, pass the reviewed `--revision`.
Use `--yes` for confirmed actions in non-interactive scripts. See the [API](api.md#learning-paths).

To ask a coding agent to curate a draft, run
`pfa prompt learning_path --arg goal="Onboard a new accounts receivable clerk"`.
The agent can use `film_paths` and `film_save_path`. Publication stays with an editor.

## Upgrading a server

Apply Django migrations through `films.0006_learning_paths` before serving the new app.
The migration creates the paths table and adds an optional indexed relationship to playback
events. On large deployments allow time for the database to index existing events. Rebuild
the web app and agent package together. Existing film, guide and tour links continue to work.
