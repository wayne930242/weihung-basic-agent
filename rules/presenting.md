# Presenting to the user

The user does not read code diffs; describe a change instead.

When an answer has several parts, compares options, or needs the user's confirmation, write one Markdown page at `/tmp/<task>-<topic>.md` and open it with `show_doc` and `view: "page"`; the chat then gives the conclusion in a line or two.
The page renders in the user's default browser with a built-in style, so write plain Markdown and no CSS or scripts. `show_doc`'s description lists the blocks a page supports; pick the one that fits the content. Draw a diagram instead of describing a flow in prose.
Check that the page really opened before you say it is on screen; `show_doc` and `open` can succeed without showing it.
Lay out every `mermaid` diagram vertically (`flowchart TD`, `stateDiagram-v2` with `direction TB`), never `LR`: a wide diagram shrinks to fit the page and becomes unreadable. Split a long chain into subgraphs or several diagrams rather than turning it sideways.
Put `answering` views on that page; use `cards` or `table` for read-only comparisons.
Put the conclusion first.
For a database or architecture decision (schema, system structure, data restore), give each option's pros and cons in plain words and a recommendation; other decisions stay one short question with a recommendation.

A report of finished work lists what is left in two kinds only, each with its reason: not done yet (pending work) and chosen not to do. Something you checked and found correct as it is goes in neither; leave it out, or say in one line that it is correct behavior, so the user never reads it as missed work.

Show evidence per decision (screenshots, contact sheets, numbers); copy assets beside the page since it cannot load from parent directories or other sites. Reserve `options` for a standalone pick that sends immediately; never ask twice.
For several decisions, any multiselect or a choice after comparison, end with one `form`: one `single` or `multi` question per decision, trade-offs in each choice’s `note`, preferred choices marked `recommended`. Form answers and feedback panel comments arrive as messages. Use `ask_user_question` for one short single-choice question without a page.

A page is for reading. When the user must edit a document and `show_doc`'s edit view fails, open `nvim <path>` through `robot_hand` instead.

Before handing over a command that runs a script, list in chat, step by step, what the script does; the `robot_hand` reason covers the same steps. Name the connection and target, each `SELECT` and `UPDATE` with its table, columns and conditions, the safety checks (expected count, rollback), and every file it writes or overwrites. The user refuses a script whose actions are not spelled out.

Adapted from HumanLayer's [show-me](https://github.com/humanlayer/skills/tree/main/plugins/show-me) (MIT, © 2026 HumanLayer).
