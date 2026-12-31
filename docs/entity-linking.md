# Linking visual observations and electrical records

The stable component key is (approved board document ID, component ID). The source carries a revision. Duplicate names on another board never share a link. [context](../backend/workbench/entities.py) requires a completed raster intake and exact revision equality. A human still has to choose the correct drawing when several boards have revision A.

[resolve](../backend/workbench/entities.py) compares case-folded whole labels with reviewed IDs first and then part numbers or visible names. It counts repeated labels and retains every candidate. For an otherwise unresolved box, persist can propose IDs from contained token centers. Multiple alternatives stay ambiguous. The software never merges coincident objects. The user can confirm multiple views of one component. A detector's confidence belongs to the original observation and is cleared on correction.

POST /api/visual/project with board_id and image_id returns entities, BOM roles, terminal-to-net incidence, directed edges, measurements and regions. For U9, terminal 2 is V+ on VDD. Filter readings by that rail, then resolve approved PDF rows by the exact TMP116 and V+ pair. The inspector calls GET /api/specifications with part and optional revision. This join avoids copying specifications or readings into mutable component records.

## Write path

POST /api/visual/review accepts the following fields for an existing proposal.

~~~json
{"board_id":"BOARD","image_id":"IMAGE","region_id":"REGION","version":1,"target":"U9","reviewer":"QA","region":{"left":0.73,"top":0.22,"right":0.97,"bottom":0.79}}
~~~

A null target rejects it. Omit region_id and use version 0 to create a manually drawn region. Board locking serializes updates. A stale version returns 409. Re-running a detector with identical output preserves a reviewed region. Original observation, latest correction and reviewer are retained. Full historical auditing is outside this schema.

BOM imports validate every row before committing. A wrong part, duplicate reference, conflicting role or different revision fails the batch. A role is a user annotation from a specific CSV hash. Direction still requires the approved topology. [Boundary tests](../tests/test_visual.py) cover duplicate labels, stale writes, mismatches, unit conversion and unknown targets.
