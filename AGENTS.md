# Project guidance

Minimize custom APIs. Always prefer standard command-line tools when they can do the job. For example, use Git and `gh` (including `gh api`) directly for routine repository work. Reserve custom actions for Galère-specific operations such as card transitions and approval checks.

For GUI changes, add or update the relevant screenshots in the documentation so reviewers can see the new behavior. Use the synthetic browser gallery in `tests/gallery.py` where possible.
