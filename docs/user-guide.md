# User guide

The page is made for laptop and desktop screens.

## 1. Load the three files

![The start page](../Screenshots/01-start.png)

1. **Type sheet.** Pick **Internal**, **External** or **Both**, then load the client's typical-support PDF. The tool reads every type on it once and remembers the sheet for next time.
2. **Client list.** Load the client's Excel list of tag numbers and their types (columns such as Tag Number, Type, Sheet, Deck, Comments).
3. **Drawings.** Choose the folder of DWGs (one per tag), or single files. Then click **Run check**.

**Internal and external tags in one list.** Choose **Both** and load both PDFs. The client list must then say, for every tag, which sheet it belongs to. Use a column named **Sheet** (or Int/Ext, Internal/External, Class) with Internal or External; INT, EXT, I and E work too.
- **Nothing is guessed.** If the column is missing, or a tag (other than UNIQUE ones) has no value, the panel says so and **Run check** stays off. **Download the list with a Sheet column to fill in** gives back your list with the column added as a drop-down, and the rows still to fill highlighted.
- **Each tag is checked against its own sheet.** If its drawing fits the other sheet instead, the tag is flagged **Wrong sheet** and isn't measured.
- **Each sheet gets its own report.** Only the reports for sheets that have tags are offered.

**Add to an existing report**, under the Run button, merges this batch into a report you already have: rows for these tags are replaced, all other rows are kept.

To remove a file, click the **×** next to its name. **Clear all** removes everything after one confirmation.

## 2. Read the results

![Results](../Screenshots/02-results.png)

The headline says how many tags were measured and how many need a look. The tiles above the table filter it: Matches, Type mismatch, Tags to check, No drawing, and so on.

| Result | Meaning | In the client report? |
|---|---|---|
| Matches | The drawing matches its type on the sheet; its sides were measured | Yes |
| Type mismatch | The drawing matches a different type exactly | Yes, under the drawing's type |
| Not an exact match | The channels match the type, but something differs: plates, or a side whose edges aren't in the drawing | No: review |
| Shape not recognised | No type on the sheet has the drawing's channels | No: review |
| Type not on the sheet | The client list names a type the PDF doesn't have | No: manual work |
| No drawing | A tag in the list has no DWG in the folder | No |
| Not in the list | A DWG whose tag isn't in the client list | No |
| Unique, skipped | `UNIQUE` tags are not typical supports and aren't checked | No |

If the drawings and the list don't belong together (for example, different project codes), the page says so plainly instead of reporting every tag as missing.

**Wrong type sheet?** If fewer than half the drawings are the type the list gives them, the page checks them against the other sheet and offers **Check again with the Internal (or External) sheet** in one click.

### A tag's detail

![A tag's detail](../Screenshots/03-tag-detail.png)

Click any row. A window shows:
- the measured sides as dimension lines;
- the drawing, with each measured side drawn on it;
- the type's picture from the sheet (and the listed type's, when they differ).

**How it was checked** lists the exact values and what confirmed each one. **Previous tag** and **Next tag** (or ← and →) move through the table as filtered. **Open in its own window** puts the tag in a separate browser window, to keep beside the results or on a second screen. It follows the table's filter and search.

**Open** (or **Open drawing**) opens the DWG in AutoCAD or TrueView. It is a read-only copy; the window shows where the original is.

## 3. Review the held-back tags

The **Tags to check** panel groups the held-back tags by type and reason, for example "Values not confirmed by the drawing's own dimensions". Open a group: it opens on a page of its own.

### Check and confirm

![A group of tags to check](../Screenshots/04-review-group.png)

Every tag of the group is shown with its drawing and lengths, beside the type on the sheet. Untick any that look wrong, then **Confirm into the report**. **Mark as unique** takes a tag out of the count, now and in later checks.

### Mark the sides

![Mark the sides](../Screenshots/05-mark-the-sides.png)

The type sheet and the drawing side by side, one tag at a time:
- **Click two points** on the drawing, then type the letter (A, B, C…) and press **Enter**. **Tab** switches between measuring across and up and down; **Esc** picks again. Each side gets its own colour, with its end points marked.
- **Point at a letter** in the footer to light it up on the sheet and see the tool's own length on the drawing.
- **Enter** with nothing open confirms the tag as shown and opens the next one.
- **Which type?** If the drawing could be more than one type (the listed type, the drawing's match, others its channels fit), pick one. The drawing is measured as that type, and confirming puts the tag in the report as that type.
- The first tag of a type marked by hand **teaches** the type. The other held-back tags of the type are measured again that way. **Forget what was taught** undoes it.
- **Advanced** lines the drawing's views up with the sheet's by hand (which view is which, mirrored, flipped or turned).

**Confirm all.** After five tags in a row are confirmed as the tool measured them, without correcting a side, **Confirm the remaining N tags** unlocks. It needs two clicks. It confirms only tags whose drawing fits the type and has a value for every letter. The others stay for a look, each with the reason.

### Fixed by auto confirm

![Fixed by auto confirm](../Screenshots/06-auto-confirmed.png)

Tags confirmed with Confirm all are marked **Auto confirmed** and get their own tab. They are greyed out but still open: **Review it** (or a click on the drawing) opens the tag; Enter keeps it and moves to the next auto-confirmed tag. In the downloaded report, these tags are marked in the **FIXED IN REVIEW** column ("confirmed with Confirm all, not looked at one by one") and highlighted, so they can be checked later.

### Turn or mirror the sheet

![The sheet turned to lie as the drawing does](../Screenshots/07-sheet-turned.png)

When the sheet's picture lies differently from the drawing, use the buttons in the corner of any sheet picture: turn anticlockwise, turn clockwise, mirror left to right, flip upside down, and ✕ to go back. Only the structure moves; the writing is laid over it the right way up. The choice is kept for that sheet and type, and every picture of it follows, in every window.

## 4. Download

Type the report name above the download buttons, then:
- **Download Excel** or **Download .ods**: `Sheet1` in the client's layout (TAG NUMBER, TYPE, A–Z), plus a `QC` sheet with every tag's result, exact values and what confirmed each one. Tags fixed in the review are listed in a **FIXED IN REVIEW** column after Z, easy to delete before sending.
- **Download the client list with comments**: a copy of the client list with the Comments column filled in for every tag that needs manual work.

## The type sheets page

![The type sheets page](../Screenshots/08-type-sheets.png)

**View the types**, in the Type sheet panel, shows every type on the sheet as a card: its picture, its sides, its fittings, and whether the tool measures it automatically or it is done by hand, with the reason. **Both** puts the two sheets in facing columns by type number. Look-alike types, which a drawing can't tell apart, are named on each card.

## In an old browser

![The notice in an old browser](../Screenshots/09-old-browser.png)

In a browser older than about Chrome or Edge 111, Firefox 113 or Safari 16.4, every page shows this notice instead of the tool, with the steps to update the browser being used. Update it and reload the page. On a work computer, IT may need to do the update.

## When the client revises the type sheet

Nothing about any type is built into the tool. Load the revised PDF, run the batch again (drawings are cached, so it takes seconds), and open **View the types** to see whether every letter of the revised types could be read. Types the tool can't read show "Can't read …", and their tags go to manual work.
