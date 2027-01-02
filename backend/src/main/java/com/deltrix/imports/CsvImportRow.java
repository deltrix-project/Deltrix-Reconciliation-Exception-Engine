package com.deltrix.imports;

import java.math.BigDecimal;
import java.time.LocalDate;

public record CsvImportRow(
        int id,
        String vendor,
        String invoice,
        LocalDate date,
        BigDecimal amount
) {
}
