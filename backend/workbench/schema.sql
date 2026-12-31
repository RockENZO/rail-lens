CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id text PRIMARY KEY,
    filename text NOT NULL,
    content bytea NOT NULL,
    sha256 text NOT NULL,
    public_url text,
    supplied_revision text,
    focus_page integer,
    mode text NOT NULL CHECK (mode IN ('offline', 'ollama')),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','ready','failed')),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_until timestamptz,
    error text,
    intake jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reviews (
    document_id text PRIMARY KEY REFERENCES documents(id),
    revision text NOT NULL,
    packet jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS engineering_records (
    document_id text NOT NULL REFERENCES reviews(document_id),
    record_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('component','rail','edge','spec')),
    part text,
    pin text,
    body jsonb NOT NULL,
    PRIMARY KEY (document_id,record_id)
);

CREATE INDEX IF NOT EXISTS exact_spec_idx ON engineering_records(part,pin,document_id)
    WHERE kind='spec';

CREATE TABLE IF NOT EXISTS component_pins (
    document_id text NOT NULL,
    component_id text NOT NULL,
    name text NOT NULL,
    PRIMARY KEY (document_id,component_id,name),
    FOREIGN KEY (document_id,component_id) REFERENCES engineering_records(document_id,record_id)
);

CREATE TABLE IF NOT EXISTS chunks (
    document_id text NOT NULL REFERENCES documents(id),
    ordinal integer NOT NULL,
    page integer NOT NULL,
    region jsonb,
    body text NOT NULL,
    lexical tsvector GENERATED ALWAYS AS (to_tsvector('simple', body)) STORED,
    embedding vector,
    embedding_model text NOT NULL,
    PRIMARY KEY (document_id,ordinal)
);

CREATE INDEX IF NOT EXISTS chunks_lexical_idx ON chunks USING gin(lexical);

CREATE TABLE IF NOT EXISTS measurement_files (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    board_id text NOT NULL REFERENCES reviews(document_id),
    filename text NOT NULL,
    content bytea NOT NULL,
    sha256 text NOT NULL
);

CREATE TABLE IF NOT EXISTS measurements (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    board_id text NOT NULL REFERENCES reviews(document_id),
    file_id bigint REFERENCES measurement_files(id),
    rail text NOT NULL,
    voltage text,
    unit text CHECK (unit IN ('V','mV')),
    ambient_c double precision,
    sample_label text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    board_id text NOT NULL REFERENCES reviews(document_id),
    body jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE measurements ADD COLUMN IF NOT EXISTS file_id bigint REFERENCES measurement_files(id);

-- v3. Immutable source ids scope each overlay to one drawing and board revision.
CREATE TABLE IF NOT EXISTS visual_links (
    board_id text NOT NULL REFERENCES reviews(document_id),
    image_id text NOT NULL REFERENCES documents(id),
    region_id text NOT NULL,
    target text,
    body jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(board_id,image_id,region_id),
    FOREIGN KEY(board_id,target) REFERENCES engineering_records(document_id,record_id)
);
CREATE TABLE IF NOT EXISTS board_bom (
    board_id text NOT NULL REFERENCES reviews(document_id),
    ref text NOT NULL,
    part text NOT NULL,
    role text NOT NULL,
    sha256 text NOT NULL,
    PRIMARY KEY(board_id,ref),
    FOREIGN KEY(board_id,ref) REFERENCES engineering_records(document_id,record_id)
);
CREATE INDEX IF NOT EXISTS document_hash_idx ON documents(sha256);

CREATE TABLE IF NOT EXISTS live_sessions (
 id uuid PRIMARY KEY, board_id text NOT NULL REFERENCES reviews(document_id),
 config jsonb NOT NULL, rules jsonb NOT NULL, state jsonb NOT NULL,
 created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_events (
 session_id uuid NOT NULL REFERENCES live_sessions(id),
 cursor bigint NOT NULL, kind text NOT NULL, body jsonb NOT NULL,
 PRIMARY KEY(session_id,cursor)
);
CREATE INDEX IF NOT EXISTS live_by_kind ON live_events(session_id,kind,cursor);
