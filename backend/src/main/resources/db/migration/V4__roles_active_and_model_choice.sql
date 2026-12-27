-- Add active flag on users, model_choice on reconciliation_runs, and seed ADMIN and MANAGER demo accounts.

ALTER TABLE users
  ADD COLUMN active BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE reconciliation_runs
  MODIFY COLUMN model_version VARCHAR(80) NULL,
  ADD COLUMN model_choice VARCHAR(60) NULL;

INSERT IGNORE INTO users (email, password_hash, role, active) VALUES
  ('admin@deltrix.local', '$2a$10$aKJTQEfwCRKjYjh4gZTP/u5IDLxgwZiw2392nUvnncwnugK/hKG6q', 'ADMIN', TRUE),
  ('manager@deltrix.local', '$2a$10$y8bDEnZmOHrWt6wCgiVBtuLUqhk8S7QQw.Nwj0yZR6E67YkN22koS', 'MANAGER', TRUE);
