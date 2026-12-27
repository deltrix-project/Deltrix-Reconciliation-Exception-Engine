-- Initial schema for Deltrix Reconciliation Exception Engine (9 core tables, Section 5.6).

CREATE TABLE users (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  email VARCHAR(160) NOT NULL UNIQUE,
  password_hash VARCHAR(100) NOT NULL,
  role VARCHAR(20) NOT NULL
);

CREATE TABLE clients (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL
);

CREATE TABLE import_batches (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  client_id BIGINT NOT NULL,
  source VARCHAR(10) NOT NULL,
  period CHAR(7) NOT NULL,
  file_sha256 CHAR(64) NOT NULL,
  row_count INT NOT NULL,
  error_count INT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_batch (client_id, source, period, file_sha256),
  FOREIGN KEY (client_id) REFERENCES clients(id)
);

CREATE TABLE source_records (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  batch_id BIGINT NOT NULL,
  row_id INT NOT NULL,
  vendor_raw VARCHAR(60) NOT NULL,
  vendor_norm VARCHAR(60) NOT NULL,
  invoice_raw VARCHAR(60) NOT NULL,
  invoice_norm VARCHAR(60) NOT NULL,
  invoice_date DATE NOT NULL,
  amount DECIMAL(15,2) NOT NULL,
  UNIQUE KEY uq_row (batch_id, row_id),
  KEY ix_match (vendor_norm, invoice_norm),
  FOREIGN KEY (batch_id) REFERENCES import_batches(id)
);

CREATE TABLE reconciliation_runs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  client_id BIGINT NOT NULL,
  period CHAR(7) NOT NULL,
  mode VARCHAR(12) NOT NULL,
  model_version VARCHAR(40),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (client_id) REFERENCES clients(id)
);

CREATE TABLE match_pairs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  run_id BIGINT NOT NULL,
  books_record_id BIGINT NOT NULL,
  supplier_record_id BIGINT NULL,
  score DECIMAL(5,4) NULL,
  zone VARCHAR(10) NOT NULL,
  reasons VARCHAR(400),
  signals JSON,
  decided_by BIGINT NULL,
  decided_at TIMESTAMP NULL,
  FOREIGN KEY (run_id) REFERENCES reconciliation_runs(id),
  FOREIGN KEY (books_record_id) REFERENCES source_records(id),
  FOREIGN KEY (supplier_record_id) REFERENCES source_records(id)
);

CREATE TABLE exceptions (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  client_id BIGINT NOT NULL,
  first_period CHAR(7) NOT NULL,
  cause VARCHAR(30) NOT NULL,
  value_amount DECIMAL(15,2) NOT NULL,
  status VARCHAR(20) NOT NULL,
  owner_id BIGINT NULL,
  due_date DATE NULL,
  record_id BIGINT NOT NULL,
  version INT NOT NULL DEFAULT 0,
  KEY ix_work (client_id, status, due_date),
  FOREIGN KEY (client_id) REFERENCES clients(id),
  FOREIGN KEY (owner_id) REFERENCES users(id),
  FOREIGN KEY (record_id) REFERENCES source_records(id)
);

CREATE TABLE case_events (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  exception_id BIGINT NOT NULL,
  event_type VARCHAR(20) NOT NULL,
  actor_id BIGINT NULL,
  note VARCHAR(500),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (exception_id) REFERENCES exceptions(id)
);

CREATE TABLE settings (
  setting_key VARCHAR(60) PRIMARY KEY,
  setting_value VARCHAR(200) NOT NULL
);
