# Live Testing architecture

~~~mermaid
flowchart LR
 Sources --> Frames --> Rules --> Journal[(PostgreSQL)]
 Journal --> Socket --> Scope[Live Testing]
 Journal --> Investigation --> Retrieval
 Investigation --> Journal
 Human --> Controls --> Journal
~~~

The static API and Node subprocess remain available for reference checks. A live session snapshots approved direct-load rules once. One frame represents simultaneous voltage, current and ambient channels, with missing values explicit. A journal event carries a version, UUID, session, board, server cursor, timestamp and typed payload. Frames have independent source sequences. Event order follows commits rather than device clocks. Apply additive CREATE TABLE IF NOT EXISTS statements under Store.init's existing transaction lock. No backfill or destructive downgrade. Stop the single writer before changing versions.
