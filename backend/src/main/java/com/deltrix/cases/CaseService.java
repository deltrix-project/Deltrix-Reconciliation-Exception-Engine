package com.deltrix.cases;

import com.deltrix.config.ApiException;
import com.deltrix.common.CaseStatus;
import com.deltrix.common.CaseEventType;
import com.deltrix.common.UserRole;
import com.deltrix.common.ExceptionCause;
import com.deltrix.common.SettingsService;
import com.deltrix.common.Source;

import com.deltrix.imports.SourceRecord;
import com.deltrix.imports.SourceRecordRepository;
import com.deltrix.security.UserPrincipal;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import jakarta.persistence.EntityManager;

import java.math.BigDecimal;
import java.math.RoundingMode;

import java.time.LocalDate;
import java.time.YearMonth;
import java.time.format.DateTimeParseException;
import java.time.temporal.ChronoUnit;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Objects;

@Service
public class CaseService {

    // BLOCK 1: Repository dependencies

    private final ExceptionCaseRepository caseRepository;
    private final CaseEventRepository eventRepository;
    private final SourceRecordRepository sourceRecordRepository;
    private final EntityManager entityManager;

    // BLOCK 2: Constructor injection

    public CaseService(
            ExceptionCaseRepository caseRepository,
            CaseEventRepository eventRepository,
            SourceRecordRepository sourceRecordRepository,
            EntityManager entityManager) {

        this.caseRepository = caseRepository;
        this.eventRepository = eventRepository;
        this.sourceRecordRepository = sourceRecordRepository;
        this.entityManager = entityManager;
    }

    // BLOCK 3: Case lookup

    private ExceptionCase requireCase(Long caseId) {

        return caseRepository.findById(caseId)
                .orElseThrow(() ->
                        ApiException.notFound(
                                "Case not found: " + caseId));
    }

    // BLOCK 4: Version validation

    private void validateVersion(
            ExceptionCase c,
            Integer version) {

        if (version == null) {
            throw ApiException.badRequest(
                    "Version is required");
        }

        if (!Objects.equals(version, c.getVersion())) {

            throw ApiException.conflict(
                    "Case was modified by another user; "
                    + "please refresh and try again");
        }
    }

    // BLOCK 5: Resolution status helper

    private boolean isResolution(CaseStatus status) {

        return status == CaseStatus.RESOLVED_MATCHED
                || status == CaseStatus.RESOLVED_ACCEPTED;
    }

    // BLOCK 6: Role-based validation

    private void validateRole(
            CaseStatus current,
            CaseStatus target,
            UserRole role) {

        if (isResolution(target)
                && role == UserRole.PREPARER) {

            throw new ApiException(
                    HttpStatus.FORBIDDEN,
                    "PREPARER cannot resolve cases");
        }

        if (current == CaseStatus.ESCALATED
                && isResolution(target)
                && role != UserRole.ADMIN
                && role != UserRole.MANAGER) {

            throw ApiException.badRequest(
                    "Only ADMIN or MANAGER can resolve "
                    + "escalated cases");
        }
    }

    // BLOCK 7: State machine

    private boolean isAllowedTransition(
            CaseStatus current,
            CaseStatus target) {

        return switch (current) {

            case OPEN ->
                    target == CaseStatus.INVESTIGATING;

            case INVESTIGATING ->
                    isResolution(target)
                            || target == CaseStatus.ESCALATED;

            case ESCALATED ->
                    target == CaseStatus.INVESTIGATING
                            || isResolution(target);

            default -> false;
        };
    }

    // BLOCK 8: Mandatory field validation

    private void requireOwner(Long ownerId) {

        if (ownerId == null) {
            throw ApiException.badRequest(
                    "Owner is required for investigation");
        }
    }

    private void requireNote(String note) {

        if (note == null || note.isBlank()) {
            throw ApiException.badRequest(
                    "A non-blank note is required");
        }
    }

    private void validateNoteLength(String note) {

        if (note != null && note.length() > 500) {
            throw ApiException.badRequest(
                    "Note must not exceed 500 characters");
        }
    }

    // BLOCK 9: Combined transition validation

    private void validateTransition(
            CaseStatus current,
            CaseStatus target,
            Long effectiveOwnerId,
            String note,
            UserRole role) {

        if (target == null) {
            return;
        }

        validateRole(current, target, role);

        if (current == target) {
            return;
        }

        if (!isAllowedTransition(current, target)) {

            throw ApiException.badRequest(
                    "Invalid status transition: "
                            + current + " -> " + target);
        }

        if (current == CaseStatus.OPEN
                && target == CaseStatus.INVESTIGATING) {

            requireOwner(effectiveOwnerId);
        }

        if (current == CaseStatus.INVESTIGATING
                || current == CaseStatus.ESCALATED) {

            requireNote(note);
        }
    }

