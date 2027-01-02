package com.deltrix.imports;

public record ImportUploadResult(
        Long importId,
        int rowCount,
        int validRows,
        int errorCount,
        boolean duplicate
) {
}
