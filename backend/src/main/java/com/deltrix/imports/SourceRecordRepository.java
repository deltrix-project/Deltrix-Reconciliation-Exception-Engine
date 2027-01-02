package com.deltrix.imports;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface SourceRecordRepository extends JpaRepository<SourceRecord, Long> {

    List<SourceRecord> findByBatchIdOrderByRowIdAsc(Long batchId);
}
