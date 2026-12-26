# Direct a product film

A useful launch film answers one question for one viewer. For a freelancer, “Can I send a
payment link without leaving my invoice?” is a stronger starting point than a tour of every
billing setting. Show the sent invoice, demonstrate the few actions that created it, then
give the viewer a way to try the workflow.

Watch the same fictional Acme Invoices task as a [landscape film](film/acme-launch.mp4?raw=true)
and a [phone clip](film/acme-vertical.mp4?raw=true). Both use the recorded app, short captions,
generated music and click sounds. Narration is off for these examples. Download captions for
the [full film](film/acme-launch.vtt) or [clip](film/acme-vertical.vtt). On the landing page
or in an empty film library, open **Launch film** and switch to **Social clip** to compare the
same action in both formats.

[![Studio’s Direct tab with the Launch style selected and a 9:16 preview available](screens/direct.jpg)](screens/direct.jpg)

## Make the first cut

1. Open **Record → Creative brief**. Name the audience and what they should be able to do.
   Pick a target length and one of 16 hooks. The brief gives your coding agent a spoken word
   budget and a story to record. The target is advisory. Actions and spoken lines can run longer.
2. Choose an objective and social format. Both travel with the recording request and apply
   to the uploaded take. Leaving them blank keeps the brand settings. Keep the generated
   prompt private because it can carry a capture token.
3. Record in a disposable app with fictional data. Have the agent focus each interaction,
   mark a single conclusive beat as the payoff and leave that result visible. Check the
   original take, including text in the background, before authorizing upload.
4. Open **Studio → Direct**. Choose a headline for the opening and clip independently of
   the library title. Select the shot that proves the benefit. That shot supplies the poster,
   result preview and final step in the short cut. Changing the payoff leaves the script intact.
5. Review the storyboard. Select a line to jump to the script. A long hold means the voice
   may outlast the action. Try a shorter sentence or record another visible change.
   Estimates use speech length. Actual narration, including booth audio, sets the final timing.
6. **Render draft**, then preview the social clip next to the downloads. Watch once muted
   on a phone and once with sound. Check the headline, keyboard labels, final result, any
   voice fallback and the action destination. Publish only after reviewing the complete cut.
   Keep a real link in the accompanying post. A button drawn in an MP4 is visual.
7. Check **Stats** after release. Use step reach to locate drop-offs and compare plays,
   finishes and action clicks for recent cuts. Record the dates, distribution and audience
   outside Studio so changes in traffic remain visible to the team.

| Objective | Opening and rhythm | Useful proof | Distribution |
| --- | --- | --- | --- |
| Launch | A 2.4-second shot of the result, brisk pauses, upbeat music, progress and dimmed highlights | A visible change with one next step | Vertical teaser plus a link to the full release |
| Tutorial | Title, guided pauses, classic captions and progress | A starting state, named stages and a checkable ending | Embedded full film, translated guide and practice tour |
| Showcase | Straight into the product, standard pauses and a calm score | A customer's decision and the consequence | Product page, sales follow-up or square post |

The styles set a starting point. You can change the music, caption style or pace,
hide a step, choose a different payoff or undo a style change. **Look** controls the voice,
mix, frame and output resolution. **Brand & look** sets defaults across the brand.

## Keep the product visible

Studio hides callouts, chapter names and keyboard shortcuts in new renders by default.
Enable **Show callouts, chapter names and shortcut keys** in **Direct** or **Look** to include
them and edit callouts in **Script**. Chapter navigation and transcripts still work with labels off.

New brands use **On demand** captions. Viewers can enable them in the player. **Classic below video**
and **Short phrases below video** reserve space below the recording for permanent captions.
Existing brands keep their saved caption setting. Render a new draft to apply changes to a film.

## Match the product and frame the result

Set `appName` when recording. For older web takes, a product label that matches a part of
the display hostname can supply the name. Otherwise Studio uses the workspace brand.
Check the name and swatch in **Direct** before rendering. Automatic colors recognize
high-contrast neutral screens and respect locked brand colors. Choose **Black and white**
to keep titles, highlights, captions and the player neutral, or **Brand colors** to use the
saved palette. These choices apply to this film. The app footage keeps its original colors.

In **Script**, open **Frame and trim**. Scrub to the outcome, then drag around the detail
that proves the point or use the four position and size sliders. A custom shot starts
close to the subject and eases in. **Remove from end** cuts idle footage after the last
action. The last retained frame holds if speech runs longer. Apply to the draft and
check the final frame, the captions and the next cut in playback. **Use automatic framing**
clears the selected area. The original recording stays available for later edits.

To check a cut from the terminal, run
`pfa films edit FILM_ID --product-name "Slate" --palette monochrome --trim-end b1=0.5 --check`.
Use `--edits file.json` for a precise focus area. See [the edits API](api.md).

## Plan the hook around evidence

| Hooks | Example for Acme | Required follow-through |
| --- | --- | --- |
| Question, problem, emotional, story | “Ready to bill a client?” | Show whom to bill and how to check the total. |
| Result-first, visual, audio, pattern interrupt | Lead with the sent status or the sound of Send. | Show the same state change in the workflow. Keep it understandable on mute. |
| Curiosity, open-loop, challenge | “Where does the payment link come from?” | Keep the confirmation in frame long enough to read. |
| Comparison, contrarian, negative | Show a draft and a sent invoice side by side in the app. | Match inputs and explain the precise difference. |
| Statistical, FOMO | Use a verified metric or a real offer with an end date. | Provide evidence and scope. Without those, use the question instead. |

A hook guides the agent's writing. The app cannot verify claims for you. Review claims,
testimonials, links and dates before publishing. The result-first opening uses a real frame
from the visible cut. Hiding that step falls back to a visible recorded payoff or the last step.

## Output and accessibility

Every render produces one landscape master and one 1080-pixel-wide social clip.
Select 4:5 (1350 high), 9:16 (1920) or 1:1 (1080). The clip keeps consecutive complete
steps ending at the payoff within 30 seconds. If that step alone exceeds 30 seconds, only
its last 30 seconds survive. The storyboard flags that case. Split the step to avoid a
mid-sentence start. The social clip omits the master title and end cards.

The vertical composition adds a close-up of a focused control when the recorded bounds and
zoom settings permit. Other moments use a step marker. Captions sit outside the product
image. Short phrases use estimated boundaries within the spoken line, without word-level
alignment. Export the clip's own VTT or SRT from **Preview**. Published translations can
also be downloaded by language through the [CLI](terminal.md#the-studio). For switchable
languages, render with **On demand** to avoid two sets of captions. Check translated
text, type size and line breaks with a native speaker. [Review a translated voice](publishing.md#dub-a-film)
separately before release.

## Check the finished film

- **Watch the first five seconds with the sound off.** Can you identify the result
  and the product that delivers it?
- **Play the short clip on a phone.** Make sure the active control is easy to
  find and the final caption stays on screen long enough to read.
- **Follow the published steps in the current product.** Check that button labels,
  totals and confirmation messages still match the recording.
- **[Review a replacement](publishing.md#review-a-replacement-or-rollback)
  before switching the live film.** Check the languages, linked lessons and action button.
  [Recheck exported courses](courses.md) after changing a cut.

After release, use Studio's **Stats** to find steps where viewers stop watching.
Repeat plays count separately. See [how Studio counts playback](api.md#interpret-statistics).
