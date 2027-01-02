package com.deltrix.imports;

import org.junit.jupiter.api.Test;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class StrictCsvParserTest {

    @Test
    void parseValidCsvWithBomAndMixedCaseHeaders() throws IOException {
        String csv = "\uFEFFID,Vendor,INVOICE,Date,Amount\n" +
                     "101, Acme Corp , inv-2026/01 ,2026-12-28,250.5\n" +
                     "102,Beta Ltd,INV-2026/02,2026-12-29,99.99\n";

        ByteArrayInputStream input = new ByteArrayInputStream(csv.getBytes(StandardCharsets.UTF_8));
        List<CsvImportRow> rows = StrictCsvParser.parse(input);

        assertEquals(2, rows.size());

        CsvImportRow first = rows.get(0);
        assertEquals(101, first.id());
        assertEquals("ACME CORP", first.vendor());
        assertEquals("INV202601", first.invoice());
        assertEquals(LocalDate.of(2026, 12, 28), first.date());
        assertEquals(new BigDecimal("250.50"), first.amount());
    }

    @Test
    void parseSupportsReorderedHeaders() throws IOException {
        String csv = "amount,date,invoice,vendor,id\n" +
                     "15.00,2026-12-28,INV9,Vendor A,5\n";

        List<CsvImportRow> rows = StrictCsvParser.parse(csv);
        assertEquals(1, rows.size());
        assertEquals(5, rows.get(0).id());
        assertEquals("VENDOR A", rows.get(0).vendor());
    }

    @Test
    void parseAllowsHeaderOnlyFileAndReturnsEmptyList() throws IOException {
        String csv = "id,vendor,invoice,date,amount\n";
        List<CsvImportRow> rows = StrictCsvParser.parse(csv);
        assertTrue(rows.isEmpty());
    }

    @Test
    void parseRejectsEmptyInput() {
        assertThrows(IllegalArgumentException.class, () -> StrictCsvParser.parse("   \n  "));
    }

    @Test
    void parseRejectsMissingRequiredHeader() {
        String csv = "id,vendor,invoice,date\n1,Acme,INV1,2026-12-28\n";
        assertThrows(IllegalArgumentException.class, () -> StrictCsvParser.parse(csv));
    }

    @Test
    void parseRejectsExtraUnexpectedHeader() {
        String csv = "id,vendor,invoice,date,amount,notes\n1,Acme,INV1,2026-12-28,10.00,extra\n";
        IllegalArgumentException ex = assertThrows(
                IllegalArgumentException.class,
                () -> StrictCsvParser.parse(csv)
        );
        assertTrue(ex.getMessage().contains("Expected exactly 5 columns"));
    }

    @Test
    void parseRejectsDuplicateIdsWithinFile() {
        String csv = "id,vendor,invoice,date,amount\n" +
                     "10,Acme,INV1,2026-12-28,10.00\n" +
                     "10,Beta,INV2,2026-12-28,20.00\n";

        IllegalArgumentException ex = assertThrows(
                IllegalArgumentException.class,
                () -> StrictCsvParser.parse(csv)
        );
        assertTrue(ex.getMessage().contains("Row 3"));
        assertTrue(ex.getMessage().contains("Duplicate ID: 10"));
    }

    @Test
    void parseRejectsMalformedRowColumnCount() {
        String csv = "id,vendor,invoice,date,amount\n" +
                     "10,Acme,INV1,2026-12-28\n";

        IllegalArgumentException ex = assertThrows(
                IllegalArgumentException.class,
                () -> StrictCsvParser.parse(csv)
        );
        assertTrue(ex.getMessage().contains("Row 2"));
    }

    @Test
    void parseWrapsNormalizerErrorsWithRowNumber() {
        String csv = "id,vendor,invoice,date,amount\n" +
                     "10,Acme,INV1,2026-02-30,10.00\n";

        IllegalArgumentException ex = assertThrows(
                IllegalArgumentException.class,
                () -> StrictCsvParser.parse(csv)
        );
        assertTrue(ex.getMessage().contains("Row 2"));
    }
}
