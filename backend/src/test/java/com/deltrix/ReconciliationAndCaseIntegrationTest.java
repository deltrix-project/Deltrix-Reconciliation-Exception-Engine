package com.deltrix;

import com.deltrix.cases.CarryOverService;
import com.deltrix.cases.CaseDtos;
import com.deltrix.cases.CaseEvent;
import com.deltrix.cases.CaseEventRepository;
import com.deltrix.cases.CaseService;
import com.deltrix.cases.ExceptionCase;
import com.deltrix.cases.ExceptionCaseRepository;

import com.deltrix.common.CaseEventType;
import com.deltrix.common.CaseStatus;
import com.deltrix.common.UserRole;
import com.deltrix.common.ExceptionCause;
import com.deltrix.common.SettingsService;
import com.deltrix.common.Source;

import com.deltrix.config.ApiException;
import com.deltrix.imports.ImportBatch;
import com.deltrix.imports.ImportBatchRepository;
import com.deltrix.imports.SourceRecordRepository;
import com.deltrix.imports.SourceRecord;
import com.deltrix.security.UserPrincipal;

import jakarta.persistence.EntityManager;
import jakarta.persistence.LockModeType;
import jakarta.persistence.TypedQuery;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;

import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Map;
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

    // BLOCK 22: Creation fixtures and simulated generated identifiers

    private SourceRecord persistedRecord() {
        SourceRecord record = mock(SourceRecord.class);
        when(record.getId()).thenReturn(42L);
        return record;
    }

    private SettingsService.SettingsPayload creationSettings(
            int defaultDays, Map<String, Integer> causeDays) {
        return new SettingsService.SettingsPayload(
                new BigDecimal("1.00"),
                new BigDecimal("0.90"),
                new BigDecimal("0.30"),
                defaultDays,
                causeDays);
    }

    private void allowNewCaseSave() {
        when(caseRepository.saveAndFlush(any(ExceptionCase.class)))
                .thenAnswer(invocation -> {
                    ExceptionCase c = invocation.getArgument(0);
                    // These are simulated database-generated values,
                    // not proof of real Hibernate version initialization.
                    assertNull(c.getId());
                    assertNull(c.getVersion());
                    c.setId(CASE_ID);
                    c.setVersion(0);
                    return c;
                });
        allowEventSave();
    }

    private void assertNoCreationWrites() {
        verifyNoInteractions(caseRepository, eventRepository, entityManager);
    }

    // BLOCK 23: Deterministic causes and cause-specific SLA

    @Test
    void unmatchedBooksCreatesOpenCaseAndCreatedEvent() {
        SourceRecord record = persistedRecord();
        allowNewCaseSave();
        LocalDate before = LocalDate.now();

        ExceptionCase created = caseService.createUnmatchedCase(
                7L, "2026-12", record, Source.BOOKS,
                new BigDecimal("1250.50"),
                creationSettings(9, Map.of("MISSING_IN_SUPPLIER_DATA", 7)));

        LocalDate after = LocalDate.now();
        assertEquals(CASE_ID, created.getId());
        assertEquals(7L, created.getClientId());
        assertEquals("2026-12", created.getFirstPeriod());
        assertEquals(42L, created.getRecordId());
        assertEquals(ExceptionCause.MISSING_IN_SUPPLIER_DATA, created.getCause());
        assertEquals(new BigDecimal("1250.50"), created.getValueAmount());
        assertEquals(CaseStatus.OPEN, created.getStatus());
        assertNull(created.getOwnerId());
        assertFalse(created.getDueDate().isBefore(before.plusDays(7)));
        assertFalse(created.getDueDate().isAfter(after.plusDays(7)));

        ArgumentCaptor<CaseEvent> captor = ArgumentCaptor.forClass(CaseEvent.class);
        var order = inOrder(caseRepository, eventRepository, entityManager);
        order.verify(caseRepository).saveAndFlush(created);
        order.verify(eventRepository).saveAndFlush(captor.capture());
        CaseEvent event = captor.getValue();
        assertEquals(CASE_ID, event.getExceptionId());
        assertEquals(CaseEventType.CREATED, event.getEventType());
        assertNull(event.getActorId());
        assertTrue(event.getNote().contains("MISSING_IN_SUPPLIER_DATA"));
        order.verify(entityManager).refresh(event);
        order.verifyNoMoreInteractions();
    }

    @Test
    void unmatchedSupplierUsesSupplierSpecificCauseAndSla() {
        SourceRecord record = persistedRecord();
        allowNewCaseSave();
        LocalDate before = LocalDate.now();

        ExceptionCase created = caseService.createUnmatchedCase(
                7L, "2026-12", record, Source.SUPPLIER,
                new BigDecimal("80.00"),
                creationSettings(9, Map.of("MISSING_IN_BOOKS", 3)));

        LocalDate after = LocalDate.now();
        assertEquals(ExceptionCause.MISSING_IN_BOOKS, created.getCause());
        assertEquals(CaseStatus.OPEN, created.getStatus());
        assertNull(created.getOwnerId());
        assertFalse(created.getDueDate().isBefore(before.plusDays(3)));
        assertFalse(created.getDueDate().isAfter(after.plusDays(3)));
        verify(eventRepository).saveAndFlush(any(CaseEvent.class));
    }

    // BLOCK 24: Default SLA and exact money

    @Test
    void missingCauseOverrideUsesDefaultSla() {
        SourceRecord record = persistedRecord();
        allowNewCaseSave();
        LocalDate before = LocalDate.now();

        ExceptionCase created = caseService.createUnmatchedCase(
                7L, "2026-12", record, Source.BOOKS,
                new BigDecimal("100"), creationSettings(11, Map.of()));

        LocalDate after = LocalDate.now();
        assertFalse(created.getDueDate().isBefore(before.plusDays(11)));
        assertFalse(created.getDueDate().isAfter(after.plusDays(11)));
        assertEquals(new BigDecimal("100.00"), created.getValueAmount());
        verify(eventRepository).saveAndFlush(any(CaseEvent.class));
    }

    @Test
    void nullCauseOverridesUseDefaultSla() {
        SourceRecord record = persistedRecord();
        allowNewCaseSave();
        LocalDate before = LocalDate.now();

        ExceptionCase created = caseService.createUnmatchedCase(
                7L, "2026-12", record, Source.SUPPLIER,
                new BigDecimal("9999999999999.99"), creationSettings(6, null));

        LocalDate after = LocalDate.now();
        assertEquals(new BigDecimal("9999999999999.99"), created.getValueAmount());
        assertFalse(created.getDueDate().isBefore(before.plusDays(6)));
        assertFalse(created.getDueDate().isAfter(after.plusDays(6)));
        verify(eventRepository).saveAndFlush(any(CaseEvent.class));
    }

    // BLOCK 25: Invalid inputs must not create cases or audit events

    @Test
    void invalidCreationPeriodIsRejected() {
        SourceRecord record = persistedRecord();
        for (String period : List.of("2026-13", "2026-2", "not-a-period")) {
            ApiException error = assertThrows(ApiException.class,
                    () -> caseService.createUnmatchedCase(
                            7L, period, record, Source.BOOKS,
                            new BigDecimal("100.00"), creationSettings(7, Map.of())));
            assertTrue(error.getMessage().contains("YYYY-MM"));
        }
        assertNoCreationWrites();
    }

    @Test
    void negativeCreationValueIsRejected() {
        SourceRecord record = persistedRecord();
        ApiException error = assertThrows(ApiException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, Source.BOOKS,
                        new BigDecimal("-0.01"), creationSettings(7, Map.of())));
        assertTrue(error.getMessage().contains("non-negative"));
        assertNoCreationWrites();
    }

    @Test
    void excessiveMoneyScaleIsRejectedWithoutRounding() {
        SourceRecord record = persistedRecord();
        ApiException error = assertThrows(ApiException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, Source.BOOKS,
                        new BigDecimal("1.001"), creationSettings(7, Map.of())));
        assertTrue(error.getMessage().contains("scale 2"));
        assertNoCreationWrites();
    }

    @Test
    void excessiveMoneyPrecisionIsRejected() {
        SourceRecord record = persistedRecord();
        ApiException error = assertThrows(ApiException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, Source.BOOKS,
                        new BigDecimal("10000000000000.00"), creationSettings(7, Map.of())));
        assertTrue(error.getMessage().contains("DECIMAL(15,2)"));
        assertNoCreationWrites();
    }

    @Test
    void unpersistedRecordIsRejected() {
        SourceRecord record = mock(SourceRecord.class);
        ApiException error = assertThrows(ApiException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, Source.BOOKS,
                        new BigDecimal("100.00"), creationSettings(7, Map.of())));
        assertTrue(error.getMessage().contains("persisted source record"));
        assertNoCreationWrites();
    }

    @Test
    void missingSourceIsRejected() {
        SourceRecord record = mock(SourceRecord.class);
        ApiException error = assertThrows(ApiException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, null,
                        new BigDecimal("100.00"), creationSettings(7, Map.of())));
        assertTrue(error.getMessage().contains("Source is required"));
        assertNoCreationWrites();
    }

    @Test
    void invalidSlaSettingIsRejected() {
        SourceRecord record = persistedRecord();
        assertThrows(IllegalStateException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, Source.BOOKS,
                        new BigDecimal("100.00"), creationSettings(0, Map.of())));
        assertNoCreationWrites();
    }

    // BLOCK 26: Audit failure is propagated to the transactional caller

    @Test
    void createdEventFailureIsNotSwallowed() {
        SourceRecord record = persistedRecord();
        when(caseRepository.saveAndFlush(any(ExceptionCase.class)))
                .thenAnswer(invocation -> {
                    ExceptionCase c = invocation.getArgument(0);
                    c.setId(CASE_ID);
                    c.setVersion(0);
                    return c;
                });
        IllegalStateException failure = new IllegalStateException("Audit persistence failed");
        when(eventRepository.saveAndFlush(any(CaseEvent.class))).thenThrow(failure);

        assertSame(failure, assertThrows(IllegalStateException.class,
                () -> caseService.createUnmatchedCase(
                        7L, "2026-12", record, Source.BOOKS,
                        new BigDecimal("100.00"), creationSettings(7, Map.of()))));
        verify(caseRepository).saveAndFlush(any(ExceptionCase.class));
        verify(eventRepository).saveAndFlush(any(CaseEvent.class));
        verifyNoInteractions(entityManager);
        // A real database-backed test is still needed to prove rollback.
    }


    // BLOCK 27: Carry-over dependencies and fixtures
    @Mock
    private ImportBatchRepository carryBatchRepository;

    @Mock
    private SettingsService carrySettingsService;

    @Mock
    private TypedQuery<CaseEvent> carryProposalQuery;

    private CarryOverService carryService() {
        return new CarryOverService(caseRepository, eventRepository,
                sourceRecordRepository, carryBatchRepository,
                carrySettingsService, entityManager);
    }

    private ExceptionCase carryCase(CaseStatus status, Long clientId, String period) {
        ExceptionCase c = new ExceptionCase();
        c.setId(CASE_ID);
        c.setClientId(clientId);
        c.setFirstPeriod(period);
        c.setStatus(status);
        c.setOwnerId(OWNER_ID);
        c.setVersion(3);
        c.setRecordId(101L);
        c.setDueDate(LocalDate.of(2026, 11, 30));
        when(caseRepository.findById(CASE_ID)).thenReturn(Optional.of(c));
        return c;
    }

    private SourceRecord carryRecord(Long id, Long batchId) {
        SourceRecord record = mock(SourceRecord.class);
        when(record.getBatchId()).thenReturn(batchId);
        when(sourceRecordRepository.findById(id)).thenReturn(Optional.of(record));
        return record;
    }

    private void carryBatches(Long candidateClient, String candidatePeriod) {
        ImportBatch original = new ImportBatch(7L, Source.BOOKS,
                "2026-11", "original", 1, 0);
        ImportBatch candidate = new ImportBatch(candidateClient, Source.SUPPLIER,
                candidatePeriod, "candidate", 1, 0);
        when(carryBatchRepository.findById(201L)).thenReturn(Optional.of(original));
        when(carryBatchRepository.findById(202L)).thenReturn(Optional.of(candidate));
    }

    private void carryMatchingRecords(String vendor, String invoice, String amount) {
        SourceRecord original = carryRecord(101L, 201L);
        SourceRecord candidate = carryRecord(102L, 202L);
        carryBatches(7L, "2026-12");
        when(original.getId()).thenReturn(101L);
        when(candidate.getId()).thenReturn(102L);
        when(carrySettingsService.getMatchTolerance()).thenReturn(new BigDecimal("1.00"));
        when(original.getVendorNorm()).thenReturn("VENDOR1");
        when(original.getInvoiceNorm()).thenReturn("INV1001");
        when(candidate.getVendorNorm()).thenReturn(vendor);
        // Short-circuit comparisons do not access every field on mismatches.
        lenient().when(candidate.getInvoiceNorm()).thenReturn(invoice);
        lenient().when(original.getAmount()).thenReturn(new BigDecimal("100.00"));
        lenient().when(candidate.getAmount()).thenReturn(new BigDecimal(amount));
    }

    private void carryExistingProposals(List<CaseEvent> events) {
        when(entityManager.createQuery(anyString(), eq(CaseEvent.class)))
                .thenReturn(carryProposalQuery);
        when(carryProposalQuery.setParameter("caseId", CASE_ID)).thenReturn(carryProposalQuery);
        when(carryProposalQuery.setParameter("eventType", CaseEventType.CLOSURE_PROPOSED))
                .thenReturn(carryProposalQuery);
        when(carryProposalQuery.setLockMode(LockModeType.PESSIMISTIC_READ))
                .thenReturn(carryProposalQuery);
        when(carryProposalQuery.setMaxResults(1)).thenReturn(carryProposalQuery);
        when(carryProposalQuery.getResultList()).thenReturn(events);
    }

    private boolean proposeCarryOver() {
        return carryService().proposeClosureForCandidate(7L, "2026-12", CASE_ID, 102L);
    }

    private void assertNoCarryWrites() {
        verifyNoInteractions(eventRepository);
        verify(caseRepository, never()).saveAndFlush(any(ExceptionCase.class));
        verify(caseRepository, never()).save(any(ExceptionCase.class));
    }

    // BLOCK 28: Positive matching and immutable case fields
    @Test
    void matchingCarryOverAppendsSystemEventWithoutChangingCase() {
        ExceptionCase c = carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryMatchingRecords("VENDOR1", "INV1001", "100.50");
        carryExistingProposals(List.of());
        assertTrue(proposeCarryOver());
        ArgumentCaptor<CaseEvent> captor = ArgumentCaptor.forClass(CaseEvent.class);
        verify(eventRepository).saveAndFlush(captor.capture());
        CaseEvent event = captor.getValue();
        assertEquals(CASE_ID, event.getExceptionId());
        assertEquals(CaseEventType.CLOSURE_PROPOSED, event.getEventType());
        assertNull(event.getActorId());
        assertTrue(event.getNote().contains("2026-12"));
        assertEquals(CaseStatus.OPEN, c.getStatus());
        assertEquals(OWNER_ID, c.getOwnerId());
        assertEquals(Integer.valueOf(3), c.getVersion());
        assertEquals(LocalDate.of(2026, 11, 30), c.getDueDate());
        verify(caseRepository, never()).saveAndFlush(any(ExceptionCase.class));
        verify(caseRepository, never()).save(any(ExceptionCase.class));
        verify(entityManager).refresh(c, LockModeType.PESSIMISTIC_WRITE);
        verify(carryProposalQuery).setLockMode(LockModeType.PESSIMISTIC_READ);
    }

    @Test
    void carryOverAtExactToleranceIsEligible() {
        carryCase(CaseStatus.INVESTIGATING, 7L, "2026-11");
        carryMatchingRecords("VENDOR1", "INV1001", "99.00");
        carryExistingProposals(List.of());
        assertTrue(proposeCarryOver());
        verify(eventRepository).saveAndFlush(any(CaseEvent.class));
    }

    @Test
    void escalatedCaseCanReceiveProposalWithoutResolution() {
        ExceptionCase c = carryCase(CaseStatus.ESCALATED, 7L, "2026-11");
        carryMatchingRecords("VENDOR1", "INV1001", "100.00");
        carryExistingProposals(List.of());
        assertTrue(proposeCarryOver());
        assertEquals(CaseStatus.ESCALATED, c.getStatus());
        verify(eventRepository).saveAndFlush(any(CaseEvent.class));
    }

    // BLOCK 29: Matching and provenance rejection
    @Test
    void carryOverOutsideToleranceIsRejected() {
        carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryMatchingRecords("VENDOR1", "INV1001", "101.01");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void carryOverDifferentVendorIsRejected() {
        carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryMatchingRecords("OTHER", "INV1001", "100.00");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void carryOverDifferentInvoiceIsRejected() {
        carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryMatchingRecords("VENDOR1", "OTHER", "100.00");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void carryOverDifferentCaseClientIsRejected() {
        carryCase(CaseStatus.OPEN, 8L, "2026-11");
        assertFalse(proposeCarryOver());
        verifyNoInteractions(sourceRecordRepository, carryBatchRepository);
        assertNoCarryWrites();
    }

    @Test
    void carryOverDifferentCandidateClientIsRejected() {
        carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryRecord(101L, 201L);
        carryRecord(102L, 202L);
        carryBatches(8L, "2026-12");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void carryOverCandidateFromWrongPeriodIsRejected() {
        carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryRecord(101L, 201L);
        carryRecord(102L, 202L);
        carryBatches(7L, "2026-11");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    // BLOCK 30: Case eligibility and duplicate protection
    @Test
    void samePeriodCaseCannotReceiveCarryOverProposal() {
        carryCase(CaseStatus.OPEN, 7L, "2026-12");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void futurePeriodCaseCannotReceiveCarryOverProposal() {
        carryCase(CaseStatus.OPEN, 7L, "2027-01");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void resolvedCaseCannotReceiveCarryOverProposal() {
        carryCase(CaseStatus.RESOLVED_MATCHED, 7L, "2026-11");
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }

    @Test
    void existingCarryOverProposalPreventsDuplicateEvent() {
        carryCase(CaseStatus.OPEN, 7L, "2026-11");
        carryMatchingRecords("VENDOR1", "INV1001", "100.00");
        carryExistingProposals(List.of(new CaseEvent()));
        assertFalse(proposeCarryOver());
        assertNoCarryWrites();
    }
}
