
package com.deltrix;

import com.deltrix.cases.CaseDtos;
import com.deltrix.cases.CaseEvent;
import com.deltrix.cases.CaseEventRepository;
import com.deltrix.cases.CaseService;
import com.deltrix.cases.ExceptionCase;
import com.deltrix.cases.ExceptionCaseRepository;

import com.deltrix.common.CaseEventType;
import com.deltrix.common.CaseStatus;
import com.deltrix.common.UserRole;

import com.deltrix.config.ApiException;
import com.deltrix.imports.SourceRecordRepository;
import com.deltrix.security.UserPrincipal;

import jakarta.persistence.EntityManager;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;

import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.any;

@ExtendWith(MockitoExtension.class)
class ReconciliationAndCaseIntegrationTest {

    // BLOCK 1: Test dependencies

    @Mock
    private ExceptionCaseRepository caseRepository;

    @Mock
    private CaseEventRepository eventRepository;

    @Mock
    private SourceRecordRepository sourceRecordRepository;

    @Mock
    private EntityManager entityManager;

    private CaseService caseService;

    private static final Long CASE_ID = 1L;
    private static final Long ACTOR_ID = 10L;
    private static final Long OWNER_ID = 20L;
    private static final Integer VERSION = 0;

    // BLOCK 2: Initialize CaseService

    @BeforeEach
    void setUp() {

        caseService = new CaseService(
                caseRepository,
                eventRepository,
                sourceRecordRepository,
                entityManager);
    }

    // BLOCK 3: Create controlled case fixture

    private ExceptionCase prepareCase(
            CaseStatus status,
            Long ownerId) {

        ExceptionCase c = new ExceptionCase();

        c.setStatus(status);
        c.setOwnerId(ownerId);
        c.setVersion(VERSION);

        when(caseRepository.findById(CASE_ID))
                .thenReturn(Optional.of(c));

        return c;
    }

    // BLOCK 4: Create authenticated actor

    private UserPrincipal actor(UserRole role) {

        UserPrincipal principal =
                mock(UserPrincipal.class);

        lenient().when(principal.getId())
                .thenReturn(ACTOR_ID);

        lenient().when(principal.getRole())
                .thenReturn(role);

        return principal;
    }

    // BLOCK 5: Simulate successful persistence

    private void allowCaseSave() {

        when(caseRepository.saveAndFlush(
                any(ExceptionCase.class)))
                .thenAnswer(invocation ->
                        invocation.getArgument(0));
    }

    private void allowEventSave() {

        when(eventRepository.saveAndFlush(
                any(CaseEvent.class)))
                .thenAnswer(invocation ->
                        invocation.getArgument(0));
    }

    // BLOCK 6: Valid OPEN -> INVESTIGATING

    @Test
    void openCaseCanEnterInvestigationWithOwner() {

        prepareCase(CaseStatus.OPEN, null);

        allowCaseSave();
        allowEventSave();

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.INVESTIGATING,
                        OWNER_ID,
                        VERSION,
                        null);

        ExceptionCase updated =
                caseService.updateCase(
                        CASE_ID,
                        request,
                        actor(UserRole.REVIEWER));

        assertEquals(
                CaseStatus.INVESTIGATING,
                updated.getStatus());

        assertEquals(
                OWNER_ID,
                updated.getOwnerId());

        ArgumentCaptor<CaseEvent> captor =
                ArgumentCaptor.forClass(
                        CaseEvent.class);

        verify(eventRepository, times(2))
                .saveAndFlush(captor.capture());

        List<CaseEvent> events =
                captor.getAllValues();

        assertEquals(
                CaseEventType.OWNER_CHANGED,
                events.get(0).getEventType());

        assertEquals(
                CaseEventType.STATUS_CHANGED,
                events.get(1).getEventType());

        assertEquals(
                ACTOR_ID,
                events.get(0).getActorId());

