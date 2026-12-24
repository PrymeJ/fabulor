# Plan: the locked-field notice in Book Detail (2026-12-24)

Step 6 of `review/Plan_261223_change_aware_rescan.md`, planned on its own. Written against
`7543d2d` plus the missing-location fix (branch `feature/book-identity`). No code yet.

Agreed with Pryme: the lock always wins; the notice shows the file's new value; Use and Dismiss
are single clicks; only real tag changes raise one, never the folder-name fallback.

## 1. Where it goes

Book Detail is 300 px wide. The header is: 10 px margin, the 80 px cover, 12 px gap, the
four fields (152 px), 12 px gap, the 24 px button column, 10 px margin. A notice can't fit
under a field in 152 px with its value and two buttons, and adding a row inside the header
would move the duration row and everything below it.

**The notice takes the place of the tag strip** (`_tag_display_label`, the 38 px, two-line
strip under the header, 284 px wide inside its margins). It is the same height, so nothing
moves. This is the shape the header already uses: the remove and finish confirms swap into
existing rows rather than adding new ones. While a notice is waiting, the book's tags aren't
shown in the strip; they're still in the Tags tab, and the strip shows them again once no
notice is left.

Mock-up at 300 px (one character is about 6 px; the value width is an estimate until it is
measured in the real font):

```
|<------------------------- 300 px ------------------------->|
  +----------+  The Hitchhiker's Guide to t…              x
  |          |  Douglas Adams                             🔒
  |  cover   |  Stephen Fry                               ✓
  |  80 px   |  1979
  |          |  5h 51m                                    🗑
  +----------+
  Title in the file                                   1 of 2
  The Hitchhiker's Guide to the Galaxy (Unab…   Use  Dismiss
  ------------------------------------------------------------
  Stats   History   Tags   Cover
```

- Line 1: which field ("Title in the file", "Author in the file", "Narrator in the file",
  "Year in the file"), and "1 of 2" on the right when more than one field has a notice.
- Line 2: the file's value, elided on the right, then Use and Dismiss. The full value is the
  line's tooltip (through `AppTooltip`, like every other tooltip).
- Colours from the theme's existing keys (the tag strip's text and the accent for Use); no
  new theme key.

The other place considered: a full-width row of its own between the header and the tag
strip. It keeps the tags in view, but takes 38 px from the tabs below, so the Stats tab's
spare height would need measuring in the running app first. Swapping the strip is the
recommendation.

## 2. Which fields, and two or more at once

Title, author, narrator and year: the four fields that can be locked. The cover has no lock
and gets no notice.

One notice shows at a time, in that order. When it is answered, the next one takes its place;
"1 of 2" counts what is left. Following the mouse-first rules:
- **click** Use or Dismiss: acts on the field shown;
- **right-click** anywhere on the notice: Dismiss, for the field shown;
- **wheel** over the notice: shows the next or previous field without answering any, wrapping
  round.

## 3. What Use and Dismiss do

- **Use** writes the file's value into the field, through the same save as an inline edit (so
  the Library, the player and Stats get the new value the usual way), and **removes that
  field's lock**: the field now follows the file, and later tag changes come in by themselves.
  The other fields keep their locks.
- **Dismiss** clears the notice and keeps the locked value. It stays dismissed until the tag
  changes again: at the next read the tag is compared with the stored file value, which is
  already the value just dismissed. Changing again includes changing back to an earlier value.
  No separate "dismissed value" is stored.

Other cases:
- The tag changes again before the notice is answered: the notice shows the newest value.
- The tag changes to the locked value: no notice is left (nothing to offer).
- Pryme edits the locked field to the offered value: the notice goes.
- Pryme removes the locks with the lock button: the notices stay, so Use can still take the
  value at once; the next read applies the tags anyway, since the fields are no longer locked,
  and clears them.
- A tag that disappears (the field becomes untagged): no notice. The stored file value is kept,
  not set to NULL, so a tag that later comes back with a different value does raise one. This
  differs from the wording in the earlier plan ("an untagged field stores NULL"): NULL now only
  means "not read since the update".

## 4. Books already in the library

The new columns start empty (NULL) and no notice is set. At a book's first read after the
update, an empty stored value means "nothing to compare with": the tag's value is stored and no
notice is raised. So:
- the launch pass, which only re-reads changed books, raises nothing for books it didn't change;
- a Full scan right after the update re-reads every book and raises nothing either;
- a tag that changed while the app was closed, before the update, is stored without a notice.
  That one can't be told apart from a book read for the first time, and is accepted.

## 5. The database

Five columns on `books`, added like `content_sig` (`ALTER TABLE ... ADD COLUMN` when missing):
- `file_title TEXT`, `file_author TEXT`, `file_narrator TEXT`, `file_year INTEGER`: what the
  tags said at the last read. Only the tag values (`tag_title`, `tag_author`, the narrator tag,
  `tag_year` in `_extract_metadata`), never the folder-name fallback.
- `tag_notice INTEGER NOT NULL DEFAULT 0`: the fields waiting, as bits (1 title, 2 author,
  4 narrator, 8 year).

Both upserts (`upsert_book` and `upsert_books_batch`, kept identical as CLAUDE.md requires)
work out the notice inside their `ON CONFLICT` clause, from the old row and the new values, in
the same statement: for a locked field, the bit is set when the new tag value is not NULL, the
stored file value is not NULL, and the new value differs from both the stored file value and
the field's locked value; a field that isn't locked loses its bit. Text is compared after
trimming; an empty narrator counts as no tag. The `file_*` columns keep their value when the
new tag is NULL. A new book is inserted with its tag values and no notice. The lock guards
stay as they are.

**An older build** can still open the library afterwards:
- the columns are only added, and the app has no schema version that would refuse a newer
  file;
- rows are read by name (`Book.from_dict`, the same on `main`), so extra columns are ignored;
- its upserts name their columns, so it leaves the new ones alone.

What this means in practice: books the older build re-reads don't get their file values
updated. The next read in the new build then sees every tag change since its own last read,
and offers it: the right outcome. Notices set by the new build are ignored by the older one
and are still there when the new build opens the library again.

## 6. Tests

- Migration: a library with locked fields gains the columns; a Full scan right after raises
  no notice; a second Full scan with one tag changed raises exactly that one.
- Folder-name fallback: an untagged book with a locked title never gets a notice, whatever
  its folder is renamed to.
- Both upserts give the same result (the sync rule).
- Use: the value is saved, that lock alone goes, and the Library row shows the new value.
  Dismiss: no notice at the next read with the same tag; one again after a further change.
- Two fields at once: "1 of 2", the wheel cycles, right-click dismisses the field shown.
- Book Detail: the strip and the notice swap without moving anything (positions compared
  before and after), with a long title elided.
- An older build: the `main` code opens the migrated library and re-reads a book without error.

Not in this round: a notice anywhere but Book Detail (a Library row mark, for instance), and
keyboard access to Use and Dismiss.
