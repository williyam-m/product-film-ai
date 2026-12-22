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

[![Direct in Studio with a result-first opening and a vertical social cut](screens/direct.jpg)](screens/direct.jpg)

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

The styles set a starting point. You can turn music or caption burn-in off, change the pace,
hide a step, choose a different payoff or undo a style change. **Look** controls the voice,
mix, frame and output resolution. **Brand & look** sets defaults across the brand.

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
languages, render with **Sidecar only** to avoid two sets of captions. Check translated
text, type size and line breaks with a native speaker. Translation does not dub the audio.

## Product strategy and competitive gaps

The first customer to optimize for is a software team shipping frequent changes. A marketer
needs the benefit in the first few seconds. A support lead needs the exact steps to stay
accurate next release. Both can approve different cuts of one reviewed recording.
The strategic advantage to test is the time from a product change to a corrected film,
guide, short clip and practice tour under the team's own control.

Vendor documentation describes the following capabilities. It does not measure relative
output quality, conversion rates or market share.

| Reference | What an editor can do | Implication for this project |
| --- | --- | --- |
| [Screen Studio](https://screen.studio/guide/aspect-ratio) | Adapt recordings to vertical and square canvases with cursor-following zoom. | Retain workflow context and give the active control a separate legible close-up. Evaluate comprehension on a real phone. |
| [Tella](https://help.tella.com/help/editing/edit-a-video) | Cut clips, change layouts and crops, and apply automatic or manual zoom. | Automatic framing needs an escape hatch. Individual zoom switches help, but a manual focus path and adjustable shot boundaries remain gaps. |
| [Trupeer](https://www.trupeer.ai/video/) | Edit voice through the script and use brand kits, avatars and localization. | Keep voice, captions and visual evidence in sync. Published subtitles help international teams. Reviewed multi-language narration remains an opportunity. |
| [Arcade](https://www.arcade.software/post/ai-video-product-storytelling) | Create branded scenes and motion graphics from prompts and use MCP tooling. | Use agent context to demonstrate real product behavior. Offer explainers for invisible system activity only when the editor can check the underlying data. |

The [learning-path analysis](product-strategy.md) covers interactive demo libraries and
training products. This release prioritizes the recorded product, narration, motion,
accessibility and publishing loop. Advanced compositing, character animation, synthetic
3D scenes, background replacement and rotoscoping would require separate authoring tools.

| Decision to test next | Experiment | Primary measure and guardrail |
| --- | --- | --- |
| When should a launch open with the result? | Randomly assign consenting participants to title-first or result-first exports of the same film. Keep copy, distribution and duration comparable. | Correctly describe the benefit after five seconds. Also measure completion and task success. |
| Is the vertical detail panel useful? | Ask phone viewers to reproduce the same task on comparable versions with and without the panel. | First-attempt success and time to locate the control. Track misclicks and caption comprehension. |
| Is the editing loop faster? | Time a real release change through review, re-recording and replacement of every affected output. | Median time to approved publication and the number of incorrect steps found in review. |
| Can the worker pool meet demand? | Replay representative short, long and HiDPI takes against a staging queue with increasing concurrency. | Queue delay, p95 render time per minute, peak memory, retries and missing output rate. |

Studio reports playback events. It does not randomly assign viewers or measure purchases.
Changing the opening, audience and distribution together makes causal attribution impossible.
Use the [counting rules](api.md#interpret-statistics) before drawing conclusions.
