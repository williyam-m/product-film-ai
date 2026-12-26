# One recording, three ways to learn

[Watch the narrated walkthrough](product-film-ai.mp4?raw=true) or
[download its interactive tour and illustrated guide](product-film-ai-guide.zip?raw=true).
Unzip the archive and open `tour.html` to try the controls or `index.html` for the checklist.
Both work offline.

## Follow the walkthrough

| Start | Chapter | What you’ll see |
| --- | --- | --- |
| 0:03 | Plan the walkthrough | Open the film library and give your coding agent a specific task. |
| 0:17 | Edit in Studio | Find a moment on the timeline, rewrite a line, choose the Launch style and preview the vertical cut. |
| 0:36 | Share and teach | Jump to a step from the transcript, follow the interactive tour and check off a step in the guide. |

The [1080p film](product-film-ai.mp4?raw=true) runs for 54 seconds. The landing page uses
[on-demand captions](captions.vtt) and a [chapter track](chapters.vtt). To watch with subtitles
in a desktop player, open the MP4 and load the captions file as an external subtitle track.

The [README preview](preview.gif) loops through selected moments from the film without audio.
The [poster](poster.jpg) shows the interactive tour. The landing page uses a separate
[Studio screenshot](../../web/src/assets/studio.jpg) for its cover.

## How we recorded it

1. We ran a local demo with a separate database, a fictional workspace and two Acme Invoices
   walkthroughs. The browser used the nickname **Studio** and the film used the display
   host `films.example.com`.
2. A coding agent ran `film_check` and `film_start` through the project's MCP server. It
   recorded ten scenes with `film_beat`, using `film_view` between scenes to set up the next shot.
3. We checked the footage and the text scan in `film_review`. The agent used the review
   confirmation code with `film_upload` to send the take to a second local instance.
4. The server rendered the narration, camera moves, cursor and soundtrack. We kept labels
   off the recording and exported the guide and tour from the same cut. We compressed the
   video for the web while keeping the original audio, resolution and timing.

## Compare the invoice examples

The [landscape film](acme-launch.mp4?raw=true) opens with the result. The
[vertical clip](acme-vertical.mp4?raw=true) starts with the first action and adds close-ups.
Both use short captions below the recording. The [landscape captions](acme-launch.vtt)
and [vertical captions](acme-vertical.vtt) have different start times. The
[offline invoice walkthrough](acme-guide.zip?raw=true) includes a five-stop tour and a
four-step guide.

## Refresh the examples after a UI change

Use a disposable instance with sample data. Record the workflow above, review each scene
and render a new cut. Replace the MP4, captions, chapters, poster and guide ZIP together.
Choose moments from the new video for the README GIF. Capture the Studio cover and any
affected [documentation screenshots](../screens) at the same time.

Check the chapter times and duration in both READMEs. Play the full film on the landing page
with captions enabled. Switch between the two invoice formats during playback and confirm
that the action stays in sync. Extract both ZIPs and test the tours and guides offline.
