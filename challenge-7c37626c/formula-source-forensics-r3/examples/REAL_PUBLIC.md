# Real public XML regression fixture

`real_public/plos-pone-0254749-excerpt.xml.txt` is a **real-public-source excerpt, not an official case or prepared answer**. It contains the `table-wrap` with source ID `pone.0254749.t001` and the display formula with source ID `pone.0254749.e012`, copied from the publisher JATS for PLOS ONE DOI [10.1371/journal.pone.0254749](https://doi.org/10.1371/journal.pone.0254749), under a new minimal `article/body` wrapper.

The parent snapshot used for the excerpt has SHA-256 `7b490b56e62f27969ad4da547fd9d342c32075270355fe332afabe0046e7ab27`. The excerpt preserves the selected XML subtrees but is not represented as the complete publisher document; consequently, its XPaths are local to the excerpt. It tests external JATS DOCTYPE handling, MathML extraction, formula-container labels, and source IDs on real publisher markup. Numeric values used elsewhere in the tests are synthetic witnesses, not reported paper results.
