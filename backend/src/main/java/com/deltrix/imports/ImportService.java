package com.deltrix.imports;

import com.deltrix.common.ApiException;
import com.deltrix.common.ClientRepository;
import com.deltrix.common.Source;
import org.apache.commons.csv.CSVFormat;
import org.apache.commons.csv.CSVParser;
import org.apache.commons.csv.CSVRecord;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.Reader;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.format.DateTimeFormatter;
import java.time.format.ResolverStyle;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;

@Service
public class ImportService {

    private static final Pattern PERIOD_PATTERN = Pattern.compile("^\\d{4}-\\d{2}$");
    private static final DateTimeFormatter PERIOD_FORMATTER = DateTimeFormatter.ofPattern("uuuu-MM")
            .withResolverStyle(ResolverStyle.STRICT);
    private static final int EXPECTED_COLUMN_COUNT = 5;

    private final ClientRepository clientRepository;
    private final ImportBatchRepository importBatchRepository;
    private final SourceRecordRepository sourceRecordRepository;
    private final ImportErrorRepository importErrorRepository;

    public ImportService(
            ClientRepository clientRepository,
            ImportBatchRepository importBatchRepository,
            SourceRecordRepository sourceRecordRepository,
            ImportErrorRepository importErrorRepository
    ) {
        this.clientRepository = clientRepository;
        this.importBatchRepository = importBatchRepository;
        this.sourceRecordRepository = sourceRecordRepository;
        this.importErrorRepository = importErrorRepository;
    }

    @Transactional
    public ImportUploadResult importCsv(Long clientId, Source source, String period, byte[] fileBytes) {
        String normalizedPeriod = validateAndNormalizeInputs(clientId, source, period, fileBytes);

        if (!clientRepository.existsById(clientId)) {
            throw ApiException.notFound("Client not found: " + clientId);
        }

        String sha256 = computeSha256(fileBytes);
        Optional<ImportBatch> existing = importBatchRepository
                .findByClientIdAndSourceAndPeriodAndFileSha256(clientId, source, normalizedPeriod, sha256);

        if (existing.isPresent()) {
            ImportBatch batch = existing.get();
            int validRows = Math.max(0, batch.getRowCount() - batch.getErrorCount());
            return new ImportUploadResult(
                    batch.getId(),
                    batch.getRowCount(),
                    validRows,
                    batch.getErrorCount(),
                    true
            );
        }

        ParsedBatch parsed = parseCsvBytes(fileBytes);

        ImportBatch savedBatch = importBatchRepository.save(new ImportBatch(
                clientId,
                source,
                normalizedPeriod,
                sha256,
                parsed.totalDataRows(),
                parsed.errors().size()
        ));

        Long batchId = savedBatch.getId();

        if (!parsed.validRows().isEmpty()) {
            List<SourceRecord> entities = parsed.validRows().stream()
                    .map(row -> new SourceRecord(
                            batchId,
                            row.id(),
                            row.vendorRaw(),
                            row.vendorNorm(),
                            row.invoiceRaw(),
                            row.invoiceNorm(),
                            row.invoiceDate(),
                            row.amount()
                    ))
                    .toList();
            sourceRecordRepository.saveAll(entities);
        }

        if (!parsed.errors().isEmpty()) {
            List<ImportError> errorEntities = parsed.errors().stream()
                    .map(err -> new ImportError(
                            batchId,
                            err.rowNumber(),
                            err.field(),
                            truncate(err.message(), 300)
                    ))
                    .toList();
            importErrorRepository.saveAll(errorEntities);
        }

        return new ImportUploadResult(
                batchId,
                parsed.totalDataRows(),
                parsed.validRows().size(),
                parsed.errors().size(),
                false
        );
    }

    @Transactional(readOnly = true)
    public List<ImportBatchSummary> listImports(Long clientId) {
        List<ImportBatch> batches = (clientId == null)
                ? importBatchRepository.findAllByOrderByCreatedAtDescIdDesc()
                : importBatchRepository.findByClientIdOrderByCreatedAtDescIdDesc(clientId);

        return batches.stream()
                .map(ImportBatchSummary::from)
                .toList();
    }

    @Transactional(readOnly = true)
    public List<ImportErrorDetail> getImportErrors(Long importId) {
        if (importId == null) {
            throw ApiException.badRequest("importId is required");
        }
        if (!importBatchRepository.existsById(importId)) {
            throw ApiException.notFound("Import batch not found: " + importId);
        }

        return importErrorRepository.findByBatchIdOrderByRowNumberAscIdAsc(importId).stream()
                .map(ImportErrorDetail::from)
                .toList();
    }

    private String validateAndNormalizeInputs(Long clientId, Source source, String period, byte[] fileBytes) {
        if (clientId == null) {
            throw ApiException.badRequest("clientId is required");
        }
        if (source == null) {
            throw ApiException.badRequest("source is required");
        }
        if (period == null) {
            throw ApiException.badRequest("period must be in YYYY-MM format");
        }

        String trimmedPeriod = period.trim();
        if (!PERIOD_PATTERN.matcher(trimmedPeriod).matches()) {
            throw ApiException.badRequest("period must be in YYYY-MM format");
        }

        try {
            YearMonth.parse(trimmedPeriod, PERIOD_FORMATTER);
        } catch (RuntimeException exception) {
            throw ApiException.badRequest("period must be a valid calendar month in YYYY-MM format");
        }

        if (fileBytes == null || fileBytes.length == 0) {
            throw ApiException.badRequest("CSV file is required and must not be empty");
        }

        return trimmedPeriod;
    }

