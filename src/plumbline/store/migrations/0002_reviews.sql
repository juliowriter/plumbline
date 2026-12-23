ALTER TABLE runs
    ADD COLUMN version  text,
    ADD COLUMN private  boolean NOT NULL DEFAULT false,
    ADD COLUMN score    int CHECK (score BETWEEN 0 AND 100),
    ADD COLUMN scores   jsonb,
    ADD COLUMN ratings  jsonb,
    ADD COLUMN summary  text,
    ADD COLUMN fixes    jsonb,
    ADD COLUMN usage    jsonb,
    ADD COLUMN cost_usd numeric(10, 6),
    ADD COLUMN report   text;

CREATE INDEX runs_saved ON runs (lower(repo), commit_sha, version) WHERE status = 'done';

CREATE TABLE findings (
    id        bigserial PRIMARY KEY,
    run_id    uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    category  text NOT NULL,
    criterion text NOT NULL,
    kind      text NOT NULL CHECK (kind IN ('strength', 'problem')),
    title     text NOT NULL,
    detail    text NOT NULL,
    evidence  jsonb NOT NULL
);
CREATE INDEX findings_run ON findings (run_id);

-- run_id is NULL for the shared guides
CREATE TABLE chunks (
    id         bigserial PRIMARY KEY,
    run_id     uuid REFERENCES runs ON DELETE CASCADE,
    path       text NOT NULL,
    start_line int NOT NULL,
    text       text NOT NULL,
    embedding  vector(1024) NOT NULL,
    words      tsvector GENERATED ALWAYS AS (to_tsvector('simple', path || ' ' || text)) STORED
);
CREATE INDEX chunks_run ON chunks (run_id);
