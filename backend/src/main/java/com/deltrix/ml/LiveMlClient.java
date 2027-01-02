package com.deltrix.ml;

import com.deltrix.common.ExceptionCause;
import com.deltrix.common.MatchZone;
import com.deltrix.common.SettingsService;
import com.deltrix.config.DeltrixProperties;
import com.deltrix.imports.SourceRecord;
import com.deltrix.ml.MlDtos.MatchOutcome;
import com.deltrix.ml.MlDtos.MatchRunResult;
import com.deltrix.ml.MlDtos.MlBlock;
import com.deltrix.ml.MlDtos.MlCauseItemRequest;
import com.deltrix.ml.MlDtos.MlCausePrediction;
import com.deltrix.ml.MlDtos.MlClassifyCausesRequest;
import com.deltrix.ml.MlDtos.MlClassifyCausesResponse;
import com.deltrix.ml.MlDtos.MlContribution;
import com.deltrix.ml.MlDtos.MlRecord;
import com.deltrix.ml.MlDtos.MlResultItem;
import com.deltrix.ml.MlDtos.MlScoreRequest;
import com.deltrix.ml.MlDtos.MlScoreResponse;
import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/** Calls the Python ML scoring service in batched vendor blocks with configured timeouts and dynamic thresholds. */
@Component
public class LiveMlClient {

    private static final int MAX_BLOCKS_PER_REQUEST = 250;
    private static final int MAX_RECORDS_PER_REQUEST = 10000;
    private static final int MAX_SINGLE_BLOCK_THRESHOLD = 100;
    private static final int MAX_BLOCK_SIDE_RECORDS = 1500;
    private static final int MAX_CAUSE_ITEMS_PER_REQUEST = 2000;
    private static final Pattern TOKEN_PATTERN = Pattern.compile("[A-Z0-9]+");
    private static final Set<String> VENDOR_STOPWORDS = Set.of(
        "PVT", "LTD", "PRIVATE", "LIMITED", "LLP", "PARTNERSHIP", "INC", "CORP",
        "CO", "COMPANY", "AND", "THE", "OF", "M", "S", "P"
    );

    private final DeltrixProperties properties;
    private final SettingsService settingsService;

    public LiveMlClient(DeltrixProperties properties, SettingsService settingsService) {
        this.properties = properties;
        this.settingsService = settingsService;
    }

    public MatchRunResult scoreAndAssign(List<SourceRecord> books, List<SourceRecord> suppliers) {
        return scoreAndAssign(books, suppliers, null);
    }

    public MatchRunResult scoreAndAssign(
        List<SourceRecord> books,
        List<SourceRecord> suppliers,
        String modelChoice
    ) {
        String baseUrl = properties.getMl().getServiceUrl();
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new IllegalStateException("ML_SERVICE_URL is not configured");
        }

        int timeoutMs = Math.max(100, properties.getMl().getTimeoutMs());
        int connectTimeoutMs = Math.min(timeoutMs, 5000);
        int readTimeoutMs = books.size() > 1000 ? Math.max(timeoutMs, 60000) : timeoutMs;
        RestClient client = buildClient(baseUrl, connectTimeoutMs, readTimeoutMs);
        String normalizedChoice = (modelChoice != null && !modelChoice.isBlank()) ? modelChoice.trim() : null;

        if (books.isEmpty()) {
            Map<String, Object> info = fetchModelInfo();
            if (!Boolean.TRUE.equals(info.get("online"))) {
                throw new IllegalStateException("ML scoring service unreachable for empty books batch");
            }
            String version = normalizedChoice != null
                ? resolveVersionFromInfo(info, normalizedChoice)
                : String.valueOf(info.getOrDefault("modelVersion", "scorer-v3"));
            return new MatchRunResult(MlMatcherService.MODE_ML_LIVE, version, List.of());
        }

        BigDecimal zoneAccept = settingsService.getZoneAccept();
        BigDecimal zoneReject = settingsService.getZoneReject();

