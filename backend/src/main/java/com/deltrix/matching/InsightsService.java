package com.deltrix.matching;

import com.deltrix.config.ApiException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.Date;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class InsightsService {

    private static final BigDecimal HUNDRED = new BigDecimal("100");
    private static final BigDecimal HIGH_VALUE_MULTIPLIER = new BigDecimal("2.50");
    private static final BigDecimal OUTLIER_SCORE_PENALTY = new BigDecimal("15");
    private static final BigDecimal CONTRADICTION_SCORE_PENALTY = new BigDecimal("20");
    private static final BigDecimal REJECT_SCORE_PENALTY = new BigDecimal("10");

    private final JdbcTemplate jdbcTemplate;
    private final ObjectMapper objectMapper;

    public InsightsService(JdbcTemplate jdbcTemplate, ObjectMapper objectMapper) {
        this.jdbcTemplate = jdbcTemplate;
        this.objectMapper = objectMapper;
    }

    @Transactional(readOnly = true)
    public RunInsightsResponse getRunInsights(Long runId) {
        RunRow run = loadRun(runId);
        List<PairRecordRow> pairs = loadRunPairs(runId);

        int accepted = 0;
        int review = 0;
        int rejected = 0;
        int fallbackUnmatchedBooks = 0;

        List<AnomalyItem> duplicateInvoices = new ArrayList<>();
        List<AnomalyItem> highValueOutliers = new ArrayList<>();
        List<AnomalyItem> weekendPostings = new ArrayList<>();
        List<AnomalyItem> offCyclePostings = new ArrayList<>();
        List<AnomalyItem> contradictionOverrides = new ArrayList<>();

        Map<String, VendorAccumulator> vendorStats = new LinkedHashMap<>();
        Map<String, List<PairRecordRow>> byVendorAndInvoice = new LinkedHashMap<>();

        BigDecimal totalAmount = BigDecimal.ZERO;
        int amountCount = 0;

        for (PairRecordRow row : pairs) {
            String zone = row.zone();
            boolean nullSupplier = row.supplierRecordId() == null;

            if ("ACCEPT".equals(zone)) {
                accepted++;
            } else if ("REVIEW".equals(zone)) {
                review++;
            } else if ("REJECT".equals(zone)) {
                if (nullSupplier) {
                    fallbackUnmatchedBooks++;
                } else {
                    rejected++;
                }
            }

            if (row.booksAmount() != null) {
                totalAmount = totalAmount.add(row.booksAmount());
                amountCount++;
            }

            String vendorKey = row.booksVendorNorm() != null ? row.booksVendorNorm() : "UNKNOWN";
            VendorAccumulator acc = vendorStats.computeIfAbsent(
                vendorKey,
                k -> new VendorAccumulator(row.booksVendorRaw() != null ? row.booksVendorRaw() : k)
            );
            acc.recordPair(zone, nullSupplier, row.booksAmount());

            String dupKey = vendorKey + "::" + (row.booksInvoiceNorm() != null ? row.booksInvoiceNorm() : "");
            byVendorAndInvoice.computeIfAbsent(dupKey, k -> new ArrayList<>()).add(row);

            if (row.booksDate() != null) {
                DayOfWeek dow = row.booksDate().getDayOfWeek();
                if (dow == DayOfWeek.SATURDAY || dow == DayOfWeek.SUNDAY) {
                    acc.weekendCount++;
                    weekendPostings.add(new AnomalyItem(
                        "WEEKEND_POSTING",
                        row.pairId(),
                        row.booksRecordId(),
                        acc.vendorName,
                        row.booksInvoiceRaw(),
                        row.booksAmount(),
                        "Posted on " + dow.name() + " (" + row.booksDate() + ")"
                    ));
                }

                YearMonth postingMonth = YearMonth.from(row.booksDate());
                YearMonth runMonth = parseYearMonth(run.period());
                if (runMonth != null && !postingMonth.equals(runMonth)) {
                    acc.offCycleCount++;
                    offCyclePostings.add(new AnomalyItem(
                        "OFF_CYCLE_POSTING",
                        row.pairId(),
                        row.booksRecordId(),
                        acc.vendorName,
                        row.booksInvoiceRaw(),
                        row.booksAmount(),
                        "Invoice period " + postingMonth + " differs from run period " + runMonth
                    ));
                }
            }

            if (hasContradictionSignal(row.signalsJson(), row.reasons())) {
                acc.contradictionCount++;
                contradictionOverrides.add(new AnomalyItem(
                    "CONTRADICTION_OVERRIDE",
                    row.pairId(),
                    row.booksRecordId(),
                    acc.vendorName,
                    row.booksInvoiceRaw(),
                    row.booksAmount(),
                    row.reasons() != null ? row.reasons() : "Contradiction guardrail triggered"
                ));
            }
        }

        for (List<PairRecordRow> group : byVendorAndInvoice.values()) {
            if (group.size() > 1) {
                for (PairRecordRow row : group) {
                    VendorAccumulator acc = vendorStats.get(
                        row.booksVendorNorm() != null ? row.booksVendorNorm() : "UNKNOWN"
                    );
                    if (acc != null) {
                        acc.duplicateCount++;
                    }
                    duplicateInvoices.add(new AnomalyItem(
                        "DUPLICATE_INVOICE",
                        row.pairId(),
                        row.booksRecordId(),
                        row.booksVendorRaw(),
                        row.booksInvoiceRaw(),
                        row.booksAmount(),
                        "Repeated vendor/invoice key in run (" + group.size() + " occurrences)"
                    ));
                }
            }
        }

        BigDecimal avgAmount = amountCount > 0
            ? totalAmount.divide(BigDecimal.valueOf(amountCount), 2, RoundingMode.HALF_UP)
            : BigDecimal.ZERO;
        BigDecimal outlierThreshold = avgAmount.multiply(HIGH_VALUE_MULTIPLIER);

        if (avgAmount.signum() > 0) {
            for (PairRecordRow row : pairs) {
                if (row.booksAmount() != null && row.booksAmount().compareTo(outlierThreshold) > 0) {
                    VendorAccumulator acc = vendorStats.get(
                        row.booksVendorNorm() != null ? row.booksVendorNorm() : "UNKNOWN"
                    );
                    if (acc != null) {
                        acc.outlierCount++;
                    }
                    highValueOutliers.add(new AnomalyItem(
                        "HIGH_VALUE_OUTLIER",
                        row.pairId(),
                        row.booksRecordId(),
                        row.booksVendorRaw(),
                        row.booksInvoiceRaw(),
                        row.booksAmount(),
                        "Amount exceeds 2.5x run average (" + avgAmount.toPlainString() + ")"
                    ));
                }
            }
        }

        int unmatched = run.unmatchedCount() != null ? run.unmatchedCount() : fallbackUnmatchedBooks;

        RunSummary runSummary = new RunSummary(
            run.id(),
            run.clientId(),
            run.period(),
            run.mode(),
            run.modelVersion(),
            run.modelChoice(),
            pairs.size(),
            accepted,
            review,
            rejected,
            unmatched,
            avgAmount
        );

        AnomalyBuckets anomalies = new AnomalyBuckets(
            duplicateInvoices,
            highValueOutliers,
            weekendPostings,
            offCyclePostings,
            contradictionOverrides
        );

        List<VendorScorecard> vendorScorecards = vendorStats.values().stream()
            .map(VendorAccumulator::toScorecard)
            .sorted(Comparator.comparing(VendorScorecard::score))
            .toList();

        return new RunInsightsResponse(runSummary, anomalies, vendorScorecards);
    }

    private RunRow loadRun(Long runId) {
        List<RunRow> rows = jdbcTemplate.query(
            """
            SELECT id, client_id, period, mode, model_version, model_choice, unmatched_count
            FROM reconciliation_runs
            WHERE id = ?
            """,
            (rs, i) -> new RunRow(
                rs.getLong("id"),
                rs.getLong("client_id"),
                rs.getString("period"),
                rs.getString("mode"),
                rs.getString("model_version"),
                rs.getString("model_choice"),
                (Integer) rs.getObject("unmatched_count")
            ),
            runId
        );
        if (rows.isEmpty()) {
            throw ApiException.notFound("Reconciliation run not found: " + runId);
        }
        return rows.get(0);
    }

    private List<PairRecordRow> loadRunPairs(Long runId) {
        return jdbcTemplate.query(
            """
            SELECT mp.id AS pair_id,
                   mp.books_record_id,
                   mp.supplier_record_id,
                   mp.zone,
                   mp.reasons,
                   mp.signals,
                   sr.vendor_raw,
                   sr.vendor_norm,
                   sr.invoice_raw,
                   sr.invoice_norm,
                   sr.invoice_date,
                   sr.amount
            FROM match_pairs mp
            JOIN source_records sr ON sr.id = mp.books_record_id
            WHERE mp.run_id = ?
            ORDER BY mp.id
            """,
            (rs, i) -> mapPairRow(rs),
            runId
        );
    }

    private PairRecordRow mapPairRow(ResultSet rs) throws SQLException {
        Date sqlDate = rs.getDate("invoice_date");
        LocalDate date = sqlDate != null ? sqlDate.toLocalDate() : null;
        return new PairRecordRow(
            rs.getLong("pair_id"),
            rs.getLong("books_record_id"),
            (Long) rs.getObject("supplier_record_id"),
            rs.getString("zone"),
            rs.getString("reasons"),
            rs.getString("signals"),
            rs.getString("vendor_raw"),
            rs.getString("vendor_norm"),
            rs.getString("invoice_raw"),
            rs.getString("invoice_norm"),
            date,
            rs.getBigDecimal("amount")
        );
    }

    private boolean hasContradictionSignal(String signalsJson, String reasons) {
        if (reasons != null && reasons.toUpperCase().contains("CONTRADICTION")) {
            return true;
        }
        if (signalsJson == null || signalsJson.isBlank()) {
            return false;
        }
        try {
            JsonNode node = objectMapper.readTree(signalsJson);
            return node.path("contradictionTriggered").asBoolean(false)
                || node.path("contradiction_triggered").asBoolean(false);
        } catch (Exception ignored) {
            return false;
        }
    }

    private YearMonth parseYearMonth(String period) {
        if (period == null || period.isBlank()) {
            return null;
        }
        try {
            return YearMonth.parse(period.trim());
        } catch (Exception ignored) {
            return null;
        }
    }

    private record RunRow(
        Long id,
        Long clientId,
        String period,
        String mode,
        String modelVersion,
        String modelChoice,
        Integer unmatchedCount
    ) {}

    private record PairRecordRow(
        Long pairId,
        Long booksRecordId,
        Long supplierRecordId,
        String zone,
        String reasons,
        String signalsJson,
        String booksVendorRaw,
        String booksVendorNorm,
        String booksInvoiceRaw,
        String booksInvoiceNorm,
        LocalDate booksDate,
        BigDecimal booksAmount
    ) {}

    private static final class VendorAccumulator {
        private final String vendorName;
        private int totalRecords;
        private int acceptedCount;
        private int reviewCount;
        private int rejectedCount;
        private int unmatchedCount;
        private int duplicateCount;
        private int outlierCount;
        private int weekendCount;
        private int offCycleCount;
        private int contradictionCount;
        private BigDecimal totalAmount = BigDecimal.ZERO;

        private VendorAccumulator(String vendorName) {
            this.vendorName = vendorName;
        }

        private void recordPair(String zone, boolean nullSupplier, BigDecimal amount) {
            totalRecords++;
            if (amount != null) {
                totalAmount = totalAmount.add(amount);
            }
            if ("ACCEPT".equals(zone)) {
                acceptedCount++;
            } else if ("REVIEW".equals(zone)) {
                reviewCount++;
            } else if ("REJECT".equals(zone)) {
                if (nullSupplier) {
                    unmatchedCount++;
                } else {
                    rejectedCount++;
                }
            }
        }

        private VendorScorecard toScorecard() {
            BigDecimal matchRate = totalRecords > 0
                ? BigDecimal.valueOf(acceptedCount)
                    .multiply(HUNDRED)
                    .divide(BigDecimal.valueOf(totalRecords), 2, RoundingMode.HALF_UP)
                : HUNDRED;

            BigDecimal penalties = REJECT_SCORE_PENALTY.multiply(BigDecimal.valueOf(rejectedCount))
                .add(OUTLIER_SCORE_PENALTY.multiply(BigDecimal.valueOf(outlierCount)))
                .add(CONTRADICTION_SCORE_PENALTY.multiply(BigDecimal.valueOf(contradictionCount)));

            BigDecimal score = matchRate.subtract(penalties).max(BigDecimal.ZERO).min(HUNDRED)
                .setScale(2, RoundingMode.HALF_UP);

            String riskTier;
            if (score.compareTo(new BigDecimal("80")) >= 0) {
                riskTier = "LOW";
            } else if (score.compareTo(new BigDecimal("60")) >= 0) {
                riskTier = "MEDIUM";
            } else if (score.compareTo(new BigDecimal("40")) >= 0) {
                riskTier = "HIGH";
            } else {
                riskTier = "CRITICAL";
            }

            return new VendorScorecard(
                vendorName,
                totalRecords,
                acceptedCount,
                reviewCount,
                rejectedCount,
                unmatchedCount,
                duplicateCount,
                weekendCount,
                offCycleCount,
                contradictionCount,
                totalAmount,
                score,
                riskTier
            );
        }
    }

    public record RunInsightsResponse(
        RunSummary runSummary,
        AnomalyBuckets anomalies,
        List<VendorScorecard> vendorScorecards
    ) {}

    public record RunSummary(
        Long runId,
        Long clientId,
        String period,
        String mode,
        String modelVersion,
        String modelChoice,
        int totalPairs,
        int accepted,
        int review,
        int rejected,
        int unmatched,
        BigDecimal averageAmount
    ) {}

    public record AnomalyBuckets(
        List<AnomalyItem> duplicateInvoices,
        List<AnomalyItem> highValueOutliers,
        List<AnomalyItem> weekendPostings,
        List<AnomalyItem> offCyclePostings,
        List<AnomalyItem> contradictionOverrides
    ) {}

    public record AnomalyItem(
        String type,
        Long pairId,
        Long recordId,
        String vendor,
        String invoice,
        BigDecimal amount,
        String detail
    ) {}

    public record VendorScorecard(
        String vendor,
        int totalRecords,
        int accepted,
        int review,
        int rejected,
        int unmatched,
        int duplicateInvoices,
        int weekendPostings,
        int offCyclePostings,
        int contradictionOverrides,
        BigDecimal totalAmount,
        BigDecimal score,
        String riskTier
    ) {}
}