-- Add import_errors table for row-level CSV validation errors and decision_note on match_pairs.

CREATE TABLE import_errors (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  batch_id BIGINT NOT NULL,
  `row_number` INT NOT NULL,
  field_name VARCHAR(40) NOT NULL,
  message VARCHAR(300) NOT NULL,
  KEY ix_import_errors_batch (batch_id),
  FOREIGN KEY (batch_id) REFERENCES import_batches(id)
);

ALTER TABLE match_pairs
  ADD COLUMN decision_note VARCHAR(500) NULL;
