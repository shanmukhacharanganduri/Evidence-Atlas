# Evidence Atlas interface

For accreditation reviewers and IQAC staff who read institutional records and must show which page supports each claim.
They compare a list of claims with the pages behind them for long stretches, so the interface is a calm workspace.

## Structure
Three columns: **sidebar**, **work area**, **page reader**.

- The reader is the point of the layout. Any citation, passage, criterion or file opens its page beside the list, and the
  row it came from stays marked. An answer opens its page by itself. From 1200px the reader is docked; below that it is
  a panel over the page that opens only when asked for.
- The sidebar holds the four views, the institution every search uses, and recent questions. At 860px and below it becomes a
  header, and the views move to a bar at the bottom.
- The start page is useful before anything is typed: common questions, and the institutions with their document counts.
- The work area reacts to its own width (a container query), so tables turn into stacked rows on phones and also when the
  reader takes up space.

## Colour (`static/app.css`)
Neutral greys. Colour always carries a meaning: blue is something to open or what is open now, green, amber and red are
status, and yellow is only the marked sentence on a page. The main action on a view is the one solid black (or, in the
dark theme, white) button. Contrast is checked in `tests/test_frontend.py`.

A status is a shape and a word: filled circle (located), half circle (partial), ring (not found), square (problem),
tick (verified by a person).

## Type
Instrument Sans throughout. Body 15px, page titles 24px, the answer 21px, secondary text 13 to 14px. Weights 400, 500 and
600. Sentence case. Figures that are compared use tabular numerals.

## Rules
- Separate rows with one thin line. No boxes around content; the citation is the one bordered object, because it is a file.
- Shadows only on dialogs, which really are above the page.
- Long file names are cut on one line; page numbers never are.
- No decorative motion.
- Say what happened and what to do next. Do not describe the tool.
