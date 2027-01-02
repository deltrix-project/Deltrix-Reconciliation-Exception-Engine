package com.deltrix.ml;

import com.deltrix.cases.CaseService;
import com.deltrix.cases.CaseDtos.CaseDetailResponse;
import com.deltrix.common.SettingsService;
import com.deltrix.config.ApiException;
import com.deltrix.imports.SourceRecord;
import com.deltrix.matching.MatchPair;
import com.deltrix.matching.MatchPairRepository;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.temporal.ChronoUnit;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Builds verified pair/case payloads and calls the ML Copilot endpoint with deterministic fallback. */
@Service
public class AiAssistService {

    private final MatchPairRepository matchPairRepository;
    private final CaseService caseService;
    private final SettingsService settingsService;
    private final LiveMlClient liveMlClient;

    public AiAssistService(
        MatchPairRepository matchPairRepository,
        CaseService caseService,
        SettingsService settingsService,
        LiveMlClient liveMlClient
    ) {
        this.matchPairRepository = matchPairRepository;
        this.caseService = caseService;
        this.settingsService = settingsService;
        this.liveMlClient = liveMlClient;
    }

    @Transactional(readOnly = true)
    public Map<String, Object> analyze(Map<String, Object> request) {
        if (request == null || request.isEmpty()) {
            throw ApiException.badRequest("Analyze payload is required");
        }
        Map<String, Object> enriched = new LinkedHashMap<>(request);
        BigDecimal tolerance = settingsService.getMatchTolerance();
        enriched.putIfAbsent("tolerance", tolerance.toPlainString());

        Long pairId = parseLong(request.get("pairId"));
        Long caseId = parseLong(request.get("caseId"));

        if (pairId != null) {
            MatchPair pair = matchPairRepository.findDetailedById(pairId)
                .orElseThrow(() -> ApiException.notFound("Match pair not found: " + pairId));
            enriched.put("booksRecord", toRecordMap(pair.getBooksRecord()));
            if (pair.getSupplierRecord() != null) {
                enriched.put("supplierRecord", toRecordMap(pair.getSupplierRecord()));
            }
            if (pair.getScore() != null) {
                enriched.put("score", pair.getScore().doubleValue());
            }
            enriched.put("zone", pair.getZone().name());
            enriched.put("reasons", pair.getReasons());
            if (pair.getSignals() != null) {
                enriched.put("signals", pair.getSignals());
            }
        } else if (caseId != null) {
            CaseDetailResponse detail = caseService.getCase(caseId);
            enriched.put("caseId", detail.caseId());
            enriched.put("vendor", detail.vendor());
            enriched.put("invoice", detail.invoice());
            enriched.put("valueAmount", detail.valueAmount().toPlainString());
            enriched.put("cause", detail.cause().name());
            enriched.put("status", detail.status().name());
            enriched.put("dueDate", detail.dueDate() != null ? detail.dueDate().toString() : null);
            enriched.put("ageDays", detail.ageDays());
            if (detail.record() != null) {
                Map<String, Object> rec = new LinkedHashMap<>();
                rec.put("vendor", detail.record().vendor());
                rec.put("invoice", detail.record().invoice());
                rec.put("date", detail.record().date().toString());
                rec.put("amount", detail.record().amount().toPlainString());
                enriched.put("record", rec);
            }
        }

        Map<String, Object> remote = liveMlClient.analyzeWithCopilot(enriched);
        if (remote != null && remote.containsKey("diagnosis")) {
            return remote;
        }
        return buildFallbackAnalysis(enriched, tolerance);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> buildFallbackAnalysis(Map<String, Object> payload, BigDecimal tolerance) {
        Map<String, Object> books = payload.get("booksRecord") instanceof Map<?, ?> m
            ? (Map<String, Object>) m : null;
        Map<String, Object> supplier = payload.get("supplierRecord") instanceof Map<?, ?> m
            ? (Map<String, Object>) m : null;

        if (books != null && supplier != null) {
            String vendor = String.valueOf(books.getOrDefault("vendor", "Vendor"));
            String bInv = String.valueOf(books.getOrDefault("invoice", "N/A"));
            String sInv = String.valueOf(supplier.getOrDefault("invoice", "N/A"));
            String bDate = String.valueOf(books.getOrDefault("date", ""));
            String sDate = String.valueOf(supplier.getOrDefault("date", ""));
            BigDecimal bAmt = parseDecimal(books.get("amount"));
            BigDecimal sAmt = parseDecimal(supplier.get("amount"));
            BigDecimal diff = bAmt.subtract(sAmt).abs().setScale(2, RoundingMode.HALF_UP);
            long dateGap = computeDateGap(bDate, sDate);
            String reasons = String.valueOf(payload.getOrDefault("reasons", ""));
            boolean contradiction = reasons.toLowerCase().contains("contradiction") || dateGap > 14;

            String diagnosis;
            String recommendedAction;
            String suggestedNote;
            if (contradiction) {
                diagnosis = "Contradiction guardrail flagged " + vendor + " invoice " + bInv
                    + " vs " + sInv + ": date offset " + dateGap + "d and amount gap " + diff.toPlainString() + ".";
                recommendedAction = "HOLD_FOR_VERIFICATION: Verify vendor statement and voucher copy before disposition.";
                suggestedNote = "Verified contradiction warning on " + bInv + " vs " + sInv
                    + " (date offset " + dateGap + "d, gap " + diff.toPlainString() + ").";
            } else if (diff.compareTo(tolerance) > 0) {
                diagnosis = "Amount variance of " + diff.toPlainString() + " detected on " + vendor
                    + " invoice " + bInv + " (Books " + bAmt.toPlainString() + " vs Supplier " + sAmt.toPlainString() + ").";
                recommendedAction = "REJECT_TO_CASE: Route to AMOUNT_GAP worklist and request vendor credit/debit memo.";
                suggestedNote = "Rejected " + bInv + " due to amount variance " + diff.toPlainString()
                    + " exceeding tolerance " + tolerance.toPlainString() + ".";
            } else {
                diagnosis = "Candidate pair " + bInv + " vs " + sInv + " (" + vendor + ") has amount gap "
                    + diff.toPlainString() + " and date offset " + dateGap + "d.";
                recommendedAction = "ACCEPT_PAIR: Confirm invoice reference and accept match.";
                suggestedNote = "Verified " + bInv + " vs " + sInv + " (" + vendor + "); variance "
                    + diff.toPlainString() + " within tolerance.";
            }

            String email = "Subject: Reconciliation Inquiry — " + vendor + " Invoice " + bInv + "\n\n"
                + "Hello " + vendor + " Billing Team,\n\n"
                + "Please confirm invoice " + bInv + " (" + bDate + ", amount " + bAmt.toPlainString()
                + ") against your statement entry " + sInv + " (" + sDate + ", amount " + sAmt.toPlainString()
                + "; variance " + diff.toPlainString() + ").\n\nThank you,\nDeltrix Finance Operations";

            Map<String, Object> result = new LinkedHashMap<>();
            result.put("diagnosis", diagnosis);
            result.put("recommended_action", recommendedAction);
            result.put("suggested_note", suggestedNote);
            result.put("vendor_email_draft", email);
            result.put("mode", "RULES_FALLBACK_COPILOT");
            result.put("contradiction_detected", contradiction);
            return result;
        }

        String vendor = String.valueOf(payload.getOrDefault("vendor", "Vendor"));
        String invoice = String.valueOf(payload.getOrDefault("invoice", "N/A"));
        String cause = String.valueOf(payload.getOrDefault("cause", "UNKNOWN"));
        BigDecimal valueAmount = parseDecimal(payload.get("valueAmount"));
        String dueDate = String.valueOf(payload.getOrDefault("dueDate", "unscheduled"));

        String diagnosis = "Exception case on " + vendor + " invoice " + invoice + " ("
            + valueAmount.toPlainString() + " at risk, cause " + cause + ", SLA due " + dueDate + ").";
        String recommendedAction = "INVESTIGATE_AND_DOCUMENT: Verify supporting documents and follow up with supplier.";
        String suggestedNote = "Investigated " + cause + " for " + vendor + " / " + invoice
            + " (" + valueAmount.toPlainString() + "); requested supplier confirmation.";
        String email = "Subject: Unreconciled Invoice " + invoice + " (" + vendor + ")\n\n"
            + "Hello " + vendor + " Team,\n\nOur reconciliation shows an open "
            + cause.toLowerCase().replace('_', ' ') + " item for invoice " + invoice
            + " (" + valueAmount.toPlainString() + ", target date " + dueDate
            + "). Please send the invoice copy or confirmation.\n\nThank you,\nDeltrix Finance Operations";

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("diagnosis", diagnosis);
        result.put("recommended_action", recommendedAction);
        result.put("suggested_note", suggestedNote);
        result.put("vendor_email_draft", email);
        result.put("mode", "RULES_FALLBACK_COPILOT");
        result.put("contradiction_detected", false);
        return result;
    }

    private Map<String, Object> toRecordMap(SourceRecord r) {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("vendor", r.getVendorRaw());
        map.put("invoice", r.getInvoiceRaw());
        map.put("date", r.getInvoiceDate().toString());
        map.put("amount", r.getAmount().toPlainString());
        return map;
    }

    private Long parseLong(Object val) {
        if (val == null) return null;
        try {
            return Long.parseLong(String.valueOf(val));
        } catch (NumberFormatException ex) {
            return null;
        }
    }

    private BigDecimal parseDecimal(Object val) {
        if (val == null) return BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        try {
            return new BigDecimal(String.valueOf(val)).setScale(2, RoundingMode.HALF_UP);
        } catch (NumberFormatException ex) {
            return BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        }
    }

    private long computeDateGap(String d1, String d2) {
        try {
            return Math.abs(ChronoUnit.DAYS.between(
                java.time.LocalDate.parse(d1),
                java.time.LocalDate.parse(d2)
            ));
        } catch (Exception ex) {
            return 0L;
        }
    }
}