    // BLOCK 10: Append-only audit event

    private CaseEvent appendEvent(
            Long caseId,
            CaseEventType eventType,
            Long actorId,
            String note) {

        validateNoteLength(note);

        CaseEvent event = new CaseEvent();

        event.setExceptionId(caseId);
        event.setEventType(eventType);
        event.setActorId(actorId);
        event.setNote(note);

        CaseEvent saved = eventRepository.saveAndFlush(event);

        entityManager.refresh(saved);

        return saved;
    }

    // BLOCK 11: Transactional case update

    @Transactional
    public ExceptionCase updateCase(
            Long caseId,
            CaseDtos.PatchCaseRequest request,
            UserPrincipal actor) {

        ExceptionCase c = requireCase(caseId);

        validateVersion(c, request.version());
        validateNoteLength(request.note());

        CaseStatus oldStatus = c.getStatus();
        Long oldOwnerId = c.getOwnerId();

        CaseStatus targetStatus = request.status() != null
                ? request.status()
                : oldStatus;

        Long effectiveOwnerId = request.ownerId() != null
                ? request.ownerId()
                : oldOwnerId;

        validateTransition(
                oldStatus,
                request.status(),
                effectiveOwnerId,
                request.note(),
                actor.getRole());

        boolean ownerChanged =
                !Objects.equals(oldOwnerId, effectiveOwnerId);

        boolean statusChanged =
                oldStatus != targetStatus;

        if (ownerChanged) {
            c.setOwnerId(effectiveOwnerId);
        }

        if (statusChanged) {
            c.setStatus(targetStatus);
        }

        ExceptionCase saved = caseRepository.saveAndFlush(c);

        if (ownerChanged) {

            appendEvent(
                    saved.getId(),
                    CaseEventType.OWNER_CHANGED,
                    actor.getId(),
                    "Owner changed from " + oldOwnerId
                            + " to " + effectiveOwnerId);
        }

        if (statusChanged) {

            appendEvent(
                    saved.getId(),
                    CaseEventType.STATUS_CHANGED,
                    actor.getId(),
                    request.note());
        }

        return saved;
    }

    // BLOCK 12: Add a user note

    @Transactional
    public CaseDtos.CaseEventResponse addEvent(
            Long caseId,
            CaseDtos.CreateEventRequest request,
            UserPrincipal actor) {

        requireCase(caseId);

        if (request.type() != CaseEventType.NOTE) {

            throw ApiException.badRequest(
                    "Only NOTE events can be added manually");
        }

        requireNote(request.note());

        CaseEvent saved = appendEvent(
                caseId,
                CaseEventType.NOTE,
                actor.getId(),
                request.note());

        return toEventResponse(saved);
    }

    // BLOCK 13: Repository filtering

    private List<ExceptionCase> filterCases(
            CaseStatus status,
            Long clientId) {

        if (clientId != null && status != null) {

            return caseRepository.findByClientIdAndStatus(
                    clientId, status);
        }

        if (clientId != null) {
            return caseRepository.findByClientId(clientId);
        }

        if (status != null) {
            return caseRepository.findByStatus(status);
        }

        return caseRepository.findAll();
    }

    // BLOCK 14: Source record retrieval

    private SourceRecord requireSourceRecord(Long recordId) {

        return sourceRecordRepository.findById(recordId)
                .orElseThrow(() ->
                        ApiException.notFound(
                                "Source record not found: " + recordId));
    }

    // BLOCK 15: Chronological audit timeline

    private List<CaseEvent> loadEvents(Long caseId) {

        return eventRepository
                .findByExceptionIdOrderByCreatedAtAscIdAsc(caseId);
    }

    // BLOCK 16: Calculate exception lifecycle age

    private int calculateAgeDays(
            ExceptionCase c,
            List<CaseEvent> events,
            LocalDate today) {

        LocalDate createdDate = events.stream()

                .filter(event ->
                        event.getEventType()
                                == CaseEventType.CREATED)

                .filter(event ->
                        event.getCreatedAt() != null)

                .map(event ->
                        event.getCreatedAt().toLocalDate())

                .min(LocalDate::compareTo)

                .orElseGet(() ->
                        YearMonth.parse(c.getFirstPeriod())
                                .atDay(1));

        long ageDays = ChronoUnit.DAYS.between(
                createdDate, today);

        return Math.toIntExact(
                Math.max(0L, ageDays));
    }

