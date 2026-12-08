# Bundled plugins

`git.yazi` and `jump-to-char.yazi` are unmodified copies from
[yazi-rs/plugins](https://github.com/yazi-rs/plugins), revision
`4dc7f1b6458c2578f4494f10d468c68c1082214f` (2026-09-01).
This revision matches Yazi 26.9.1. Each directory includes its original MIT
license and README. Files are bundled so a clone works without a separate
plugin download or upgrading to incompatible HEAD versions.

`vcs-files.yazi` originates from the same revision and retains its MIT license.
It is locally adapted to list changes before the first commit, keep deleted
files selectable, use NUL-delimited paths, and refresh an existing Git changes
view. Renames appear as a deletion and addition so both paths can be reviewed.

`zellij-open.yazi` is this project's Helix and Git tools bridge. Enter / `o`
opens files in Helix; `g x` opens a file diff and `g l` opens optional Lazygit
in reusable floating Zellij panes. Lazygit uses the current directory without
requiring a hovered file.
