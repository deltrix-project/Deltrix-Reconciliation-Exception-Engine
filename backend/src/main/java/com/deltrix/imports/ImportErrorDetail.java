package com.deltrix.imports;

public record ImportErrorDetail(
        int rowNumber,
        String field,
        String message
) {
    public static ImportErrorDetail from(ImportError error) {
        return new ImportErrorDetail(
                error.getRowNumber(),
                error.getFieldName(),
                error.getMessage()
        );
    }
}
