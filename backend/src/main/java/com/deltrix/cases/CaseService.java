package com.deltrix.cases;

import com.deltrix.config.ApiException;
import com.deltrix.common.CaseStatus;

import java.util.Objects;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import com.deltrix.common.CaseEventType;
import com.deltrix.common.UserRole;
import com.deltrix.imports.SourceRecordRepository;
import com.deltrix.security.UserPrincipal;

import jakarta.persistence.EntityManager;
import jakarta.transaction.Transactional;

@Service
public class CaseService {

    // BLOCK 1: Dependencies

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

    public ExceptionCase getCase(Long caseId) {
        return requireCase(caseId);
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
    // Internal operation; not the final REST response.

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

        return new CaseDtos.CaseEventResponse(
                saved.getId(),
                saved.getEventType(),
                saved.getActorId(),
                saved.getNote(),
                saved.getCreatedAt());
    }
}