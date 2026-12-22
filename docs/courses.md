# Take a learning path offline

Use a [live path](learning-paths.md) when viewers should always see the latest published
cut. Export a course when a training group needs a fixed version, a laptop has no network
access or an instructor wants to track completion in a learning management system (LMS).

![An offline lesson with a practice tour and locally saved progress](screens/offline-course.jpg)

## Export from the editor

1. As an owner or editor, open **Learning paths**, choose the path and publish the intended
   order. In **Release check**, select **Live path** and the required language.
2. Resolve missing videos, stale lessons, unavailable films and missing translations. Publish
   any changes and select **Recheck**. An incomplete translation blocks that language's export.
   You can still choose **Original**.
3. Choose **Download course ZIP**. Large downloads in supported browsers ask for a destination
   first. If storage or memory is limited, use **Copy CLI command** and run it in the terminal.
4. Test the package before distributing it. For offline use, extract the **whole ZIP** and
   open the top-level `index.html` in a browser that plays the videos. For an LMS, upload
   the **intact ZIP** as SCORM 1.2 content. The manifest is at the archive root.

**Anyone with the ZIP can access the included material**, including unlisted lessons.
Withdrawing a path, making a film private or replacing a cut cannot recall a copy. Check
that you can redistribute the recorded interface, audio and screenshots to the intended audience.

## What travels with the course

The course includes the published sequence, videos, searchable text, captions, illustrated
guides and any available screenshot tours. Each numbered folder under `lessons/` also
contains Markdown, a plain transcript and SRT and VTT subtitles. A language selection
changes the available lesson text and selects the released dub for each lesson that has one.
A translation without a voice keeps the original soundtrack. A missing released audio file
blocks export. Screenshots and the path introduction stay as recorded or written. Unsaved changes, draft versions and workspace comments stay behind.

The player works without a product-film-ai login or network connection. It sends no
analytics to the originating server. The local player saves positions and completed lessons
in browser storage when available. Storage for local files varies by browser and may be
lost after moving the files. Use **Reset** before sharing the same browser profile.

## Track completion in an LMS

The [SCORM 1.2 package](https://scorm.com/scorm-explained/technical-scorm/scorm-12-overview-for-developers/)
uses one activity for the entire path. The host must provide the SCORM 1.2 JavaScript
`API` in the launch window, an accessible parent or an opener. A cross-origin host needs
an accessible adapter. Check the progress message in the player after launch.

- Finishing a lesson's video or embedded tour, or choosing **Mark complete**, checks it off.
  All lessons checked sends **completed**. There is no score or assessment. A manual check
  counts, so completion cannot prove that a person watched every frame.
- The player uses [runtime fields](https://scorm.com/scorm-explained/technical-scorm/run-time/run-time-reference/)
  for lesson position, suspend data, status and session time. Returning to an unfinished
  attempt can restore the lesson, format, check marks and video positions for that release.
  The LMS controls whether it resumes a prior attempt.
- Review, browse, no-credit and previously completed attempts leave the record unchanged.
  The player avoids local browser records on an LMS host to keep different learners separate.
  If the LMS reports a save failure, keep the page open and choose **Retry save**. If the
  runtime is unavailable, progress lasts for that session only.
- Pilot the package in your actual LMS. Check a second learner starts fresh, an unfinished
  attempt resumes and finishing the last lesson updates the gradebook. Test replacement
  with a new release before rolling it out. Hosts differ in how they retain prior attempts.

## Update an existing course

```bash
pfa paths check "$PATH_ID" --lang es --json
# Copy the release ID from the reviewed check into RELEASE.
pfa paths export "$PATH_ID" --lang es --release "$RELEASE" --to course.zip
pfa paths check "$PATH_ID" --against course.zip --json
```

For immediate export, omit `--release` to use the current ready release. Omit `--lang` for
the original text. The exporter checks the live version again after copying the assets.
A change while packaging requires a new check. A failed transfer leaves an existing
destination file intact.

Use `--against` with a ZIP or its `release.json`. The CLI reads the release record locally
and checks the live path in the archived language. A ready match exits with 0. A mismatch,
unavailable release or request failure exits with 1. A draft-only change leaves the published
release unchanged. After a mismatch, review the differences and export a fresh package to
replace the one distributed to learners.

The ID represents published metadata including the path, brand name, cut IDs, video sizes
and selected translations including their published voice IDs. It assumes that rendered cuts are immutable. It cannot authenticate
a ZIP, detect changes to same-sized media in storage, verify playback or detect a newer
player template. Re-export to pick up player improvements.

## Server limits

The default limit is 512 MiB per ZIP. Video size in the editor excludes the guides, images
and ZIP overhead. Split the path when the whole package is too large. Generation is synchronous.
The server spools archives larger than 4 MiB to temporary disk and limits requests to six per
minute per user. Allow sufficient temporary space and proxy timeouts for large courses.
See [self-hosting settings](self-hosting.md) and the [API](api.md#learning-paths).
