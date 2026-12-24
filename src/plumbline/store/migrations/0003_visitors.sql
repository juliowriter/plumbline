-- A keyed hash that changes every day; the address itself is never stored
ALTER TABLE runs ADD COLUMN visitor text;
CREATE INDEX runs_recent ON runs (created_at);
