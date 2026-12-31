# From pins to possible impact

[parse and build_xml](../backend/workbench/kicad.py) accept bounded UTF-8 KiCad D/E XML, reject DTDs and invalid identities and retain each physical terminal as (ref, pin number, function, role, locator). Net membership is undirected. A missing function prevents direction inference. An unambiguous single power_out with power_in loads, distinct component endpoints and unique function tokens can propose a rail. Review must preserve the XML projection. Name collisions use stable fallback IDs.

~~~mermaid
flowchart LR
 U7[U7 OUT] --> VDD((VDD))
 VDD --> U9[U9 V+]
 U9 -.- ALERT["/ALERT (incidence only)"]
~~~

[engineering-tools.mjs](../scripts/engineering-tools.mjs) builds forward and reverse adjacency lists. [impact](../src/engine.js) performs breadth-first search with a visited map. A first visit records a shortest path in edge count. Reversing the index gives upstream paths. Traversal visits O(V+E) items. Copying every returned path additionally costs their combined length, quadratic on a chain. [cycle](../backend/workbench/visual_tools.py) checks the directed projection using a topological sorter and reports a cycle witness. Cyclic traversal still terminates.

Use GET /api/boards/{id}/trace/U7?direction=downstream. The sensor example returns paths [U7,VDD] and [U7,VDD,U9]. The downstream answer describes exposure. A voltage check evaluates only direct loads of the selected rail. A regulator output needs its own observation. A crossing line, a component class prediction or a shared part number cannot supply an edge.
