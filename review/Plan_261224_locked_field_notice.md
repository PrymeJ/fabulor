# Plan: the locked-field notice in Book Detail (2026-12-24)

Step 6 of `review/Plan_261223_change_aware_rescan.md`, planned on its own. Written against
`7543d2d` plus the missing-location fix (branch `feature/book-identity`). No code yet.

Agreed with Pryme: the lock always wins; the notice shows the file's new value; its actions
are single clicks; only real tag changes raise one, never the folder-name fallback. Sections 4
and 5 approved as written (2026-12-24); the layout is Pryme's design below.

## 1-3. The design (Pryme, 2026-12-24; replaces the first draft's layout)

The first draft (one field at a time, "1 of 2", wheel and right-click) is replaced. Sections 4
and 5 were approved as written.

**The header shows the versions.** By default it shows Pryme's locked values. The notice takes
the place of the tag strip (`_tag_display_label`), at the same 38 px height and position.
Nothing above or below it moves, in any state.

- **Row 1:** "Your edits differ from the file", or "This is the file's version" while the
  file's version is shown.
- **Row 2:** on the left, the link "Show file's" / "Show mine", in a slot that never moves or
  changes width.
- **"Use file's" and "Keep mine"** are real buttons with a background, side by side on the
  right, about 22 px high and centred over both rows, inside the 38 px. They never move.
- **Show file's** puts the file's values into the header's title, author, narrator and year.
  The text keeps its normal colour in both versions. **Show mine** switches back. Any number
  of times.
- **Changed fields** are marked by a 2 px accent bar each, in both versions, for as long as
  the notice is there. The bar sits in the existing gap between the cover and the fields; the
  fields don't move by a pixel.
- **Colours by measured contrast** against `bg_main`: the link and the button text use the
  theme's usual colour if it reaches 4.5:1, else one that does (the same hue, moved toward the
  theme's text colour, which is at least 4.5:1 in every theme). The same for row 1, and for
  the cover-art theme. The bar, not text, needs 3:1 (WCAG non-text contrast).
- **Long values:** if the first difference lies outside the visible part of a field, both
  versions start just before it while comparing, at the same place, with "…" in front; the full
  text is in the field's tooltip. Before the first comparison, Pryme's values show from the
  start, as today.
- **The lock covers the whole book** (Pryme, round G, 2026-12-24): any saved change locks
  title, author, narrator and year together, and the lock icon unlocks all four. Found on The
  Golden Notebook: a title edit locked only the title, and a later author change in the file
  replaced the author with no notice. `db.set_metadata_locks(path, locked)` writes all four
  columns (kept, so `main` can open the database), and a startup migration locks all four on
  any book with one locked.
- **Use file's** takes every differing field and leaves the book locked (round G; it used to
  remove those fields' locks), so a later tag change raises a notice again. **Keep
  mine** keeps the locked values and clears the notice until a tag changes again. Both act on
  all fields at once. No "1 of 2", no wheel, no right-click.
- After either, the notice fades out and the tags fade in, in the same place, over about
  200 ms. A notice arriving while the panel is open fades in the same way; one already waiting
  when the panel opens is simply there.
- Clicking a field to edit it while the file's version shows switches back to Pryme's version
  first; closing the panel does the same. If a re-read changes the file's values meanwhile, the
  notice shows the newest ones.

**Where it sits.** The tag strip and the notice share one container (a stacked layout, both
widgets laid out by it), so the notice is in place even when the strip has never been shown.
The preview's first version made the notice follow the strip's Move and Resize events, and Qt
holds those back while a widget is hidden: on the first opening after launch with a notice
waiting, the notice sat at (0, 0, 640, 38), over the title (Pryme, 2026-12-24). `grab()`
delivers the held events, which is why screenshots looked right.

