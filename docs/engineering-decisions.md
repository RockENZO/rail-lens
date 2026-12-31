# Engineering decisions and limits

| Decision | Benefit | Cost and control |
|---|---|---|
| Extend FastAPI with [visual_api.register](../backend/workbench/visual_api.py) | Same origin, worker, reviews and reports | In-process locks and cancellation require a single local server |
| Keep [Node](../scripts/engineering-tools.mjs) as the numerical authority | Same bounds and graph semantics as the original demo | Node runtime and process startup per check, six-second timeout |
| Store immutable documents and revision-scoped JSONB link observations | Inspectable source identity and additive upgrades | Review history stores original and latest, with optimistic versioning |
| Use supervised visual identity | Missing and repeated refs cannot silently change wiring | Manual intervention for generic detections, overlapping labels and corrections |
| Separate text and visual rankings | Links stay project scoped and retrieval remains inspectable | No shared image-text vector space or global visual search |
| Load optional models in isolated processes | No Torch dependency for the core server | Cold starts, local disk use and no persistent VLX weight cache in RAM |
| Use deterministic visual routing | Questions and evidence are independently testable | English grammar covers a limited set of tasks |
| Keep example limits in DEMO-A | Offline practice without redistributing manufacturer PDFs | Explicitly select the original revision after document review |

## Release boundary

This is a single-user engineering aid. Keep it on loopback. Database records and downloaded JSON can include proprietary source text. No remote authentication, tenancy, encryption at rest, immutable reviewer identity or backup automation is supplied. The local Compose password is a development default. Upgrading does not drop tables or volumes. Ignore downloaded weights and private artifacts by keeping them outside this tree.

### Priorities for further validation

1. Test repeated components, minuscule text, pin polarity, junctions and real PCB photos against a larger independently annotated corpus. Publish per-layout confidence intervals. Refuse automatic electrical inference until supported by evidence.
2. Harden long-running work with explicit job cancellation, immutable review events, fine-grained access and useful metrics before any shared deployment. Add board-specific applicability and calibration rules if available.
3. Profile cached model workers against fresh subprocesses and test multimodal embeddings, native MLX and specialized OCR with a fixed unseen split. Measure memory across the full process tree and GPU before choosing a serving architecture.
