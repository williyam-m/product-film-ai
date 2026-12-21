# Product strategy for teams that ship frequently

The strongest initial customer is a software team whose developers already use coding agents
and whose support or documentation team has to keep training material accurate. One recording
can serve a release note, an interactive tutorial, a support article and an onboarding lesson.
The hard part is keeping those outputs current without surprising an editor or a customer.

For recording and video editing, see the [creative direction analysis](creative-direction.md#product-strategy-and-competitive-gaps).
It compares four creation tools and proposes tests for comprehension, release time and rendering capacity.

## What the market offers

The following are vendor descriptions and project documentation. They establish capabilities.
They do not establish market share or relative performance.

| Product | Relevant capability | Implication for product-film-ai |
| --- | --- | --- |
| [Supademo](https://supademo.com/features/showcase-collection) | Groups related demos into sections with a shared link, embeds and aggregate analytics. | Teams need to publish a complete workflow and understand which formats people use. |
| [Navattic](https://www.navattic.com/blog/demo-center) | Describes libraries organized by audience, workflow and integration. | A visitor should be able to find a relevant moment without watching the entire sequence. |
| [Arcade](https://www.arcade.software/post/changelog-october-2024) | Supports embedded collections and access controls for private collections. | Collection access deserves its own review. The first release of paths supports unlisted publication and workspace drafts only. |
| [Scribe](https://support.scribehow.com/hc/en-us/articles/6852601350941-Creating-a-Page) | Combines instructions, guides and other media on a page. | Written instructions should stay accessible beside video and practice. |
| [Guideflow](https://docs.guideflow.com/help/sandbox/how-to-capture-a-sandbox) | Connects captured HTML screens into an explorable sandbox. | Screenshot tours offer guided practice. Free exploration would require a different capture and sanitization model. |
| [Guidde](https://www.guidde.com/guidde-create) | Offers generated voiceover, localization, editing and LMS export. | A course can now include released translations and report completion to an LMS. Dubbing still requires separate work. |
| [OpenHands demorec](https://github.com/OpenHands/demorec) | Scripts browser and terminal actions in a combined recording. | Reproducibility and developer tooling matter. A single continuous mixed-recorder take remains a gap. |

## Decisions in this release

1. **Make the outcome visible before setup.** The first visit now includes a real recorded
   film, an interactive example and its guide. Visitors can try these without access to a
   developer's machine. The previous generic vendor comparison gave no basis for claims about
   all hosted tools. The page now explains which format fits each viewer goal.
2. **Publish a sequence once.** Paths retain ordered film IDs in separate draft and live
   snapshots. The public page resolves current cuts and released language tracks in bulk.
   It serves one active player and searches only visible lesson text. No new search service,
   model account or rendering worker is needed.
3. **Check what customers will see.** The release check connects code and docs change flags
   to a concrete set of lessons. It can detect a missing video or a translation left behind
   by a new cut. The CLI returns a failure status for automation and the editor can send a
   focused review task to an agent. It cannot tell whether an unflagged workflow is accurate.
4. **Preserve review boundaries.** Revision checks protect concurrent edits. Publication
   requires a separate decision, and the player checks current access. Artwork fallback now
   uses the live take when a newer take is under review. Byte range requests skip large
   timeline, transcript and style payloads.

5. **Connect the editor to the learner.** Studio previews the live paths, translations
   and viewer actions affected by a replacement. Per-lesson video and practice counts let
   editors investigate a difficult step. Counts include repeat plays.
6. **Make portable copies maintainable.** One course can run from disk and in a SCORM 1.2
   runtime. A release ID lets teams check a previously exported ZIP against the latest
   published cuts, even after the original recording agent has gone away.

## What to validate next

| Question | Measurement or experiment | Decision it informs |
| --- | --- | --- |
| Can a new team publish independently? | Observe new users from the example through a first approved upload. Record time and identify the step where help was needed. | Prioritize setup fixes before adding recorder options. |
| Do paths reduce support effort? | Give the same task to two groups with either individual links or a path. Compare time to the right step and successful task completion. | Decide whether to add audience branches or improve search. |
| Do release checks improve accuracy? | Track failed live checks by reason and time to recovery in a team's own CI. Spot-check passed lessons after UI changes. | Decide whether visual drift detection would add value beyond watched files. |
| Is localization useful without dubbing? | Review fallback frequency with editors and run task tests with native speakers. | Prioritize narration, interface translation or better translation reuse. |
| Does a course survive an LMS upgrade? | Pilot import, resume, completion and replacement in the target LMS with two learner accounts. | Identify host-specific packaging and attempt policies before expanding the rollout. |
| Will this scale for large teams? | Load test concurrent seeks, event writes and long translated paths with representative media storage. Check query latency and the migration on a production-sized copy. | Decide when to offload media delivery or aggregate events. |

Player counts cannot measure unique learners, retention or business outcomes. A path records
no cross-page viewer ID. Use voluntary user studies for those questions. Private training
portals, identity-based progress and enterprise access policies need separate design and review.