Built first as a look-only preview (`tools/preview_file_notice.py`, on a scratch library): the
notice, the switching, the long values and the fades, with no database or scanner change.
The cases in the first draft's section 3 that still apply: the tag changing to the locked value
leaves nothing to offer; Pryme editing a field to the file's value drops that field; a tag that
disappears keeps its stored value.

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
the field's locked value; a field that isn't locked loses its bit. **A tag that appears where
the last read found none also raises the bit** (round G), told apart from a book never read
since these columns were added by `books.file_rules`: the version of the reading rules
behind the stored `file_*` values (`db.FILE_RULES`; 0 = not read since the columns were
added). A bit is raised only when the last read was under the current rules; a read under
newer rules stores its values silently the first time, so a value that differs only because
the rules changed (the multi-file title rule, the wider year range) raises no notice. Text is compared after
trimming; an empty narrator counts as no tag. The `file_*` columns keep their value when the
new tag is NULL. A new book is inserted with its tag values and no notice. The lock guards
stay as they are.

**An older build** can still open the library afterwards:
- the columns are only added, and the app has no schema version that would refuse a newer
  file;
- rows are read by name (`Book.from_dict`, the same on `main`), so extra columns are ignored;
- its upserts name their columns, so it leaves the new ones alone.

How the rule reads for the cases in section 3, in the same statement: a tag that changes to
the field's locked value clears the bit; a tag that disappears (NULL) leaves the bit and the
stored file value as they were; otherwise a bit already set stays set, so a re-read with the
same tags keeps a waiting notice. After Pryme saves a field or changes its lock in Book
Detail, the bits of fields that are no longer locked, or whose value now equals the file's,
are cleared. "Use file's" saves the differing fields, keeps the book locked and clears the
notice; "Keep mine" clears the notice and nothing else. The `file_*` values stay, so the next
read with the same tags raises nothing, and a further change raises it again.

**A re-read during an inline edit** (round I, 2026-12-25): the fields being typed are never
replaced. Esc shows the re-read. A save writes only the fields Pryme changed and takes the
others from the database as it is then, and locks the book. A field whose file value changed
while he was editing it keeps his text and gets the notice with the file's value (raised, not
answered: he couldn't have seen it); a notice already showing when the edit began is answered
by editing that field, as before. The cover and duration of a re-read show at once, editing or
not.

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
- Use file's: the values are saved, only those locks go, and the Library row shows them.
  Keep mine: no notice at the next read with the same tags; one again after a further change.
