# Publish a film, a guide and a tour

[Download the Acme Invoices example](film/acme-guide.zip?raw=true), extract the folder and open
`tour.html` in your browser. Click the ring over **New invoice**. Follow the prompts, then choose
**Read guide** to see the same workflow as a checklist. Everything in this example runs locally.

![Tour of the Acme invoice list with the New invoice control highlighted](screens/tour.jpg)

## Review a replacement or rollback

Choose **Publish** on a ready version in Studio. Compare the current and proposed titles,
duration and number of steps. Check which live paths follow this film and which languages,
tours or viewer buttons would change. You can open the affected path, review translations
or read unresolved comments before deciding. A missing video blocks confirmation.

![Studio comparing a new cut with the live version](screens/publication-review.jpg)

Use **Confirm publication** to switch the live version. If a teammate changes the impact
while you are reviewing, select **Recheck impact** and read the new report before confirming.
To roll back, select an earlier ready version and review the same details. Live links follow
the chosen cut. [Offline courses](courses.md) keep their existing copy until you replace it.

For a terminal review, run `pfa films impact "$FILM_ID" v3`. Copy the review ID to
`REVIEW` and run `pfa films publish "$FILM_ID" v3 --review "$REVIEW"`. Use the same
version in both commands. A coding agent can read the report with `film_impact`. To require
a decision before a render goes live, create a draft. Existing automatic publication flows
continue to use their configured settings.

## Choose how people will follow along

Open a finished film in Studio. **Share** always uses the live version. Publish a ready cut in
**Versions** to switch the film, guide and tour together. Existing links follow the change.

| For someone who wants to… | Choose | Example URL |
| --- | --- | --- |
| Watch and search the transcript | Share link | `/f/k3v9q2xd` |
| Start at a specific moment | Start at the current time | `/f/k3v9q2xd?t=12` |
| Follow a checklist or save a PDF | Guide link | `/f/k3v9q2xd/guide` |
| Explore the workflow at their own pace | Interactive tour | `/f/k3v9q2xd?tour=1` |
| Try it inside your docs | Tour embed | `/embed/k3v9q2xd?tour=1` |

**Guides** show a screenshot near the end of each visible step. Select a timestamp to jump back
to the video or open an image to enlarge it. The checklist tracks progress on the current page.
Use **Print or save PDF** to keep a copy.

**Tours** show the product just before an interaction. The ring follows the recorded control through
the camera's pan and zoom. Use the ring, the buttons or the left and right arrow keys. A tour uses
screenshots and never runs a command, submits a form or signs the viewer in. An optional action at
the end of an online tour opens the destination you chose in Studio.

A tour needs a web or Electron recording with positions for clicks, double-clicks, typing, filling
or selecting. Several interactions can share a narration line. A long recording includes up to
64 stops spread across the workflow. Terminal recordings and cuts without usable positions keep
the video and guide. If a new cut has no tour, an existing tour link opens the video.

Use demo data. The images show the recorded screen before video overlays, including the area
under subtitles or a camera bubble. Check the images before sharing. To inspect a draft without
changing the live link, select that version in Studio and download **Guide ZIP**.

## Add a language

![Studio showing a Spanish translation alongside the original film](screens/languages.jpg)

1. In **Versions**, select a ready cut. In **Languages**, choose a language or regional variant.
2. Enter the title, chapter names and steps. **Save translation** saves a workspace draft.
   To have a connected agent draft the text, save your edits, use **Copy translation prompt**
   and paste it into your agent. Select **Reload** after the agent finishes.
3. Preview each step against playback. Keep button labels recognizable and read each subtitle
   aloud to check that it fits. If a teammate saved first, use **Copy my edits** before reloading
   to compare your changes.
4. Select **Publish translation**. When the cut is live, choose **Copy language link**.
   You can also publish a translation on a ready draft so it appears when the film goes live.

The language selector changes the title, subtitles, transcript, chapter headings, guide and tour
text. A published dub also switches the narration. The original video pixels, the product screens
and player controls stay as recorded or configured. Turn off burned-in captions before
rendering. To start in Spanish, use `?lang=es` or combine it with other options, for example
`/embed/k3v9q2xd?tour=1&lang=es`.

