footprint-ai for Linux: Ubuntu 24.04 or newer, Debian 13 or newer, and systems
based on them. Download the `.deb` below and open it with your software
installer, or run:

    sudo apt install ./footprint-ai_*_all.deb

It adds the app to the app menu, and the `footprint-ai` command. On other
systems the command runs from a clone:
[see the README](https://github.com/GluonTools/footprint-ai#run-it).

## New in 0.3.0

- A window with all your repositories: the total, each one's numbers, and both
  as everyday things.
- `--track`, `--update-all`, `--overview`: the same from the command line.
- The commit hook leaves your README edits out of the commit.
- The GitHub check compares the numbers, not the wording
  (`uses: GluonTools/footprint-ai@v1`).
- The app says when there is a newer version (its menu can turn it off).