    private ParsedBatch parseCsvBytes(byte[] fileBytes) {
        CSVFormat format = CSVFormat.DEFAULT.builder()
                .setIgnoreEmptyLines(true)
                .setTrim(false)
                .build();

        try (Reader reader = new BufferedReader(
                new InputStreamReader(new ByteArrayInputStream(fileBytes), StandardCharsets.UTF_8));
             CSVParser parser = new CSVParser(reader, format)) {

            var iterator = parser.iterator();
            if (!iterator.hasNext()) {
                throw ApiException.badRequest("CSV header row is required");
            }

            CSVRecord headerRecord = iterator.next();
            List<String> normalizedHeaders;
            try {
                normalizedHeaders = Normalizer.validateHeaders(headerRecord.toList());
            } catch (IllegalArgumentException exception) {
                throw ApiException.badRequest(exception.getMessage());
            }

            if (normalizedHeaders.size() != EXPECTED_COLUMN_COUNT) {
                throw ApiException.badRequest(
                        "Expected exactly " + EXPECTED_COLUMN_COUNT + " columns, found " + normalizedHeaders.size()
                );
            }

            Map<String, Integer> columnIndex = new HashMap<>();
            for (int i = 0; i < normalizedHeaders.size(); i++) {
                columnIndex.put(normalizedHeaders.get(i), i);
            }

            Set<Integer> seenIds = new HashSet<>();
            List<ValidatedRow> validRows = new ArrayList<>();
            List<RowValidationError> errors = new ArrayList<>();
            int totalDataRows = 0;

            while (iterator.hasNext()) {
                CSVRecord record = iterator.next();
                totalDataRows++;
                int fileLineNumber = Math.toIntExact(record.getRecordNumber());

                if (record.size() != EXPECTED_COLUMN_COUNT) {
                    errors.add(new RowValidationError(
                            fileLineNumber,
                            "row",
                            "Expected " + EXPECTED_COLUMN_COUNT + " columns, found " + record.size()
                    ));
                    continue;
                }

                String rawId = record.get(columnIndex.get("id"));
                String rawVendor = record.get(columnIndex.get("vendor"));
                String rawInvoice = record.get(columnIndex.get("invoice"));
                String rawDate = record.get(columnIndex.get("date"));
                String rawAmount = record.get(columnIndex.get("amount"));

                int parsedId;
                try {
                    parsedId = Normalizer.parseUniqueId(rawId, seenIds);
                } catch (IllegalArgumentException exception) {
                    errors.add(new RowValidationError(fileLineNumber, "id", exception.getMessage()));
                    continue;
                }

                String vendorNorm;
                try {
                    vendorNorm = Normalizer.normalizeVendor(rawVendor);
                } catch (IllegalArgumentException exception) {
                    errors.add(new RowValidationError(fileLineNumber, "vendor", exception.getMessage()));
                    continue;
                }

                String invoiceNorm;
                try {
                    invoiceNorm = Normalizer.normalizeInvoice(rawInvoice);
                } catch (IllegalArgumentException exception) {
                    errors.add(new RowValidationError(fileLineNumber, "invoice", exception.getMessage()));
                    continue;
                }

                LocalDate invoiceDate;
                try {
                    invoiceDate = Normalizer.parseDate(rawDate);
                } catch (IllegalArgumentException exception) {
                    errors.add(new RowValidationError(fileLineNumber, "date", exception.getMessage()));
                    continue;
                }

                BigDecimal amount;
                try {
                    amount = Normalizer.parsePositiveAmount(rawAmount);
                } catch (IllegalArgumentException exception) {
                    errors.add(new RowValidationError(fileLineNumber, "amount", exception.getMessage()));
                    continue;
                }

                validRows.add(new ValidatedRow(
                        parsedId,
                        truncate(rawVendor.trim(), 60),
                        vendorNorm,
                        truncate(rawInvoice.trim(), 60),
                        invoiceNorm,
                        invoiceDate,
                        amount
                ));
            }

            return new ParsedBatch(totalDataRows, validRows, errors);
        } catch (IOException | UncheckedIOException exception) {
            throw ApiException.badRequest("Unable to read CSV file: " + exception.getMessage());
        }
    }

    public static String computeSha256(byte[] content) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hash = digest.digest(content);
            return HexFormat.of().formatHex(hash);
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException("SHA-256 algorithm unavailable", exception);
        }
    }

    private static String truncate(String value, int maxLength) {
        if (value == null || value.length() <= maxLength) {
            return value;
        }
        return value.substring(0, maxLength);
    }

    private record ValidatedRow(
            int id,
            String vendorRaw,
            String vendorNorm,
            String invoiceRaw,
            String invoiceNorm,
            LocalDate invoiceDate,
            BigDecimal amount
    ) {
    }

    private record RowValidationError(int rowNumber, String field, String message) {
    }

    private record ParsedBatch(
            int totalDataRows,
            List<ValidatedRow> validRows,
            List<RowValidationError> errors
    ) {
    }
}
