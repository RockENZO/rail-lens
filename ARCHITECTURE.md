# Architecture

Rail Lens answers a narrow engineering question: Which devices depend on a power rail, and do a bench voltage and ambient condition satisfy the referenced limits?

```mermaid
flowchart LR
    A["Reviewed topology JSON"] --> G["Directed power graph"]
    B["Reviewed datasheet rows"] --> S["Part / pin specification index"]
    M["Bench voltage + ambient temperature"] --> V["Deterministic verifier"]
    S --> V
    G --> V
    G --> T["Downstream paths"]
    V --> R["Review with evidence"]
    T --> R
```

| Boundary | Contract | Why |
| --- | --- | --- |
| Topology | Versioned JSON with rail/component nodes and directional edges carrying a pin name | Separate electrical identity from visual layout. The canvas consumes the same edges as the graph. |
| Specifications | An explicitly mapped, comma-delimited table keyed by part and pin, with an optional ambient interval, document revision and page link | Keep units, conditions and provenance attached to each row. The compact demo adapter expects one row per line and fields without embedded commas. |
| Verification | Inclusive integer-millivolt comparisons against the board window and reviewed, applicable device rows | Conversion has 1 mV resolution. Unknown covers absent measurements, missing specs or absent/out-of-domain conditions. A voltage passes a device check if at least one row valid at the supplied temperature contains it. |
| Explanation | Structured output with individual statuses, evidence, and one shortest path to each reachable node | A failed board window and a passing component check can coexist. A dependency path alone does not reveal actual downstream voltage or identify a fault cause. |

## Walkthrough

The sensor shares its supply with the logic buffer. At 1750 mV and 25 °C, both supply checks pass. At 85 °C, the measured voltage remains inside the board window and the buffer limit but falls below the applicable sensor minimum. With no ambient reading the sensor result is unknown. Selecting the input rail traces through the regulator to both loads, while the verifier checks only the regulator input. The input measurement cannot be copied across an LDO.

## Decisions and next steps

- **Arrays and indexes.** An adjacency index plus breadth-first traversal suffices for one board, and visited nodes prevent infinite traversal. A part/pin index provides an exact join. Persistent SQL would help when specifications have multiple revisions and reviewer identities. A graph database would become useful for querying many revisions across boards.
- **Trust.** The shipped topology and datasheet excerpts are curated. The [local document intake](docs/document-intake.md) extracts candidates from PDFs and diagram images. It preserves source regions and admits reviewed records to the verifier through a separate adapter. Semantic retrieval could help find relevant pages, but the exact join and numeric comparison should remain independent of generated text.
- **Evaluation.** Add held-out, human-checked diagram and table examples for edge direction, part/pin identity, parameter units and citation correctness. Score those independently from the deterministic validation tests. This demo validates the reviewed-input path only.
- **Electrical limits.** This is a power dependency graph and a DC voltage checker. It does not model regulator dropout, ripple, timing, dynamic loads, measurement uncertainty or electrical safety. The topology is an illustration and omits necessary schematic details.

## Code map

- [Board data](data/board.json) and [referenced datasheet rows](data/specs.csv)
- [Deterministic engine](src/engine.js) and [browser UI](src/app.js)
- [Regression tests](test/engine.test.js)

## Persistent workbench

See [workbench architecture](docs/architecture-workbench.md) for original-file storage, retrieval, the model tool boundary, and browser data flow.
