# Contributing

Issues and pull requests are welcome – especially test data from other municipalities (XPlanGML plans, LoD2
tiles from other German states), corrections of German regulatory rules, and viewer improvements.

* Run `pytest -q` before opening a pull request; outputs must stay at 0 errors / 0 warnings in the Khronos
  glTF-Validator and the 3d-tiles-validator (`tools/validate.mjs`).
* Every derived value needs provenance: fill `source`, `confidence` and `data_gap`; put assumptions into the
  `heattwin3d/params/*.json` files, never as constants in code.
* Real data: only openly licensed data sets; keep the licence attribution in the output.