        Map<Integer, SourceRecord> booksByRowId = books.stream()
            .collect(Collectors.toMap(SourceRecord::getRowId, r -> r));
        Map<Integer, SourceRecord> suppliersByRowId = suppliers.stream()
            .collect(Collectors.toMap(SourceRecord::getRowId, r -> r));

        List<MlBlock> allBlocks = buildBlocks(books, suppliers);
        List<List<MlBlock>> chunks = chunkBlocks(allBlocks);

        String modelVersion = null;
        List<MatchOutcome> outcomes = new ArrayList<>(books.size());
        Set<Long> matchedBookIds = new HashSet<>();
        Set<Long> matchedSupplierIds = new HashSet<>();

        List<MlScoreResponse> responses = executeChunks(client, chunks, zoneAccept, zoneReject, normalizedChoice);
        for (MlScoreResponse response : responses) {
            if (response == null || response.modelVersion() == null || response.modelVersion().isBlank()
                || response.results() == null) {
                throw new IllegalStateException("Invalid response from ML scoring service");
            }
            if (modelVersion == null) {
                modelVersion = response.modelVersion().trim();
            }

            for (MlResultItem item : response.results()) {
                SourceRecord bookRec = resolveRecord(booksByRowId, item.booksId(), "booksId");
                if (!matchedBookIds.add(bookRec.getId())) {
                    throw new IllegalStateException("Duplicate booksId in ML response: " + item.booksId());
                }

                SourceRecord supplierRec = null;
                if (item.supplierId() != null && !item.supplierId().isBlank()) {
                    supplierRec = resolveRecord(suppliersByRowId, item.supplierId(), "supplierId");
                    if (!matchedSupplierIds.add(supplierRec.getId())) {
                        throw new IllegalStateException("Duplicate supplierId in ML response: " + item.supplierId());
                    }
                }

                MatchZone zone = parseZone(item.zone());
                BigDecimal score = item.score() != null
                    ? item.score().setScale(4, RoundingMode.HALF_UP)
                    : null;
                String reasons = truncate(extractReasons(item.reasons()), 400);

                Map<String, Object> signals = new LinkedHashMap<>();
                if (item.featureSignals() != null && !item.featureSignals().isEmpty()) {
                    signals.put("featureSignals", item.featureSignals());
                }
                signals.put("contributions", toContributionMaps(item.contributions()));

                outcomes.add(new MatchOutcome(bookRec, supplierRec, score, zone, reasons, signals));
            }
        }

        if (modelVersion == null) {
            throw new IllegalStateException("No blocks were scored by ML service");
        }

        for (SourceRecord b : books) {
            if (!matchedBookIds.contains(b.getId())) {
                outcomes.add(new MatchOutcome(
                    b,
                    null,
                    null,
                    MatchZone.REJECT,
                    "No matching supplier record found",
                    Map.of("contributions", List.of())
                ));
            }
        }

