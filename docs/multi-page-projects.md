# Multi-page projects

One project, several pages (variants): for example the same jar labels in
three shapes. You pick a page in the project page (a grid of thumbnails with
titles), print only that page, and cut it. A job without `pages` is one page.

## How to make a multi-page project

Write one folder with a `job.json` whose `pages` list has one entry per page:
`{id, title, description, cut, print, print_page, preview, paper, stickers,
steps, marks_in}`. Optional `group` / `group_title` (text) put pages in a group, for example one letter's sheets in
`vevor-crafts letters`: the project page then shows a button per group above the page grid and the
grid lists the picked group's pages; pages without a group show all together as before. Ids match `[A-Za-z0-9][A-Za-z0-9._-]*` and are unique. Every
key of a page overrides the same key of the job, so the job holds what is
shared (name, description, paper, steps) and a page holds its own files, which
are named relative to the folder (usually `pages/<id>/cut.svg`, `print.pdf`,
`preview.png`; nothing may point outside the folder). Printing sends only the
selected page: give each page its own `print.pdf`, or point several pages at
one PDF and set `print_page` (1-based; `lp -o page-ranges=N`). In code use
`stickers.job.write_project(folder, name, [(id, title, placed, description)])`
(each page passes the usual hard checks), or `vevor-stickers jars ITEMS
--styles classic,pill,chamfer,art` (one page per style, and per sheet when the
labels need more than one; add a style in `jarlabels.STYLES` and
`shape_points`). To wrap sheets you already made, `vevor-stickers combine
JOB_ID... --name N --slug S` copies them into pages and leaves the originals.
Safety is per page: loading a page resets the registration, and the cut
confirm names job, page and paper (`cut_key` ends in `|<page id>`).

The project page can also print the picked group, everything not yet printed, or all pages (in paper
order, one `lp` job per paper with a stop between), and keeps a printed and a cut date per page in
`pnc-state.json` inside the job folder (badges on the page picker). A page with `print_duplex` (and the
job's `duplex: long|short`) prints that PDF on both sides. See [duplex-and-printing.md](duplex-and-printing.md).

![library card](img/pnc-phone/09-library-multipage-card-390.png)
![page picker](img/pnc-phone/10-page-picker-390.png)
