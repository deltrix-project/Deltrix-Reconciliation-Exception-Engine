package com.deltrix.imports;

import com.deltrix.common.Source;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface ImportBatchRepository extends JpaRepository<ImportBatch, Long> {

    Optional<ImportBatch> findByClientIdAndSourceAndPeriodAndFileSha256(
            Long clientId,
            Source source,
            String period,
            String fileSha256
    );

    List<ImportBatch> findAllByOrderByCreatedAtDescIdDesc();

    List<ImportBatch> findByClientIdOrderByCreatedAtDescIdDesc(Long clientId);
}