- Book Detail: the header, the tabs and the three links keep the same positions in every
  state (tags, notice, file's version shown, long values, during and after the fades).
- An older build: the `main` code opens the migrated library and re-reads a book without error.

Not in this round: a notice anywhere but Book Detail (a Library row mark, for instance), and
keyboard access to the links.

## Round 2 (2026-12-24, after Pryme tried the preview)

The switching and the fades are approved. Changed: the notice's place (one container, above),
the wording and buttons, no accent colour on the changed text and a bar instead, colours by
measured contrast; then sections 4 and 5 are built and the notice is fed from the database.
The preview script keeps working, now on real notices raised by the scanner.

### Round 2, as built

- **Place:** `BookDetailPanel._tag_slot`, a `QStackedLayout` in StackAll mode holding the
  strip and the notice; `_lay_out_tag_slot` runs both layouts from the slot's own rect, which
  the panel's layout sets even while hidden. Tests read the geometry with no `grab()`, at the
  first opening after launch with a notice waiting and with one arriving later; the old code
  fails them at (0, 0, 640, 38).
- **Widths** in Open Sans Condensed at 12 px: row 1 119 px ("Your edits differ from the
  file"), the link 48 px, the buttons 59 and 67 px (bold text + 8 px each side) with 6 px between,
  in 280 px. Nothing was shortened. The buttons are 22 px high, centred in the 38 px.
- **The buttons** look like the app's other buttons (accent, accent_light hovered,
  accent_dark pressed, bold), measured as below.
- **The bar:** `_HeaderWidget` paints 2 px bars, centred in the 12 px cover-to-fields gap, the
  field's height less 2 px top and bottom; positions read at paint time.
- **Colours:** `themes.file_notice_colors`, measured on bg_main (WCAG 2 contrast). Needed a
  colour other than the usual, of 62 themes:
  - row 1 (text at 80%, 4.5:1), 6: Alzabo, Dorian Gray, Hear Me Roar, Méséglise, Shai-Hulud,
    Waknuk;
  - the link (accent_light, 4.5:1), 16: Alzabo, Blood Meridian, Castle Dracula, Darlington
    Hall, Gormenghast, Hear Me Roar, Not the Only Fruit, Plum Island, Rivendell, Shade of the
    Evening, Shai-Hulud, Shrike, Sitting in the Wing Chair, Solaris, The Color Purple, The
    Overlook. (accent_light is under 3:1 in 7 of them, Pryme's count.)
  - the button fill at rest or hovered (accent / accent_light, 3:1), 18: those of the bar
    below plus Hear Me Roar, Rivendell, The Overlook. A pressed accent_dark under 3:1 (44
    themes) uses the rest fill instead of a lightened dark;
  - the button text (button_text_for_accent's, 4.5:1 on each fill), 15: Alzabo, Blindsight,
    Blood Meridian, Castle Dracula, Crimson Guard, Darlington Hall, Elphaba, Fire and Blood,
    Plum Island, Rivendell, Shade of the Evening, Sitting in the Wing Chair, The Color
    Purple, The Overlook, Winterfell;
  - the bar (accent, 3:1), 15: Alzabo, Blood Meridian, Castle Dracula, Darlington Hall,
    Elphaba, Gormenghast, Not the Only Fruit, Phlegethon, Plum Island, Shade of the Evening,
    Shrike, Sitting in the Wing Chair, Solaris, The Color Purple, Winterfell.
  The fallback keeps the hue, moving toward the theme's text (then black or white).
  `tests/test_file_notice_contrast.py` goes through every theme and cover-art themes built from
  60 solid colours.
- **Database:** the five columns; `db._UPSERT_FILE_NOTICE_SET`, one SQL fragment both upserts
  use; `get_file_notice`, `clear_tag_notice`, `settle_tag_notice`. Book Detail's provider is
  `db.get_file_notice`; "Use file's" saves with `update_book_metadata`/`set_metadata_locks`
  and emits `metadata_saved` (the Library row updates as after an inline edit). A re-read
  while the panel is open, and the end of an edit, ask the database again (with the fade).
  `tests/test_file_notice_db.py`: real tagged MP3s through the real scanner; the `main`
  branch's code (`git archive`) opens the migrated library and re-reads a book.
- **The preview** now raises real notices: tags equal to Pryme's values, locks, tags
  rewritten, a Full scan.

## The preview, as built (2026-12-24, first version; partly superseded by round 2)

Look only, no database or scanner change: `ui/file_notice.py` (the notice and its links),
`BookDetailPanel.set_file_details` / `notify_file_details` / `file_details_provider` (where
the file's values will come from), and `_ElidingLineEdit.set_shown` (a field painting another
version at rest, while its own text stays Pryme's value, so editing always starts from it).
- **The links** measure 48, 39 and 46 px in Open Sans Condensed at 12 px (the tag strip's
  size), in 280 px: the words weren't shortened. Each slot is as wide as its longest text and
  reacts only over the text itself.
- **Long values:** "just before the first difference" is taken as a word or two before it, at
  least 8 characters, as far back as still lets the difference show: a one-letter change at
  the end of the long title reads "…Scripts, Volume 1" / "…Scripts, Volume 2". Starting
  right at the differing word read "…1" / "…2". A single long word backs up 8 characters.
- **The fades** are opacity effects on the notice, the tag strip and "+N more", removed when
  the fade ends. The strip keeps its space while hidden, which is what holds the tabs still.
- **Use file's** in the preview saves through the existing save (`update_book_metadata`,
  `set_metadata_locks`, `metadata_saved`), so the Library shows the values.
- `tests/test_book_detail_file_notice.py`: positions of the cover, the four fields, the
  duration, the strip, the tabs, the tab bar, the notice and its three links, compared across
  every state (arriving, shown, the file's version, mine while comparing, fading out, after),
  with no tags and with two rows. Without the strip keeping its space, it fails.
