package com.deltrix.ml;

import com.deltrix.common.MatchZone;
import com.deltrix.imports.SourceRecord;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

/** DTOs for live ML scoring requests/responses and internal matcher outcomes. */
public final class MlDtos {

    private MlDtos() {}

    public record MlScoreRequest(
        List<MlBlock> blocks,
        BigDecimal zoneAccept,
        BigDecimal zoneReject,
        @JsonInclude(JsonInclude.Include.NON_NULL) String modelChoice
    ) {
        public MlScoreRequest(List<MlBlock> blocks, BigDecimal zoneAccept, BigDecimal zoneReject) {
            this(blocks, zoneAccept, zoneReject, null);
        }
    }

    public record MlBlock(
        String blockId,
        List<MlRecord> books,
        List<MlRecord> suppliers
    ) {}

    public record MlRecord(
        String id,
        String vendor,
        String invoice,
        String date,
        String amount
    ) {}

    public record MlContribution(
        String feature,
        Double value,
        Double contribution
    ) {}

    public record MlResultItem(
        String blockId,
        String booksId,
        String supplierId,
        BigDecimal score,
        String zone,
        List<MlContribution> contributions,
        Map<String, Object> featureSignals,
        JsonNode reasons,
        String modelVersion
    ) {}

    public record MlScoreResponse(
        String modelVersion,
        BigDecimal zoneAccept,
        BigDecimal zoneReject,
        List<MlResultItem> results
    ) {}

    public record MatchOutcome(
        SourceRecord booksRecord,
        SourceRecord supplierRecord,
        BigDecimal score,
        MatchZone zone,
        String reasons,
        Map<String, Object> signals
    ) {}

    public record MatchRunResult(
        String mode,
        String modelVersion,
        List<MatchOutcome> outcomes
    ) {}

    public record MlCauseItemRequest(
        String recordId,
        String side,
        MlRecord record,
        MlRecord bestCandidate,
        Double score,
        String zone,
        Map<String, Integer> context
    ) {}

    public record MlClassifyCausesRequest(
        List<MlCauseItemRequest> items
    ) {}

    public record MlCausePrediction(
        String recordId,
        String cause,
        Double probability,
        Map<String, Double> probabilities,
        String reason
    ) {}

    public record MlClassifyCausesResponse(
        String modelVersion,
        List<MlCausePrediction> results
    ) {}
}
