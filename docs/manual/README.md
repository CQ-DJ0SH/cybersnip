# Manual sources

The manual is written as HTML (`manual-en.html`, `manual-de.html`, styled by `manual.css`) and printed to PDF with
headless Chrome or Chromium:

    ./build.sh

The script writes `../cybersnip-manual-en.pdf` and `../cybersnip-handbuch-de.pdf`. The pictures are taken from the
other folders of the repository. English is the primary version; the German one follows it section by section.