Each cut has its own translations. On a new cut, **Reuse matching steps** fills in exact matches
from the closest earlier published translation. Ambiguous matches stay blank. Check the result and
publish it for this version. Until then an existing language link opens the original text.
Publishing a previous cut also brings back its published translations.

Saving new edits leaves published text in place. **Restore published text** replaces the saved
draft with the current public copy. **Unpublish translation** removes it from the viewer and
keeps the saved draft available to the team.

## Dub a film

![Studio playing the released Spanish voice over the Acme invoice workflow](screens/dubbing.jpg)

1. In **Studio → Languages**, complete the translated title, chapters and steps. A step's text
   supplies both the subtitle and the spoken line. Keep the names of controls easy to recognize.
2. Pick a **Local voice** and choose **Render dub**. Studio saves the text and prepares a private
   MP4. The published film keeps playing its existing audio. You can leave the tab and return.
3. If a line runs long, use **Go to step**, shorten the sentence and **Render new dub**.
   Studio shows the original speech length, the shot length and any speed adjustment.
   Speech can use spare time in the shot, then speed up by at most 25% with pitch preserved.
   A line that still overruns the shot blocks the preview. No words are clipped to fit.
4. Select **Play dub**. Seek to a step and switch to **Use original audio** to compare at the
   same moment. Check pronunciation, especially commands, numbers and names. Download **Dubbed MP4**
   to review the file. It includes the new soundtrack and the original picture. The titles,
   any burned-in captions, camera footage and social clip keep their original appearance.
5. Choose **Publish with voice** to release the text and audio together. The language link,
   embeds, online lessons and newly exported courses use that voice. **Original audio** on the
   share page keeps translated captions while playing the original soundtrack. The equivalent
   embed parameter is `?lang=es&audio=original`.

A changed line requires a fresh dub or **Publish with original audio**. A title-only correction
can keep the voice. **Unpublish translation** withdraws both text and voice from the public
player. Each language belongs to one cut. Check **Review audio** when replacing a cut to see
whether a translated voice will be lost. Downloads already on other machines remain playable.

Dubbing runs locally on the server using macOS system voices or eSpeak NG, which the Docker
image includes. The available languages and regional voices depend on that installation.
If a voice is missing you can still publish text. For a clean multilingual master choose
**Sidecar only** before rendering. The dub reuses every frame, including any original labels.
The voice setting for the original film is independent and may use an online service.

## Take a copy with you

![Spanish guide with one step checked off and a link to the matching moment](screens/guide.jpg)

Use **Guide ZIP** under the player for the version you're watching, or choose the language-specific
ZIP in **Languages** for a published translation. The CLI can select a version explicitly.

```bash
pfa films share film_k3v9q2xd
pfa films download film_k3v9q2xd --version v1 --what guide --to out/
pfa films download film_k3v9q2xd --version v1 --what guide --lang es --to out/
```

Extract the ZIP before opening it. Keep the `steps/` directory beside the HTML and Markdown.
The bundle contains `index.html`, `guide.md`, available JPEGs, `transcript.txt`, `captions.srt`,
`captions.vtt` and, when available, `tour.html`. Download the MP4 separately if you need it.

## Access and counts

Private links require a signed-in workspace member. Embeds work for unlisted and public films.
Anyone with an unlisted link can open it. Changing visibility or withdrawing a translation
cannot recall copies you have already distributed.

**Stats** counts guide visits separately. An online tour counts as a page view and a tour view.
Reaching the final screen counts once per page load, including when someone uses **Next**.
Replaying a tour on that page adds no second completion. Video plays and video completion rates
are separate. Offline copies send no events.

## Upgrade an existing installation

Follow the [upgrade instructions](self-hosting.md) and apply Django migrations through
`films.0008_reviewed_dubs`. Keep the server and render workers on the same revision.
Existing cuts can show text guides. Render a new cut from the same take for step images and,
when interaction coordinates are available, a tour. A new recording is only needed if the
take lacks the required actions or the workflow has changed.

See the [API](api.md#translations-and-guide-downloads) for version IDs, revision checks and exports.
