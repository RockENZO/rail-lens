# Implementation roadmap

| Milestone | What to verify | Implementation |
| --- | --- | --- |
| 2.1 Intake | Schema validation, public PDF, original image and gated export | [Document intake](document-intake.md) |
| 2.2 Knowledge | Original bytes and evidence persist, queued work finishes or reports an error, exact revisions and pgvector retrieval are reproducible | [Workbench](workbench.md) and [persistence architecture](architecture-workbench.md) |
| 2.3 Copilot | Upload, review, restart, trace, measure, ask, verify and export in one browser session | [Browser test](../ui/e2e/workbench.spec.ts) |
| 2.4 Reliability | Unit, API, browser and independently labeled corpus tests, with actual model results separated from fixtures | [Evaluation](evaluation.md) |
| 2.5 Hardware intelligence | XML incidence, reviewed dependencies, SVG evidence and paired reasoning checks | [Local walkthrough](workbench.md#kicad-xml-walkthrough) and [results](evaluation.md#paired-sensor-study) |
| 3.0 Live Testing | Replayable telemetry, evidence-backed incident analysis, interruption, instrument mocks and export | [Phase record](rail-lens-v3-progress.md) and [runtime limits](performance-v3.md) |
| Candidate follow-up | Multi-reviewer audit, optical extraction for scanned PDFs, re-index across model revisions, and a larger held-out corpus | Prioritize from measured failure modes and required deployment scope |

Keep the original graph and numerical verifier as the compatibility baseline. If electrical modeling expands to junction temperature, transient behavior or additional constraints, introduce explicit input schemas, engineering references and parity tests in their own milestone.
