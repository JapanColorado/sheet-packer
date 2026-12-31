# Sheet Packer

Sheet Packer is a small desktop app for getting the important parts of several documents onto as few printed pages as possible. You add PDFs, images or text files, draw boxes around the parts worth keeping, and it shrinks and arranges them onto sheets without letting the text get too small to read.

It was made for printing account recovery codes: a handful of mostly empty pages from different services become one sheet of paper.

## Installing

It runs on Linux and needs [pixi](https://pixi.sh).

```sh
git clone https://github.com/JapanColorado/sheet-packer.git
cd sheet-packer
pixi install
./packaging/install.sh
```

`packaging/install.sh` adds a launcher for the current user. Run it again if the folder moves: it points the launcher at the new place and rebuilds the pixi environment, which doesn't survive a move.

## Starting it

- **App menu:** search for "Sheet Packer".
- **File manager:** select PDFs, images or text files, then Open With > Sheet Packer.
- **Terminal:** `pixi run --manifest-path /path/to/sheet-packer/pixi.toml sheet-packer [files or folders]`, with absolute paths for the files.

## Using it

1. **Files (left):** add files or a folder, or drop them onto the window. Files can come from different folders.
2. **Page (middle):** each page starts with a suggested box around its content. Drag to draw more boxes, drag a box to move it, drag its handles to resize it. A page with no boxes is left out.
3. **Sheets (right):** a live preview of the packed sheets, with each box's scale and the printed size of its smallest text. Save PDF writes the file and checks it.

Files with more than 20 pages start with every page left out.

| Key (page area) | Action |
| --- | --- |
| Page Down, Enter | Next page |
| Page Up, Backspace | Previous page |
| Delete | Remove the selected box |
| R | Put back the suggested box |
| C | Clear the page (leave it out) |

## Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| Paper | Letter | Letter, A4 or Legal; portrait or landscape is chosen automatically |
| Margin | 0.5 in | Unprintable margin on every side |
| Smallest text | 8 pt | No box is shrunk so far that its smallest text prints below this |
| File name above each box | on | Caption each box with its file name |
| Store pictures only | off | Place boxes as 300 dpi pictures, so nothing outside a box is stored in the saved PDF |

## Notes

- Small print inside a box (a footer, say) keeps the whole box large. Leave it outside the box.
- Staying legible comes before saving sheets, and saving sheets comes before larger print.
- Boxes with no measurable text (scans, pictures) are never shrunk below half size. A picture's full size is taken as 150 pixels per inch.
- Unless "Store pictures only" is on, the saved PDF keeps each source page whole inside the file and only shows the boxed part. The hidden part can still be extracted from the PDF.
- On saving, each placed box is rendered and compared with its source, and any difference is reported.
- Saved PDFs are readable only by you, and are never taken as input again.

## Where things are kept

| What | Where |
| --- | --- |
| Boxes drawn on each file (paths and coordinates only) | `~/.local/share/sheet-packer/boxes.json` |
| Settings and window size | `~/.config/sheet-packer/` |

Boxes come back when a file is added again, unless the file has changed since.

## Tests

```sh
pixi run test
```

## License

AGPL-3.0. See [LICENSE](LICENSE). The app uses [PyMuPDF](https://pymupdf.readthedocs.io), which is also AGPL-licensed.
