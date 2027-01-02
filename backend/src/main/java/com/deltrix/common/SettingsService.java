package com.deltrix.common;

import com.deltrix.config.ApiException;
import com.fasterxml.jackson.annotation.JsonAlias;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class SettingsService {

    private static final Logger log = LoggerFactory.getLogger(SettingsService.class);

    private static final String KEY_MATCH_TOLERANCE = "match_tolerance";
    private static final String KEY_ZONE_ACCEPT = "zone_accept";
    private static final String KEY_ZONE_REJECT = "zone_reject";
    private static final String KEY_DUE_DAYS_DEFAULT = "due_days_default";
    private static final String KEY_DUE_DAYS_BY_CAUSE = "due_days_by_cause";

    private static final BigDecimal DEFAULT_MATCH_TOLERANCE = new BigDecimal("1.00");
    private static final BigDecimal DEFAULT_ZONE_ACCEPT = new BigDecimal("0.90");
    private static final BigDecimal DEFAULT_ZONE_REJECT = new BigDecimal("0.30");
    private static final int DEFAULT_DUE_DAYS = 7;

    private final SettingRepository settingRepository;
    private final ObjectMapper objectMapper;

    public SettingsService(SettingRepository settingRepository, ObjectMapper objectMapper) {
        this.settingRepository = settingRepository;
        this.objectMapper = objectMapper;
    }

    @Transactional(readOnly = true)
    public BigDecimal getMatchTolerance() {
        return getDecimal(KEY_MATCH_TOLERANCE, DEFAULT_MATCH_TOLERANCE);
    }

    @Transactional(readOnly = true)
    public BigDecimal getZoneAccept() {
        return getDecimal(KEY_ZONE_ACCEPT, DEFAULT_ZONE_ACCEPT);
    }

    @Transactional(readOnly = true)
    public BigDecimal getZoneReject() {
        return getDecimal(KEY_ZONE_REJECT, DEFAULT_ZONE_REJECT);
    }

    @Transactional(readOnly = true)
    public int getDueDaysDefault() {
        return getInt(KEY_DUE_DAYS_DEFAULT, DEFAULT_DUE_DAYS);
    }

    @Transactional(readOnly = true)
    public int getDueDaysForCause(ExceptionCause cause) {
        int fallback = getDueDaysDefault();
        if (cause == null) {
            return fallback;
        }
        return getDueDaysByCauseMap().getOrDefault(cause.name(), fallback);
    }

    @Transactional(readOnly = true)
    public Map<String, Integer> getDueDaysByCauseMap() {
        return settingRepository.findById(KEY_DUE_DAYS_BY_CAUSE)
            .map(Setting::getSettingValue)
            .map(this::parseCauseDaysMap)
            .orElseGet(Collections::emptyMap);
    }

    @Transactional(readOnly = true)
    public SettingsPayload getSettings() {
        return new SettingsPayload(
            getMatchTolerance(),
            getZoneAccept(),
            getZoneReject(),
            getDueDaysDefault(),
            getDueDaysByCauseMap()
        );
    }

    @Transactional
    public SettingsPayload updateSettings(SettingsUpdateRequest request) {
        if (request == null) {
            throw ApiException.badRequest("Settings payload is required");
        }

        BigDecimal nextTolerance = request.matchTolerance() != null
            ? request.matchTolerance().setScale(2, RoundingMode.HALF_UP)
            : getMatchTolerance();
        BigDecimal nextAccept = request.zoneAccept() != null
            ? request.zoneAccept().setScale(2, RoundingMode.HALF_UP)
            : getZoneAccept();
        BigDecimal nextReject = request.zoneReject() != null
            ? request.zoneReject().setScale(2, RoundingMode.HALF_UP)
            : getZoneReject();
        int nextDueDays = request.dueDaysDefault() != null
            ? request.dueDaysDefault()
            : getDueDaysDefault();

        validateBounds(nextTolerance, nextAccept, nextReject, nextDueDays);

        upsertSetting(KEY_MATCH_TOLERANCE, nextTolerance.toPlainString());
        upsertSetting(KEY_ZONE_ACCEPT, nextAccept.toPlainString());
        upsertSetting(KEY_ZONE_REJECT, nextReject.toPlainString());
        upsertSetting(KEY_DUE_DAYS_DEFAULT, String.valueOf(nextDueDays));

        Map<String, Integer> causeDays = getDueDaysByCauseMap();
        if (request.dueDaysByCause() != null) {
            Map<String, Integer> normalized = normalizeCauseDaysMap(request.dueDaysByCause());
            upsertSetting(KEY_DUE_DAYS_BY_CAUSE, writeCauseDaysJson(normalized));
            causeDays = normalized;
        }

        return new SettingsPayload(nextTolerance, nextAccept, nextReject, nextDueDays, causeDays);
    }

    private void validateBounds(
        BigDecimal tolerance,
        BigDecimal zoneAccept,
        BigDecimal zoneReject,
        int dueDaysDefault
    ) {
        if (tolerance.compareTo(BigDecimal.ZERO) < 0) {
            throw ApiException.badRequest("matchTolerance must be >= 0");
        }
        if (zoneReject.compareTo(BigDecimal.ZERO) < 0 || zoneAccept.compareTo(BigDecimal.ONE) > 0) {
            throw ApiException.badRequest("zoneAccept and zoneReject must be between 0.00 and 1.00");
        }
        if (zoneReject.compareTo(zoneAccept) >= 0) {
            throw ApiException.badRequest("zoneReject must be strictly less than zoneAccept");
        }
        if (dueDaysDefault < 1) {
            throw ApiException.badRequest("dueDaysDefault must be >= 1");
        }
    }

    private Map<String, Integer> normalizeCauseDaysMap(Map<String, Integer> raw) {
        Map<String, Integer> result = new LinkedHashMap<>();
        for (Map.Entry<String, Integer> entry : raw.entrySet()) {
            if (entry.getKey() == null || entry.getValue() == null || entry.getValue() < 1) {
                throw ApiException.badRequest("dueDaysByCause entries must have non-null keys and values >= 1");
            }
            result.put(entry.getKey().trim(), entry.getValue());
        }
        return result;
    }

    private String writeCauseDaysJson(Map<String, Integer> map) {
        try {
            return objectMapper.writeValueAsString(map);
        } catch (Exception ex) {
            throw ApiException.badRequest("Invalid dueDaysByCause map");
        }
    }

    private void upsertSetting(String key, String value) {
        Setting setting = settingRepository.findById(key).orElseGet(() -> {
            Setting created = new Setting();
            created.setSettingKey(key);
            return created;
        });
        setting.setSettingValue(value);
        settingRepository.save(setting);
    }

    private BigDecimal getDecimal(String key, BigDecimal fallback) {
        return settingRepository.findById(key)
            .map(Setting::getSettingValue)
            .map(value -> {
                try {
                    return new BigDecimal(value.trim());
                } catch (NumberFormatException ex) {
                    log.warn("Invalid decimal setting {}='{}', using fallback {}", key, value, fallback);
                    return fallback;
                }
            })
            .orElse(fallback);
    }

    private int getInt(String key, int fallback) {
        return settingRepository.findById(key)
            .map(Setting::getSettingValue)
            .map(value -> {
                try {
                    return Integer.parseInt(value.trim());
                } catch (NumberFormatException ex) {
                    log.warn("Invalid integer setting {}='{}', using fallback {}", key, value, fallback);
                    return fallback;
                }
            })
            .orElse(fallback);
    }

    private Map<String, Integer> parseCauseDaysMap(String json) {
        try {
            Map<String, Integer> parsed = objectMapper.readValue(json, new TypeReference<>() {});
            return new LinkedHashMap<>(parsed);
        } catch (Exception ex) {
            log.warn("Failed to parse due_days_by_cause JSON: {}", ex.getMessage());
            return Collections.emptyMap();
        }
    }

    public record SettingsPayload(
        BigDecimal matchTolerance,
        BigDecimal zoneAccept,
        BigDecimal zoneReject,
        int dueDaysDefault,
        Map<String, Integer> dueDaysByCause
    ) {}

    public record SettingsUpdateRequest(
        @JsonAlias("match_tolerance") BigDecimal matchTolerance,
        @JsonAlias("zone_accept") BigDecimal zoneAccept,
        @JsonAlias("zone_reject") BigDecimal zoneReject,
        @JsonAlias("due_days_default") Integer dueDaysDefault,
        @JsonAlias("due_days_by_cause") Map<String, Integer> dueDaysByCause
    ) {}
}