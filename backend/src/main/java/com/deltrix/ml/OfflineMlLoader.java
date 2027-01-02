package com.deltrix.ml;

import com.deltrix.common.MatchZone;
import com.deltrix.config.DeltrixProperties;
import com.deltrix.imports.SourceRecord;
import com.deltrix.ml.MlDtos.MatchOutcome;
import com.deltrix.ml.MlDtos.MatchRunResult;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.apache.commons.csv.CSVFormat;
import org.apache.commons.csv.CSVParser;
import org.apache.commons.csv.CSVRecord;
import org.springframework.stereotype.Component;

/** Loads pre-computed Level 2.5a offline ML scores from CSV when ML_SCORES_FILE is configured. */
@Component
public class OfflineMlLoader {

    private static final List<String> REQUIRED_COLUMNS = List.of(
        "books_id", "supplier_id", "score", "zone", "reasons", "model_version"
    );

    private final DeltrixProperties properties;

    public OfflineMlLoader(DeltrixProperties properties) {
        this.properties = properties;
    }

    public boolean isConfiguredAndPresent() {
        String path = properties.getMl().getScoresFile();
        return path != null && !path.isBlank() && Files.isRegularFile(Path.of(path.trim()));
    }

    /** Correlates CSV books_id/supplier_id by SourceRecord.rowId (not DB PK) and records mode="MODEL". */
    public MatchRunResult load(List<SourceRecord> books, List<SourceRecord> suppliers) {
        String rawPath = properties.getMl().getScoresFile();
        if (rawPath == null || rawPath.isBlank()) {
            throw new IllegalStateException("ML_SCORES_FILE is not configured");
        }
        Path filePath = Path.of(rawPath.trim());
        if (!Files.isRegularFile(filePath)) {
            throw new IllegalStateException("ML_SCORES_FILE does not exist: " + filePath);
        }

        Map<Integer, SourceRecord> booksByRowId = books.stream()
            .collect(Collectors.toMap(SourceRecord::getRowId, r -> r));
        Map<Integer, SourceRecord> suppliersByRowId = suppliers.stream()
            .collect(Collectors.toMap(SourceRecord::getRowId, r -> r));

        try {
            String content = Files.readString(filePath, StandardCharsets.UTF_8);
            if (content.startsWith("\uFEFF")) {
                content = content.substring(1);
            }
            CSVFormat format = CSVFormat.DEFAULT.builder().setHeader().setSkipHeaderRecord(true).build();
            try (CSVParser parser = CSVParser.parse(content, format)) {
                Map<String, Integer> cols = resolveHeaders(parser.getHeaderNames());
                List<MatchOutcome> outcomes = new ArrayList<>();
                Set<Long> usedBooks = new HashSet<>();
                Set<Long> usedSuppliers = new HashSet<>();
                String modelVersion = null;

                for (CSVRecord r : parser) {
                    int booksRowId = Integer.parseInt(r.get(cols.get("books_id")).trim());
                    SourceRecord bookRec = booksByRowId.get(booksRowId);
                    if (bookRec == null) {
                        throw new IllegalStateException("Unknown books_id in offline scores CSV: " + booksRowId);
                    }
                    if (!usedBooks.add(bookRec.getId())) {
                        throw new IllegalStateException("Duplicate books_id in offline scores CSV: " + booksRowId);
                    }

                    String supplierStr = r.get(cols.get("supplier_id")).trim();
                    SourceRecord supplierRec = null;
                    if (!supplierStr.isEmpty()) {
                        int supplierRowId = Integer.parseInt(supplierStr);
                        supplierRec = suppliersByRowId.get(supplierRowId);
                        if (supplierRec == null) {
                            throw new IllegalStateException(
                                "Unknown supplier_id in offline scores CSV: " + supplierRowId
                            );
                        }
                        if (!usedSuppliers.add(supplierRec.getId())) {
                            throw new IllegalStateException(
                                "Duplicate supplier_id in offline scores CSV: " + supplierRowId
                            );
                        }
                    }

                    String scoreStr = r.get(cols.get("score")).trim();
                    BigDecimal score = scoreStr.isEmpty()
                        ? null
                        : new BigDecimal(scoreStr).setScale(4, RoundingMode.HALF_UP);
                    MatchZone zone = MatchZone.valueOf(r.get(cols.get("zone")).trim().toUpperCase(Locale.ROOT));
                    String reasons = truncate(r.get(cols.get("reasons")).trim(), 400);
                    String rowVersion = r.get(cols.get("model_version")).trim();
                    if (rowVersion.isEmpty()) {
                        throw new IllegalStateException("Empty model_version in offline scores CSV");
                    }
                    if (modelVersion == null) {
                        modelVersion = rowVersion;
                    }

                    outcomes.add(new MatchOutcome(
                        bookRec,
                        supplierRec,
                        score,
                        zone,
                        reasons,
                        Map.of("source", "offline-csv")
                    ));
                }

                if (modelVersion == null) {
                    throw new IllegalStateException("Offline scores CSV has no rows");
                }

                for (SourceRecord b : books) {
                    if (!usedBooks.contains(b.getId())) {
                        outcomes.add(new MatchOutcome(
                            b,
                            null,
                            null,
                            MatchZone.REJECT,
                            "No matching supplier record found",
                            Map.of("source", "offline-csv")
                        ));
                    }
                }

                return new MatchRunResult("MODEL", modelVersion, outcomes);
            }
        } catch (IOException | IllegalArgumentException ex) {
            throw new IllegalStateException("Failed to load offline scores CSV: " + ex.getMessage(), ex);
        }
    }

    private Map<String, Integer> resolveHeaders(List<String> headers) {
        Map<String, Integer> map = new HashMap<>();
        for (int i = 0; i < headers.size(); i++) {
            map.putIfAbsent(headers.get(i).trim().toLowerCase(Locale.ROOT), i);
        }
        for (String req : REQUIRED_COLUMNS) {
            if (!map.containsKey(req)) {
                throw new IllegalStateException("Missing column in offline scores CSV: " + req);
            }
        }
        return map;
    }

    private String truncate(String value, int maxLen) {
        if (value == null || value.length() <= maxLen) {
            return value;
        }
        return value.substring(0, maxLen);
    }
}
