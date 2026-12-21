# Publish a film, a guide and a tour

[Download the Acme Invoices example](film/acme-guide.zip?raw=true), extract the folder and open
`tour.html` in your browser. Click the ring over **New invoice**. Follow the prompts, then choose
**Read guide** to see the same workflow as a checklist. Everything in this example runs locally.

![Tour of the Acme invoice list with the New invoice control highlighted](screens/tour.jpg)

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
text. Narration, the original video pixels, the product screens and player controls stay as recorded
or configured. For a video with switchable subtitles only, turn off burned-in captions before
rendering. To start in Spanish, use `?lang=es` or combine it with other options, for example
`/embed/k3v9q2xd?tour=1&lang=es`.

Each cut has its own translations. On a new cut, **Reuse matching steps** fills in exact matches
from the closest earlier published translation. Ambiguous matches stay blank. Check the result and
publish it for this version. Until then an existing language link opens the original text.
Publishing a previous cut also brings back its published translations.

Saving new edits leaves published text in place. **Restore published text** replaces the saved
draft with the current public copy. **Unpublish translation** removes it from the viewer and
keeps the saved draft available to the team.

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
`films.0005_guides_and_languages`. Keep the server and render workers on the same revision.
Existing cuts can show text guides. Render a new cut from the same take for step images and,
when interaction coordinates are available, a tour. A new recording is only needed if the
take lacks the required actions or the workflow has changed.

See the [API](api.md#translations-and-guide-downloads) for version IDs, revision checks and exports.
