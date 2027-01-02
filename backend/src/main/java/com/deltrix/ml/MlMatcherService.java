package com.deltrix.ml;

import com.deltrix.common.MatchZone;
import com.deltrix.config.DeltrixProperties;
import com.deltrix.imports.SourceRecord;
import com.deltrix.matching.Pair;
import com.deltrix.matching.RuleMatcher;
import com.deltrix.ml.MlDtos.MatchOutcome;
import com.deltrix.ml.MlDtos.MatchRunResult;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/** Selects live ML scoring, offline scores CSV, or deterministic rules-only fallback. */
@Service
public class MlMatcherService {

    public static final String MODE_ML_LIVE = "ML_LIVE";
    public static final String MODE_MODEL = "MODEL";
    public static final String MODE_RULES_ONLY = "RULES_ONLY";
    public static final String VERSION_RULES_ONLY = "rules-only";

    private static final Logger log = LoggerFactory.getLogger(MlMatcherService.class);

    private final DeltrixProperties properties;
    private final LiveMlClient liveMlClient;
    private final OfflineMlLoader offlineMlLoader;
    private final RuleMatcher ruleMatcher;

    public MlMatcherService(
        DeltrixProperties properties,
        LiveMlClient liveMlClient,
        OfflineMlLoader offlineMlLoader,
        RuleMatcher ruleMatcher
    ) {
        this.properties = properties;
        this.liveMlClient = liveMlClient;
        this.offlineMlLoader = offlineMlLoader;
        this.ruleMatcher = ruleMatcher;
    }

    public MatchRunResult match(List<SourceRecord> books, List<SourceRecord> supplier) {
        return match(books, supplier, null);
    }

    public MatchRunResult match(List<SourceRecord> books, List<SourceRecord> supplier, String modelChoice) {
        String serviceUrl = properties.getMl().getServiceUrl();
        if (serviceUrl != null && !serviceUrl.isBlank()) {
            try {
                return liveMlClient.scoreAndAssign(books, supplier, modelChoice);
            } catch (Exception ex) {
                log.warn("Live ML service failed ({}); checking offline scores / rules fallback", ex.getMessage());
            }
        }

        if (offlineMlLoader.isConfiguredAndPresent()) {
            try {
                return offlineMlLoader.load(books, supplier);
            } catch (Exception ex) {
                log.warn("Offline ML scores file failed ({}); falling back to rules-only", ex.getMessage());
            }
        }

        return runRulesFallback(books, supplier);
    }

    private MatchRunResult runRulesFallback(List<SourceRecord> books, List<SourceRecord> supplier) {
        List<Pair> matched = ruleMatcher.match(books, supplier);
        Set<Long> matchedBookIds = new HashSet<>();
        List<MatchOutcome> outcomes = new ArrayList<>(books.size());

        for (Pair p : matched) {
            matchedBookIds.add(p.booksRecord().getId());
            outcomes.add(new MatchOutcome(
                p.booksRecord(),
                p.supplierRecord(),
                null,
                p.zone(),
                p.reasons(),
                p.signals()
            ));
        }

        for (SourceRecord b : books) {
            if (!matchedBookIds.contains(b.getId())) {
                outcomes.add(new MatchOutcome(
                    b,
                    null,
                    null,
                    MatchZone.REJECT,
                    "No matching supplier record found",
                    Map.of("pass", "UNMATCHED", "editDistance", -1)
                ));
            }
        }

        return new MatchRunResult(MODE_RULES_ONLY, VERSION_RULES_ONLY, outcomes);
    }
}
