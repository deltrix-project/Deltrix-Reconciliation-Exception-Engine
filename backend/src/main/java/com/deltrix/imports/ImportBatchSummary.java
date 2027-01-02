package com.deltrix.imports;

import java.time.Instant;

public record ImportBatchSummary(
        Long importId,
        Long clientId,
        String source,
        String period,
        String fileSha256,
        int rowCount,
        int validRows,
        int errorCount,
        Instant createdAt
) {
    public static ImportBatchSummary from(ImportBatch batch) {
        int validRows = Math.max(0, batch.getRowCount() - batch.getErrorCount());
        return new ImportBatchSummary(
                batch.getId(),
                batch.getClientId(),
                batch.getSource().name(),
                batch.getPeriod(),
                batch.getFileSha256(),
                batch.getRowCount(),
                validRows,
                batch.getErrorCount(),
                batch.getCreatedAt()
        );
    }
}