        return new MatchRunResult(MlMatcherService.MODE_ML_LIVE, modelVersion, outcomes);
    }

    @SuppressWarnings("unchecked")
    private String resolveVersionFromInfo(Map<String, Object> info, String modelChoice) {
        Object availObj = info.get("availableModels");
        if (availObj instanceof List<?> list) {
            for (Object entry : list) {
                if (entry instanceof Map<?, ?> m) {
                    String id = String.valueOf(m.get("modelId"));
                    if (id.equalsIgnoreCase(modelChoice)) {
                        return String.valueOf(m.get("modelVersion"));
                    }
                }
            }
        }
        return String.valueOf(info.getOrDefault("modelVersion", modelChoice));
    }

    /** Calls POST /classify-causes in chunks and ignores predictions below 0.45 so deterministic case causes remain intact. */
    public Map<String, ExceptionCause> classifyCauses(List<CauseClassifyInput> inputs) {
        String baseUrl = properties.getMl().getServiceUrl();
        if (baseUrl == null || baseUrl.isBlank() || inputs == null || inputs.isEmpty()) {
            return Map.of();
        }
        try {
            int timeoutMs = Math.max(100, properties.getMl().getTimeoutMs());
            int connectTimeoutMs = Math.min(timeoutMs, 5000);
            int readTimeoutMs = inputs.size() > 1000 ? Math.max(timeoutMs, 60000) : Math.max(timeoutMs, 10000);
            RestClient client = buildClient(baseUrl, connectTimeoutMs, readTimeoutMs);

            Map<String, ExceptionCause> resultMap = new HashMap<>(inputs.size());
            for (int i = 0; i < inputs.size(); i += MAX_CAUSE_ITEMS_PER_REQUEST) {
                List<CauseClassifyInput> slice = inputs.subList(i, Math.min(i + MAX_CAUSE_ITEMS_PER_REQUEST, inputs.size()));
                List<MlCauseItemRequest> reqItems = new ArrayList<>(slice.size());
                for (CauseClassifyInput in : slice) {
                    reqItems.add(new MlCauseItemRequest(
                        in.key(),
                        in.side(),
                        toMlRecord(in.record()),
                        in.bestCandidate() != null ? toMlRecord(in.bestCandidate()) : null,
                        in.score(),
                        in.zone(),
                        in.context()
                    ));
                }
                MlClassifyCausesResponse resp = client.post()
                    .uri("/classify-causes")
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(new MlClassifyCausesRequest(reqItems))
                    .retrieve()
                    .body(MlClassifyCausesResponse.class);
                if (resp != null && resp.results() != null) {
                    for (MlCausePrediction pred : resp.results()) {
                        if (pred.cause() == null || pred.probability() == null || pred.probability() < 0.45) {
                            continue;
                        }
                        try {
                            ExceptionCause parsed = ExceptionCause.valueOf(pred.cause().trim().toUpperCase(Locale.ROOT));
                            if (parsed != ExceptionCause.UNKNOWN) {
                                resultMap.put(pred.recordId(), parsed);
                            }
                        } catch (IllegalArgumentException ignored) {
                            // Ignore unrecognized cause label from ML service
                        }
                    }
                }
            }
            return resultMap;
        } catch (Exception ex) {
            return Map.of();
        }
    }

    public record CauseClassifyInput(
        String key,
        String side,
        SourceRecord record,
        SourceRecord bestCandidate,
        Double score,
        String zone,
        Map<String, Integer> context
    ) {}

    /** Proxies GET /model-info from FastAPI, or returns structured degraded status if offline. */
    public Map<String, Object> fetchModelInfo() {
        Map<String, Object> activeSettings = new LinkedHashMap<>();
        activeSettings.put("zoneAccept", settingsService.getZoneAccept());
        activeSettings.put("zoneReject", settingsService.getZoneReject());
        activeSettings.put("matchTolerance", settingsService.getMatchTolerance());
        activeSettings.put("dueDaysDefault", settingsService.getDueDaysDefault());

        String baseUrl = properties.getMl().getServiceUrl();
        if (baseUrl == null || baseUrl.isBlank()) {
            return degradedModelInfo("ML_SERVICE_URL is not configured", activeSettings);
        }

        try {
            int timeoutMs = Math.min(2000, Math.max(250, properties.getMl().getTimeoutMs()));
            RestClient client = buildClient(baseUrl, timeoutMs, timeoutMs);
            Map<String, Object> remote = client.get()
                .uri("/model-info")
                .retrieve()
                .body(new ParameterizedTypeReference<>() {});

            if (remote == null || remote.isEmpty()) {
                return degradedModelInfo("Empty response from ML service", activeSettings);
            }

            boolean loaded = Boolean.TRUE.equals(remote.get("modelLoaded"));
            Map<String, Object> result = new LinkedHashMap<>(remote);
            result.put("online", loaded);
            result.put("status", loaded ? "ACTIVE" : "DEGRADED");
            result.put("mode", loaded ? MlMatcherService.MODE_ML_LIVE : MlMatcherService.MODE_RULES_ONLY);
            result.put("serviceUrl", baseUrl.trim());
            result.put("activeSettings", activeSettings);
            return result;
        } catch (Exception ex) {
            return degradedModelInfo("ML scoring service unreachable: " + ex.getMessage(), activeSettings);
        }
    }

    /** Calls POST /ai-assist/analyze on FastAPI when online; returns null if unreachable so caller can fall back. */
    public Map<String, Object> analyzeWithCopilot(Map<String, Object> payload) {
        String baseUrl = properties.getMl().getServiceUrl();
        if (baseUrl == null || baseUrl.isBlank()) {
            return null;
        }
        try {
            int timeoutMs = Math.max(1000, properties.getMl().getTimeoutMs());
            int connectTimeoutMs = Math.min(timeoutMs, 5000);
            RestClient client = buildClient(baseUrl, connectTimeoutMs, Math.max(timeoutMs, 10000));
            return client.post()
                .uri("/ai-assist/analyze")
                .contentType(MediaType.APPLICATION_JSON)
                .body(payload)
                .retrieve()
                .body(new ParameterizedTypeReference<>() {});
        } catch (Exception ex) {
            return null;
        }
    }

    private Map<String, Object> degradedModelInfo(String reason, Map<String, Object> activeSettings) {
        Map<String, Object> degraded = new LinkedHashMap<>();
        degraded.put("online", false);
        degraded.put("status", "RULES_ONLY_FALLBACK");
        degraded.put("mode", MlMatcherService.MODE_RULES_ONLY);
        degraded.put("modelLoaded", false);
        degraded.put("modelVersion", MlMatcherService.VERSION_RULES_ONLY);
        degraded.put("modelType", "Deterministic Rule Matcher (Fallback)");
        degraded.put("message", reason);
        degraded.put("activeSettings", activeSettings);
        return degraded;
    }

    private RestClient buildClient(String baseUrl, int connectTimeoutMs, int readTimeoutMs) {
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout(Duration.ofMillis(connectTimeoutMs));
        requestFactory.setReadTimeout(Duration.ofMillis(readTimeoutMs));

        return RestClient.builder()
            .baseUrl(baseUrl.trim())
            .requestFactory(requestFactory)
            .build();
    }

    private List<MlScoreResponse> executeChunks(
        RestClient client,
        List<List<MlBlock>> chunks,
        BigDecimal zoneAccept,
        BigDecimal zoneReject,
        String modelChoice
    ) {
        if (chunks.size() <= 1) {
            List<MlScoreResponse> single = new ArrayList<>(chunks.size());
            for (List<MlBlock> chunk : chunks) {
                single.add(postChunk(client, chunk, zoneAccept, zoneReject, modelChoice));
            }
            return single;
        }

        int threads = Math.min(4, chunks.size());
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        try {
            List<Future<MlScoreResponse>> futures = new ArrayList<>(chunks.size());
            for (List<MlBlock> chunk : chunks) {
                futures.add(pool.submit(() -> postChunk(client, chunk, zoneAccept, zoneReject, modelChoice)));
            }
            List<MlScoreResponse> responses = new ArrayList<>(chunks.size());
            for (Future<MlScoreResponse> future : futures) {
                try {
                    responses.add(future.get());
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException("Interrupted while waiting for ML scoring chunk", ex);
                } catch (ExecutionException ex) {
                    Throwable cause = ex.getCause();
                    if (cause instanceof RuntimeException runtimeEx) {
                        throw runtimeEx;
                    }
                    throw new IllegalStateException("ML scoring chunk failed", cause);
                }
            }
            return responses;
        } finally {
            pool.shutdownNow();
        }
    }

    private MlScoreResponse postChunk(
        RestClient client,
        List<MlBlock> chunk,
        BigDecimal zoneAccept,
        BigDecimal zoneReject,
        String modelChoice
    ) {
        return client.post()
            .uri("/score-and-assign")
            .contentType(MediaType.APPLICATION_JSON)
            .body(new MlScoreRequest(chunk, zoneAccept, zoneReject, modelChoice))
            .retrieve()
            .body(MlScoreResponse.class);
    }

    private List<List<MlBlock>> chunkBlocks(List<MlBlock> blocks) {
        List<List<MlBlock>> chunks = new ArrayList<>();
        List<MlBlock> current = new ArrayList<>();
        int currentRecords = 0;

        for (MlBlock block : blocks) {
            int blockRecords = block.books().size() + block.suppliers().size();
            if (!current.isEmpty()
                && (current.size() >= MAX_BLOCKS_PER_REQUEST || currentRecords + blockRecords > MAX_RECORDS_PER_REQUEST)) {
                chunks.add(current);
                current = new ArrayList<>();
                currentRecords = 0;
            }
            current.add(block);
            currentRecords += blockRecords;
        }
        if (!current.isEmpty()) {
            chunks.add(current);
        }
        return chunks;
    }

    /** Groups larger batches by 2-char vendor prefix so alias variants share a block for ML scoring. */
    private List<MlBlock> buildBlocks(List<SourceRecord> books, List<SourceRecord> suppliers) {
        List<SourceRecord> sortedBooks = books.stream()
            .sorted(Comparator.comparing(SourceRecord::getId))
            .toList();
        List<SourceRecord> sortedSuppliers = suppliers.stream()
            .sorted(Comparator.comparing(SourceRecord::getId))
            .toList();

        if (sortedBooks.size() <= MAX_SINGLE_BLOCK_THRESHOLD && sortedSuppliers.size() <= MAX_SINGLE_BLOCK_THRESHOLD) {
            List<MlRecord> bookRecords = sortedBooks.stream().map(this::toMlRecord).toList();
            List<MlRecord> supplierRecords = sortedSuppliers.stream().map(this::toMlRecord).toList();
            return List.of(new MlBlock("ALL", bookRecords, supplierRecords));
        }

        Map<String, List<SourceRecord>> booksByBucket = new LinkedHashMap<>();
        for (SourceRecord b : sortedBooks) {
            booksByBucket.computeIfAbsent(vendorBucketKey(b.getVendorRaw()), k -> new ArrayList<>()).add(b);
        }

        Map<String, List<SourceRecord>> suppliersByBucket = new HashMap<>();
        for (SourceRecord s : sortedSuppliers) {
            suppliersByBucket.computeIfAbsent(vendorBucketKey(s.getVendorRaw()), k -> new ArrayList<>()).add(s);
        }

        List<MlBlock> blocks = new ArrayList<>(booksByBucket.size());
        for (Map.Entry<String, List<SourceRecord>> entry : booksByBucket.entrySet()) {
            String bucket = entry.getKey();
            List<SourceRecord> bList = entry.getValue();
            List<SourceRecord> sList = suppliersByBucket.getOrDefault(bucket, List.of());
            if (bList.size() <= MAX_BLOCK_SIDE_RECORDS && sList.size() <= MAX_BLOCK_SIDE_RECORDS) {
                blocks.add(new MlBlock(
                    bucket,
                    bList.stream().map(this::toMlRecord).toList(),
                    sList.stream().map(this::toMlRecord).toList()
                ));
            } else {
                appendSubdividedBlocks(blocks, bList, sList);
            }
        }
        return blocks;
    }

    private void appendSubdividedBlocks(
        List<MlBlock> blocks,
        List<SourceRecord> bList,
        List<SourceRecord> sList
    ) {
        Map<String, List<SourceRecord>> booksByVendor = new LinkedHashMap<>();
        for (SourceRecord b : bList) {
            booksByVendor.computeIfAbsent(b.getVendorNorm(), k -> new ArrayList<>()).add(b);
        }
        Map<String, List<SourceRecord>> suppliersByVendor = new HashMap<>();
        for (SourceRecord s : sList) {
            suppliersByVendor.computeIfAbsent(s.getVendorNorm(), k -> new ArrayList<>()).add(s);
        }
        for (Map.Entry<String, List<SourceRecord>> sub : booksByVendor.entrySet()) {
            String vNorm = sub.getKey();
            List<SourceRecord> vBooks = sub.getValue();
            List<SourceRecord> vSuppliers = suppliersByVendor.getOrDefault(vNorm, List.of());
            List<MlRecord> cappedSup = vSuppliers.stream()
                .limit(MAX_BLOCK_SIDE_RECORDS)
                .map(this::toMlRecord)
                .toList();
            for (int i = 0; i < vBooks.size(); i += MAX_BLOCK_SIDE_RECORDS) {
                List<SourceRecord> slice = vBooks.subList(i, Math.min(i + MAX_BLOCK_SIDE_RECORDS, vBooks.size()));
                String blockId = i == 0 ? vNorm : vNorm + "#" + (i / MAX_BLOCK_SIDE_RECORDS);
                blocks.add(new MlBlock(blockId, slice.stream().map(this::toMlRecord).toList(), cappedSup));
            }
        }
    }

    private String vendorBucketKey(String vendorRaw) {
        if (vendorRaw == null || vendorRaw.isBlank()) {
            return "MISC";
        }
        String upper = vendorRaw.toUpperCase(Locale.ROOT).replace("&", " ");
        Matcher matcher = TOKEN_PATTERN.matcher(upper);
        List<String> allTokens = new ArrayList<>();
        List<String> coreTokens = new ArrayList<>();
        while (matcher.find()) {
            String tok = matcher.group();
            allTokens.add(tok);
            if (!VENDOR_STOPWORDS.contains(tok)) {
                coreTokens.add(tok);
            }
        }
        List<String> tokens = coreTokens.isEmpty() ? allTokens : coreTokens;
        if (tokens.isEmpty()) {
            return "MISC";
        }
        String first = tokens.get(0);
        String prefix = first.length() >= 2 ? first.substring(0, 2) : first;
        for (int i = 1; i < tokens.size(); i++) {
            String tok = tokens.get(i);
            if (!tok.isEmpty() && tok.chars().allMatch(Character::isDigit)) {
                return prefix + "-" + tok;
            }
        }
        return prefix;
    }

    private MlRecord toMlRecord(SourceRecord r) {
        return new MlRecord(
            String.valueOf(r.getRowId()),
            r.getVendorRaw(),
            r.getInvoiceRaw(),
            r.getInvoiceDate().toString(),
            r.getAmount().setScale(2, RoundingMode.UNNECESSARY).toPlainString()
        );
    }

    private SourceRecord resolveRecord(Map<Integer, SourceRecord> byRowId, String rawId, String field) {
        if (rawId == null || rawId.isBlank()) {
            throw new IllegalStateException("Missing " + field + " in ML response");
        }
        try {
            int rowId = Integer.parseInt(rawId.trim());
            SourceRecord rec = byRowId.get(rowId);
            if (rec == null) {
                throw new IllegalStateException("Unknown " + field + " in ML response: " + rawId);
            }
            return rec;
        } catch (NumberFormatException ex) {
            throw new IllegalStateException("Non-integer " + field + " in ML response: " + rawId);
        }
    }

    private MatchZone parseZone(String zoneStr) {
        if (zoneStr == null || zoneStr.isBlank()) {
            throw new IllegalStateException("Missing zone in ML response");
        }
        return MatchZone.valueOf(zoneStr.trim().toUpperCase(Locale.ROOT));
    }

    private String extractReasons(JsonNode reasonsNode) {
        if (reasonsNode == null || reasonsNode.isNull()) {
            return "";
        }
        if (reasonsNode.isArray()) {
            List<String> parts = new ArrayList<>();
            for (JsonNode child : reasonsNode) {
                parts.add(child.asText());
            }
            return String.join("; ", parts);
        }
        return reasonsNode.asText("");
    }

    private List<Map<String, Object>> toContributionMaps(List<MlContribution> list) {
        if (list == null || list.isEmpty()) {
            return List.of();
        }
        List<Map<String, Object>> result = new ArrayList<>(list.size());
        for (MlContribution c : list) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("feature", c.feature());
            m.put("value", c.value());
            m.put("contribution", c.contribution());
            result.add(m);
        }
        return result;
    }

    private String truncate(String value, int maxLen) {
        if (value == null || value.length() <= maxLen) {
            return value;
        }
        return value.substring(0, maxLen);
    }
}