    // BLOCK 17: Priority calculation

    private BigDecimal calculatePriority(
            ExceptionCase c,
            int ageDays,
            LocalDate today) {

        return CasePriority.calculate(
                        c.getValueAmount(),
                        ageDays,
                        c.getDueDate(),
                        today)

                .setScale(2, RoundingMode.HALF_UP);
    }

    // BLOCK 18: Detect closure proposal

    private boolean hasClosureProposal(
            List<CaseEvent> events) {

        return events.stream().anyMatch(event ->
                event.getEventType()
                        == CaseEventType.CLOSURE_PROPOSED);
    }

    // BLOCK 19: Worklist response mapping

    private CaseDtos.CaseListResponse toListResponse(
            ExceptionCase c,
            LocalDate today) {

        SourceRecord record =
                requireSourceRecord(c.getRecordId());

        List<CaseEvent> events =
                loadEvents(c.getId());

        int ageDays =
                calculateAgeDays(c, events, today);

        BigDecimal priorityScore =
                calculatePriority(c, ageDays, today);

        boolean closureProposed =
                hasClosureProposal(events);

        return new CaseDtos.CaseListResponse(
                c.getId(),
                record.getVendorRaw(),
                record.getInvoiceRaw(),
                c.getValueAmount(),
                ageDays,
                c.getStatus(),
                c.getDueDate(),
                c.getOwnerId(),
                c.getCause(),
                CaseGuidance.nextStep(c, closureProposed),
                priorityScore);
    }

    // BLOCK 20: Sorting strategy

    private Comparator<CaseDtos.CaseListResponse>
            selectComparator(String sort) {

        String sortBy = sort == null || sort.isBlank()
                ? "priority"
                : sort.trim().toLowerCase(Locale.ROOT);

        Comparator<CaseDtos.CaseListResponse> comparator =
                switch (sortBy) {

                    case "priority" ->
                            Comparator.comparing(
                                    CaseDtos.CaseListResponse::priorityScore)
                                    .reversed();

                    case "duedate", "due_date" ->
                            Comparator.comparing(
                                    CaseDtos.CaseListResponse::dueDate,
                                    Comparator.nullsLast(
                                            Comparator.naturalOrder()));

                    case "age" ->
                            Comparator.comparingInt(
                                    CaseDtos.CaseListResponse::ageDays)
                                    .reversed();

                    default ->
                            throw ApiException.badRequest(
                                    "Invalid case sort: " + sort);
                };

        return comparator.thenComparing(
                CaseDtos.CaseListResponse::caseId);
    }

    // BLOCK 21: Public case listing

    @Transactional(readOnly = true)
    public List<CaseDtos.CaseListResponse> listCases(
            CaseStatus status,
            String sort,
            Long clientId) {

        Comparator<CaseDtos.CaseListResponse> comparator =
                selectComparator(sort);

        LocalDate today = LocalDate.now();

        List<ExceptionCase> cases =
                filterCases(status, clientId);

        List<CaseDtos.CaseListResponse> responses =
                new ArrayList<>();

        for (ExceptionCase c : cases) {

            responses.add(
                    toListResponse(c, today));
        }

        responses.sort(comparator);

        return responses;
    }

    // BLOCK 22: Source record response mapping

    private CaseDtos.SourceRecordResponse toRecordResponse(
            SourceRecord record) {

        return new CaseDtos.SourceRecordResponse(
                record.getId(),
                record.getVendorRaw(),
                record.getInvoiceRaw(),
                record.getInvoiceDate(),
                record.getAmount());
    }

    // BLOCK 23: Audit event response mapping

    private CaseDtos.CaseEventResponse toEventResponse(
            CaseEvent event) {

        return new CaseDtos.CaseEventResponse(
                event.getId(),
                event.getEventType(),
                event.getActorId(),
                event.getNote(),
                event.getCreatedAt());
    }

    // BLOCK 24: Complete case detail response