        assertEquals(
                ACTOR_ID,
                events.get(1).getActorId());
    }

    // BLOCK 7: Investigation requires owner

    @Test
    void investigationWithoutOwnerIsRejected() {

        ExceptionCase c =
                prepareCase(CaseStatus.OPEN, null);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.INVESTIGATING,
                        null,
                        VERSION,
                        null);

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "Owner is required"));

        assertEquals(
                CaseStatus.OPEN,
                c.getStatus());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 8: Resolution requires a note

    @Test
    void resolutionWithoutNoteIsRejected() {

        ExceptionCase c = prepareCase(
                CaseStatus.INVESTIGATING,
                OWNER_ID);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_MATCHED,
                        null,
                        VERSION,
                        "   ");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "non-blank note"));

        assertEquals(
                CaseStatus.INVESTIGATING,
                c.getStatus());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 9: Valid reviewer resolution

    @Test
    void reviewerCanResolveInvestigatingCase() {

        prepareCase(
                CaseStatus.INVESTIGATING,
                OWNER_ID);

        allowCaseSave();
        allowEventSave();

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_MATCHED,
                        null,
                        VERSION,
                        "Matching invoice confirmed.");

        ExceptionCase updated =
                caseService.updateCase(
                        CASE_ID,
                        request,
                        actor(UserRole.REVIEWER));

        assertEquals(
                CaseStatus.RESOLVED_MATCHED,
                updated.getStatus());

        ArgumentCaptor<CaseEvent> captor =
                ArgumentCaptor.forClass(
                        CaseEvent.class);

        verify(eventRepository)
                .saveAndFlush(captor.capture());

        assertEquals(
                CaseEventType.STATUS_CHANGED,
                captor.getValue().getEventType());

        assertEquals(
                "Matching invoice confirmed.",
                captor.getValue().getNote());
    }

    // BLOCK 10: PREPARER cannot resolve cases

    @Test
    void preparerCannotResolveCase() {

        ExceptionCase c = prepareCase(
                CaseStatus.INVESTIGATING,
                OWNER_ID);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_ACCEPTED,
                        null,
                        VERSION,
                        "Variance accepted.");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.PREPARER)));

        assertTrue(
                error.getMessage().contains(
                        "PREPARER cannot resolve"));

        assertEquals(
                CaseStatus.INVESTIGATING,
                c.getStatus());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 11: REVIEWER cannot resolve ESCALATED

    @Test
    void reviewerCannotResolveEscalatedCase() {

        ExceptionCase c = prepareCase(
                CaseStatus.ESCALATED,
                OWNER_ID);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_MATCHED,
                        null,
                        VERSION,
                        "Invoice verified.");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "Only ADMIN or MANAGER"));

        assertEquals(
                CaseStatus.ESCALATED,
                c.getStatus());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 12: ADMIN escalation override

    @Test
    void adminCanResolveEscalatedCase() {

        prepareCase(
                CaseStatus.ESCALATED,
                OWNER_ID);

        allowCaseSave();
        allowEventSave();

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_MATCHED,
                        null,
                        VERSION,
                        "Administrator approved resolution.");

        ExceptionCase updated =
                caseService.updateCase(
                        CASE_ID,
                        request,
                        actor(UserRole.ADMIN));

        assertEquals(
                CaseStatus.RESOLVED_MATCHED,
                updated.getStatus());

        verify(eventRepository)
                .saveAndFlush(any(CaseEvent.class));
    }

    // BLOCK 13: MANAGER escalation override

    @Test
    void managerCanResolveEscalatedCase() {

        prepareCase(
                CaseStatus.ESCALATED,
                OWNER_ID);

        allowCaseSave();
        allowEventSave();

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_ACCEPTED,
                        null,
                        VERSION,
                        "Manager accepted variance.");

        ExceptionCase updated =
                caseService.updateCase(
                        CASE_ID,
                        request,
                        actor(UserRole.MANAGER));

        assertEquals(
                CaseStatus.RESOLVED_ACCEPTED,
                updated.getStatus());

        verify(eventRepository)
                .saveAndFlush(any(CaseEvent.class));
    }

    // BLOCK 14: Missing version validation

    @Test
    void missingVersionIsRejected() {

        prepareCase(
                CaseStatus.OPEN,
                OWNER_ID);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.INVESTIGATING,
                        OWNER_ID,
                        null,
                        null);

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "Version is required"));

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 15: Stale version validation

    @Test
    void staleVersionDoesNotOverwriteCase() {

        ExceptionCase c = prepareCase(
                CaseStatus.INVESTIGATING,
                OWNER_ID);

        c.setVersion(2);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_MATCHED,
                        null,
                        1,
                        "Stale browser update.");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "modified by another user"));

        assertEquals(
                CaseStatus.INVESTIGATING,
                c.getStatus());

        assertEquals(
                Integer.valueOf(2),
                c.getVersion());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 16: Illegal state transition

    @Test
    void openCaseCannotResolveDirectly() {

        ExceptionCase c = prepareCase(
                CaseStatus.OPEN,
                OWNER_ID);

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.RESOLVED_MATCHED,
                        null,
                        VERSION,
                        "Attempting direct closure.");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.ADMIN)));

        assertTrue(
                error.getMessage().contains(
                        "Invalid status transition"));

        assertEquals(
                CaseStatus.OPEN,
                c.getStatus());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 17: Manual append-only note

    @Test
    void authenticatedUserCanAppendNote() {

        ExceptionCase c = prepareCase(
                CaseStatus.OPEN,
                null);

        allowEventSave();

        CaseDtos.CreateEventRequest request =
                new CaseDtos.CreateEventRequest(
                        CaseEventType.NOTE,
                        "Supplier contacted.");

        CaseDtos.CaseEventResponse response =
                caseService.addEvent(
                        CASE_ID,
                        request,
                        actor(UserRole.PREPARER));

        assertEquals(
                CaseEventType.NOTE,
                response.eventType());

        assertEquals(
                "Supplier contacted.",
                response.note());

        assertEquals(
                ACTOR_ID,
                response.actorId());

        assertEquals(
                CaseStatus.OPEN,
                c.getStatus());

        ArgumentCaptor<CaseEvent> captor =
                ArgumentCaptor.forClass(
                        CaseEvent.class);

        verify(eventRepository)
                .saveAndFlush(captor.capture());

        assertEquals(
                CASE_ID,
                captor.getValue().getExceptionId());

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));
    }

    // BLOCK 18: Reject manually fabricated system events

    @Test
    void manualClosureProposalIsRejected() {

        prepareCase(
                CaseStatus.OPEN,
                null);

        CaseDtos.CreateEventRequest request =
                new CaseDtos.CreateEventRequest(
                        CaseEventType.CLOSURE_PROPOSED,
                        "Manual closure proposal.");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.addEvent(
                                CASE_ID,
                                request,
                                actor(UserRole.ADMIN)));

        assertTrue(
                error.getMessage().contains(
                        "Only NOTE events"));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 19: Reject blank notes

    @Test
    void blankManualNoteIsRejected() {

        prepareCase(
                CaseStatus.OPEN,
                null);

        CaseDtos.CreateEventRequest request =
                new CaseDtos.CreateEventRequest(
                        CaseEventType.NOTE,
                        "   ");

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.addEvent(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "non-blank note"));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 20: Enforce database note length

    @Test
    void oversizedNoteIsRejected() {

        prepareCase(
                CaseStatus.OPEN,
                null);

        CaseDtos.CreateEventRequest request =
                new CaseDtos.CreateEventRequest(
                        CaseEventType.NOTE,
                        "x".repeat(501));

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.addEvent(
                                CASE_ID,
                                request,
                                actor(UserRole.REVIEWER)));

        assertTrue(
                error.getMessage().contains(
                        "500 characters"));

        verifyNoInteractions(eventRepository);
    }

    // BLOCK 21: Missing case validation

    @Test
    void missingCaseIsRejected() {

        when(caseRepository.findById(CASE_ID))
                .thenReturn(Optional.empty());

        CaseDtos.PatchCaseRequest request =
                new CaseDtos.PatchCaseRequest(
                        CaseStatus.INVESTIGATING,
                        OWNER_ID,
                        VERSION,
                        null);

        ApiException error =
                assertThrows(
                        ApiException.class,
                        () -> caseService.updateCase(
                                CASE_ID,
                                request,
                                actor(UserRole.ADMIN)));

        assertTrue(
                error.getMessage().contains(
                        "Case not found"));

        verify(caseRepository, never())
                .saveAndFlush(any(ExceptionCase.class));

        verifyNoInteractions(eventRepository);
    }
}
