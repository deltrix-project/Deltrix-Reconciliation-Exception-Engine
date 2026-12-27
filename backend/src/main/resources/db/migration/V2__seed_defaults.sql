-- Seed default settings (Section 5.7), a sample client, and two dev users.

INSERT INTO settings (setting_key, setting_value) VALUES
  ('match_tolerance', '1.00'),
  ('zone_accept', '0.90'),
  ('zone_reject', '0.30'),
  ('due_days_default', '7'),
  ('due_days_by_cause', '{"ID_TYPO":2,"MISSING_IN_SUPPLIER_DATA":7,"MISSING_IN_BOOKS":3,"AMOUNT_GAP":5}');

INSERT INTO clients (name) VALUES
  ('Acme Retail Ltd');

INSERT INTO users (email, password_hash, role) VALUES
  ('preparer@deltrix.local', '$2a$10$aKJTQEfwCRKjYjh4gZTP/u5IDLxgwZiw2392nUvnncwnugK/hKG6q', 'PREPARER'),
  ('reviewer@deltrix.local', '$2a$10$y8bDEnZmOHrWt6wCgiVBtuLUqhk8S7QQw.Nwj0yZR6E67YkN22koS', 'REVIEWER');
