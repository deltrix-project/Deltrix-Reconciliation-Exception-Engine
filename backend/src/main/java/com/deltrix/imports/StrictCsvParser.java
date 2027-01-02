package com.deltrix.imports;

import org.apache.commons.csv.CSVFormat;
import org.apache.commons.csv.CSVParser;
import org.apache.commons.csv.CSVRecord;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.Reader;
import java.io.StringReader;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

public final class StrictCsvParser {

    private static final int EXPECTED_COLUMN_COUNT = 5;

    private StrictCsvParser() {
    }

    public static List<CsvImportRow> parse(InputStream inputStream) throws IOException {
        if (inputStream == null) {
            throw new IllegalArgumentException("CSV input stream is required");
        }
        try (Reader reader = new BufferedReader(new InputStreamReader(inputStream, StandardCharsets.UTF_8))) {
            return parse(reader);
        }
    }

    public static List<CsvImportRow> parse(String csvContent) throws IOException {
        if (csvContent == null) {
            throw new IllegalArgumentException("CSV content is required");
        }
        try (Reader reader = new StringReader(csvContent)) {
            return parse(reader);
        }
    }

    public static List<CsvImportRow> parse(Reader reader) throws IOException {
        if (reader == null) {
            throw new IllegalArgumentException("CSV reader is required");
        }

        CSVFormat format = CSVFormat.DEFAULT.builder()
                .setIgnoreEmptyLines(true)
                .setTrim(false)
                .build();

        try (CSVParser parser = new CSVParser(reader, format)) {
            var iterator = parser.iterator();
            if (!iterator.hasNext()) {
                throw new IllegalArgumentException("CSV header row is required");
            }

            CSVRecord headerRecord = iterator.next();
            List<String> rawHeaders = headerRecord.toList();
            List<String> normalizedHeaders = Normalizer.validateHeaders(rawHeaders);

            if (normalizedHeaders.size() != EXPECTED_COLUMN_COUNT) {
                throw new IllegalArgumentException(
                        "Expected exactly " + EXPECTED_COLUMN_COUNT + " columns, found " + normalizedHeaders.size()
                );
            }

            Map<String, Integer> columnIndex = new HashMap<>();
            for (int i = 0; i < normalizedHeaders.size(); i++) {
                columnIndex.put(normalizedHeaders.get(i), i);
            }

            Set<Integer> seenIds = new HashSet<>();
            List<CsvImportRow> rows = new ArrayList<>();

            while (iterator.hasNext()) {
                CSVRecord record = iterator.next();
                long lineNumber = record.getRecordNumber();

                if (record.size() != EXPECTED_COLUMN_COUNT) {
                    throw new IllegalArgumentException(
                            "Row " + lineNumber + ": expected " + EXPECTED_COLUMN_COUNT + " columns, found " + record.size()
                    );
                }

                try {
                    int id = Normalizer.parseUniqueId(record.get(columnIndex.get("id")), seenIds);
                    String vendor = Normalizer.normalizeVendor(record.get(columnIndex.get("vendor")));
                    String invoice = Normalizer.normalizeInvoice(record.get(columnIndex.get("invoice")));
                    LocalDate date = Normalizer.parseDate(record.get(columnIndex.get("date")));
                    BigDecimal amount = Normalizer.parsePositiveAmount(record.get(columnIndex.get("amount")));

                    rows.add(new CsvImportRow(id, vendor, invoice, date, amount));
                } catch (IllegalArgumentException exception) {
                    throw new IllegalArgumentException(
                            "Row " + lineNumber + ": " + exception.getMessage(),
                            exception
                    );
                }
            }

            return List.copyOf(rows);
        }
    }
}
