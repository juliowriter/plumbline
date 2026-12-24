-- The steps a running review has finished, for the waiting page
ALTER TABLE runs ADD COLUMN progress text[] NOT NULL DEFAULT '{}';
