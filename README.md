# PRISM verification blog

A static site (plain HTML + one CSS file, no build step) about bringing up the PRISM
protocol engine's chromas on silicon prototypes: what broke, which instrument saw it,
what the fix was.  Hosted separately from the design repositories.

- `index.html` - the post list
- `posts/` - one HTML file per post, newest first in the index
- `assets/` - figures (SVG waveforms rendered from Saleae captures) and `assets/photos/`
  for photographs of the bench
- `style.css` - the dark theme

To add a post: copy `posts/2026-12-21-usb-fs-48mhz.html`, keep the `<header class="site">`
block, write, and add an entry at the top of the list in `index.html`.