    @Transactional(readOnly = true)
    public CaseDtos.CaseDetailResponse getCase(Long caseId) {

        ExceptionCase c = requireCase(caseId);

        SourceRecord record =
                requireSourceRecord(c.getRecordId());

        List<CaseEvent> events =
                loadEvents(c.getId());

        LocalDate today = LocalDate.now();

        int ageDays =
                calculateAgeDays(c, events, today);

        BigDecimal priorityScore =
                calculatePriority(c, ageDays, today);

        boolean closureProposed =
                hasClosureProposal(events);

        List<CaseDtos.CaseEventResponse> eventResponses =
                events.stream()
                        .map(this::toEventResponse)
                        .toList();

        return new CaseDtos.CaseDetailResponse(
                c.getId(),
                c.getClientId(),
                c.getFirstPeriod(),
                record.getVendorRaw(),
                record.getInvoiceRaw(),
                c.getValueAmount(),
                ageDays,
                c.getStatus(),
                c.getDueDate(),
                c.getOwnerId(),
                c.getCause(),
                CaseGuidance.nextStep(c, closureProposed),
                CaseGuidance.explanation(c, closureProposed),
                c.getVersion(),
                priorityScore,
                toRecordResponse(record),
                eventResponses);
    }

    // BLOCK 25: Contract-compliant PATCH response

    @Transactional
    public CaseDtos.CaseDetailResponse patchCase(
            Long caseId,
            CaseDtos.PatchCaseRequest request,
            UserPrincipal actor) {

        updateCase(caseId, request, actor);

        return getCase(caseId);
    }

    // BLOCK 26: Internal unmatched-record creation (not an HTTP endpoint)
    // The reconciliation caller must supply a verified client/period,
    // persisted record, and a current SettingsService.getSettings() snapshot.
    @Transactional
    public ExceptionCase createUnmatchedCase(
            Long clientId,
            String period,
            SourceRecord record,
            Source source,
            BigDecimal valueAmount,
            SettingsService.SettingsPayload settings) {

        if (source == null) {
            throw ApiException.badRequest("Source is required");
        }

        ExceptionCause cause = switch (source) {
            case BOOKS -> ExceptionCause.MISSING_IN_SUPPLIER_DATA;
            case SUPPLIER -> ExceptionCause.MISSING_IN_BOOKS;
        };

        return createOpenCase(clientId, period, record, cause,
                valueAmount, settings, LocalDate.now());
    }

    // BLOCK 27: Shared creation and SLA calculation
    // Called inside a transaction. Rejected-pair wiring will reuse this
    // after its record selection and value semantics are confirmed.
    private ExceptionCase createOpenCase(
            Long clientId,
            String period,
            SourceRecord record,
            ExceptionCause cause,
            BigDecimal valueAmount,
            SettingsService.SettingsPayload settings,
            LocalDate today) {

        if (clientId == null || clientId <= 0
                || record == null || record.getId() == null) {
            throw ApiException.badRequest(
                    "A client and persisted source record are required");
        }

        if (period == null || !period.matches("[0-9]{4}-[0-9]{2}")) {
            throw ApiException.badRequest("Period must be YYYY-MM");
        }
        try {
            YearMonth.parse(period);
        } catch (DateTimeParseException ex) {
            throw ApiException.badRequest("Period must be YYYY-MM");
        }

        if (cause == null || valueAmount == null
                || valueAmount.signum() < 0 || settings == null) {
            throw ApiException.badRequest(
                    "Cause, non-negative value and settings are required");
        }

        BigDecimal exactValue;
        try {
            exactValue = valueAmount.setScale(2, RoundingMode.UNNECESSARY);
        } catch (ArithmeticException ex) {
            throw ApiException.badRequest("Exception value must fit scale 2");
        }
        if (exactValue.precision() > 15) {
            throw ApiException.badRequest("Exception value exceeds DECIMAL(15,2)");
        }

        int dueDays = settings.dueDaysByCause() == null
                ? settings.dueDaysDefault()
                : settings.dueDaysByCause().getOrDefault(
                        cause.name(), settings.dueDaysDefault());
        if (dueDays < 1) {
            throw new IllegalStateException("Invalid case SLA setting");
        }

        ExceptionCase c = new ExceptionCase();
        c.setClientId(clientId);
        c.setFirstPeriod(period);
        c.setRecordId(record.getId());
        c.setCause(cause);
        c.setValueAmount(exactValue);
        c.setStatus(CaseStatus.OPEN);
        c.setOwnerId(null);
        c.setDueDate(today.plusDays(dueDays));
        // Leave @Version unset for a new entity; Hibernate initializes it to 0.

        ExceptionCase saved = caseRepository.saveAndFlush(c);

        // BLOCK 28: Append the system-created audit event atomically
        appendEvent(saved.getId(), CaseEventType.CREATED, null,
                "Exception created: " + cause.name());

        return saved;
    }
}
