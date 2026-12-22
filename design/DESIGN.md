# Evidence Atlas interface

For accreditation reviewers and IQAC staff who read institutional records and must show which page supports each claim.

## The idea
The tool does what a reviewer does with paper: find the sentence, mark it, keep the page beside it.
Three rules follow, and everything else stays quiet.

1. **Yellow means evidence.** The marker colour appears only on found evidence: the answer, "Located" criteria and the
   coverage strip. The active question field and skip link borrow it for focus. It is never decoration or a button colour.
2. **Serif means quoted.** Martel is used only for words taken from a document. The interface itself speaks in Anek Latin.
3. **The page is the proof.** An answer is shown beside the real cited page, scrolled to the marked sentence.

## Colour (`static/app.css`, light / dark)
| Token | Light | Dark | Use |
|---|---|---|---|
| desk | #E3E7ED | #18203A | Page background |
| sheet | #FFFFFF | #222C4B | Registers and fields |
| ink | #1B2440 | #E8ECF7 | Text, focus outline |
| pencil | #4C5670 | #A9B3CE | Secondary text, control borders |
| marker | #FFE14A | #FFE14A | Evidence only |
| red | #A6231B | #FFA69C | Errors and rejected evidence |

Contrast is checked in `tests/test_frontend.py` (WCAG AA for text). A status is always a word; its style only repeats it.

## Type
Anek Latin, 17px body; page titles 40px, bold and slightly widened. Martel for quotations: 25px for the answer, 15.5px in
lists. Sentence case throughout. Numbers in columns use tabular figures.

## Layout
- A dark folder edge holds the four views as tabs that open onto the desk, so every view is one tap away at any width.
- Ask: the question on a ruled line, then the marked answer on the left and its page on the right (stacked below 1000px).
- Coverage: one strip cell per criterion. Full yellow is located, a yellow foot is partial, empty is missing, and an ink
  underline means a person has checked it. Cells jump to the row below.
- Corpus: one register grouped by institution, because that is how the files are held.
- Below 720px register rows read top to bottom instead of scrolling sideways. Touch targets are at least 44px.

## Motion
One moment: the marker draws across the answer. The page viewer slides in when opened. Both stop under reduced motion.

## Avoid
Cards around everything, pill badges, icons beside labels, small capitals above headings, monospace for metadata,
strings joined with dots, placeholder shimmer, and text that describes the tool instead of helping someone use it.
