---
description: "Cards and quotes carry no thick border on one side"
condition:
  - 'border-(?:left|right|inline-start|inline-end)(?:-width)?\s*:\s*(?:[2-9]|[1-9]\d)(?:\.\d+)?px'
  - '\bborder-[lrse]-(?:2|4|8|\[)'
scope: "tool:edit, tool:write"
globs: ["**/*.css", "**/*.scss", "**/*.html", "**/*.tsx", "**/*.jsx", "**/*.vue", "**/*.svelte", "**/*.astro"]
interruptMode: never
repeatMode: after-gap
repeatGap: 5
blocks:
  - border-left: 4px solid var(--accent);
  - className="rounded border-l-4 pl-4"
allows:
  - border: 1px solid var(--line);
  - className="border-l pl-4"
---

This styles one side of a box with a thick border. `rules/ui-design.md` allows a uniform border on all four sides or none; show status or emphasis with a badge, an icon, a heading or a background tint.
