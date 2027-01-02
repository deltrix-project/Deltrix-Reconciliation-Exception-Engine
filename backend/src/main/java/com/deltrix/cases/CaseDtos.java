package com.deltrix.cases;

import com.deltrix.common.CaseStatus;
import com.deltrix.common.CaseEventType;
import java.time.LocalDateTime;
import com.deltrix.common.ExceptionCause;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

public class CaseDtos {
    public record PatchCaseRequest(
            CaseStatus status,
            Long ownerId,
            Integer version,
            String note) {
    }

    public record CreateEventRequest(
            CaseEventType type,
            String note) {

    }

    public record CaseEventResponse(
            Long id,
            CaseEventType eventType,
            Long actorId,
            String note,
            LocalDateTime createdAt) {

    }

    public record CaseListResponse(
            Long caseId, String vendor, String invoice,
            BigDecimal valueAmount, int ageDays,
            CaseStatus status, LocalDate dueDate,
            Long ownerId, ExceptionCause cause,
            String nextStep, BigDecimal priorityScore) {
    }

    public record SourceRecordResponse(
            Long id,
            String vendor,
            String invoice,
            LocalDate date,
            BigDecimal amount) {
    }

    public record CaseDetailResponse(
            Long caseId, Long clientId, String firstPeriod,
            String vendor, String invoice, BigDecimal valueAmount,
            int ageDays, CaseStatus status, LocalDate dueDate,
            Long ownerId, ExceptionCause cause, String nextStep,
            String explanation, Integer version,
            BigDecimal priorityScore, SourceRecordResponse record,
            List<CaseEventResponse> events) {
    }

}