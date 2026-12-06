# Contributing

New here? Start with the [tutorial](docs/tutorial-your-municipality.md) (run HeatTwin3D for your own
municipality) and the issues labelled
[good first issue](https://github.com/reza-geospatial/heattwin3d/issues?q=is%3Aopen+label%3A%22good+first+issue%22).
Questions are welcome in English or German. Please follow the [code of conduct](CODE_OF_CONDUCT.md).

Issues and pull requests are welcome – especially test data from other municipalities (XPlanGML plans, LoD2
tiles from other German states), corrections of German regulatory rules, and viewer improvements.

* Run `pytest -q` before opening a pull request; outputs must stay at 0 errors / 0 warnings in the Khronos
  glTF-Validator and the 3d-tiles-validator (`tools/validate.mjs`).
* Every derived value needs provenance: fill `source`, `confidence` and `data_gap`; put assumptions into the
  `heattwin3d/params/*.json` files, never as constants in code.
* Real data: only openly licensed data sets; keep the licence attribution in the output.

* Documentation: the site is built from `docs/` with MkDocs (`pip install "mkdocs<2" mkdocs-material`,
  `mkdocs serve`) and published to GitHub Pages by `.github/workflows/pages.yml`.
* Releases: a tag `v*` publishes to PyPI and creates a GitHub release; Zenodo archives each GitHub release
  with a DOI (metadata in `.zenodo.json`, citation in `CITATION.cff`).
