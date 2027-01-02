package com.deltrix.cases;

import com.deltrix.common.CaseEventType;
import com.deltrix.common.CaseStatus;
import com.deltrix.common.SettingsService;
import com.deltrix.config.ApiException;
import com.deltrix.imports.ImportBatch;
import com.deltrix.imports.ImportBatchRepository;
import com.deltrix.imports.SourceRecord;
import com.deltrix.imports.SourceRecordRepository;

import jakarta.persistence.EntityManager;
import jakarta.persistence.LockModeType;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.time.format.DateTimeParseException;
import java.util.EnumSet;
import java.util.Objects;
import java.util.Set;

@Service
public class CarryOverService {

    // BLOCK 1: Existing dependencies and eligible statuses
    private static final Set<CaseStatus> ELIGIBLE_STATUSES = EnumSet.of(
            CaseStatus.OPEN, CaseStatus.INVESTIGATING, CaseStatus.ESCALATED);

    private final ExceptionCaseRepository caseRepository;
    private final CaseEventRepository eventRepository;
    private final SourceRecordRepository sourceRecordRepository;
    private final ImportBatchRepository importBatchRepository;
    private final SettingsService settingsService;
    private final EntityManager entityManager;

    public CarryOverService(
            ExceptionCaseRepository caseRepository,
            CaseEventRepository eventRepository,
            SourceRecordRepository sourceRecordRepository,
            ImportBatchRepository importBatchRepository,
            SettingsService settingsService,
            EntityManager entityManager) {
        this.caseRepository = caseRepository;
        this.eventRepository = eventRepository;
        this.sourceRecordRepository = sourceRecordRepository;
        this.importBatchRepository = importBatchRepository;
        this.settingsService = settingsService;
        this.entityManager = entityManager;
    }

    // BLOCK 2: Internal single-candidate operation, not CarryOverPort.
    // The caller must select a candidate eligible for this case under the
    // agreed reconciliation/source-side policy. That policy is not defined here.
    @Transactional
    public boolean proposeClosureForCandidate(
            Long clientId, String period, Long caseId, Long candidateRecordId) {

        if (clientId == null || clientId <= 0 || caseId == null || caseId <= 0
                || candidateRecordId == null || candidateRecordId <= 0) {
            throw ApiException.badRequest("Client, case and candidate record IDs are required");
        }
        YearMonth currentPeriod = parsePeriod(period);

        // BLOCK 3: Lock the existing case and recheck eligibility.
        // Refresh is intentional: use current persisted state, not a stale
        // managed instance. Caller must not have unflushed edits to this case.
        ExceptionCase c = caseRepository.findById(caseId)
                .orElseThrow(() -> ApiException.notFound("Case not found: " + caseId));
        if (!Objects.equals(clientId, c.getClientId())) {
            return false;
        }
        entityManager.refresh(c, LockModeType.PESSIMISTIC_WRITE);
        if (!Objects.equals(clientId, c.getClientId())
                || !ELIGIBLE_STATUSES.contains(c.getStatus())
                || !parsePeriod(c.getFirstPeriod()).isBefore(currentPeriod)) {
            return false;
        }

        // BLOCK 4: Verify persisted records and their import-batch provenance.
        SourceRecord original = requireRecord(c.getRecordId());
        SourceRecord candidate = requireRecord(candidateRecordId);
        ImportBatch originalBatch = requireBatch(original.getBatchId());
        ImportBatch candidateBatch = requireBatch(candidate.getBatchId());

        if (!Objects.equals(clientId, originalBatch.getClientId())
                || !Objects.equals(clientId, candidateBatch.getClientId())
                || !Objects.equals(c.getFirstPeriod(), originalBatch.getPeriod())
                || !Objects.equals(period, candidateBatch.getPeriod())
                || Objects.equals(original.getId(), candidate.getId())) {
            return false;
        }

        // BLOCK 5: Exact normalized keys and inclusive monetary tolerance.
        BigDecimal tolerance = settingsService.getMatchTolerance();
        if (tolerance == null || tolerance.signum() < 0) {
            throw new IllegalStateException("Invalid match tolerance setting");
        }
        if (!matches(original, candidate, tolerance)) {
            return false;
        }

        // BLOCK 6: Current-read duplicate check under the case row lock.
        // A locking read avoids an earlier consistent-read snapshot under
        // MySQL REPEATABLE READ. All proposal writers must use the same lock.
        boolean alreadyProposed = !entityManager.createQuery(
                        "select e from CaseEvent e where e.exceptionId = :caseId "
                                + "and e.eventType = :eventType", CaseEvent.class)
                .setParameter("caseId", caseId)
                .setParameter("eventType", CaseEventType.CLOSURE_PROPOSED)
                .setLockMode(LockModeType.PESSIMISTIC_READ)
                .setMaxResults(1)
                .getResultList().isEmpty();
        if (alreadyProposed) {
            return false;
        }

        // BLOCK 7: Append a system audit event only. No case save, status
        // change, owner change, due-date change or explicit version update.
        CaseEvent event = new CaseEvent();
        event.setExceptionId(caseId);
        event.setEventType(CaseEventType.CLOSURE_PROPOSED);
        event.setActorId(null);
        event.setNote("Matching record " + candidateRecordId
                + " found in period " + period + "; human review required.");
        eventRepository.saveAndFlush(event);
        return true;
    }

    // BLOCK 8: Matching and validation helpers
    private boolean matches(SourceRecord original, SourceRecord candidate,
                            BigDecimal tolerance) {
        return original.getVendorNorm() != null
                && !original.getVendorNorm().isBlank()
                && original.getInvoiceNorm() != null
                && !original.getInvoiceNorm().isBlank()
                && original.getVendorNorm().equals(candidate.getVendorNorm())
                && original.getInvoiceNorm().equals(candidate.getInvoiceNorm())
                && original.getAmount() != null && candidate.getAmount() != null
                && original.getAmount().subtract(candidate.getAmount()).abs()
                        .compareTo(tolerance) <= 0;
    }

    private YearMonth parsePeriod(String period) {
        if (period == null || !period.matches("[0-9]{4}-[0-9]{2}")) {
            throw ApiException.badRequest("Period must be YYYY-MM");
        }
        try {
            return YearMonth.parse(period);
        } catch (DateTimeParseException ex) {
            throw ApiException.badRequest("Period must be YYYY-MM");
        }
    }

    private SourceRecord requireRecord(Long id) {
        return sourceRecordRepository.findById(id)
                .orElseThrow(() -> ApiException.notFound("Source record not found: " + id));
    }

    private ImportBatch requireBatch(Long id) {
        return importBatchRepository.findById(id)
                .orElseThrow(() -> ApiException.notFound("Import batch not found: " + id));
    }
}
