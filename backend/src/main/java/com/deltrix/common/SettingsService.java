package com.deltrix.common;

import com.deltrix.config.ApiException;
import com.deltrix.config.DeltrixProperties;
import com.fasterxml.jackson.annotation.JsonAlias;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.HashMap;
import java.util.Map;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Loads and updates matching thresholds and case due-day settings from the settings table with env fallbacks (D10). */
@Service
public class SettingsService {

    private final SettingRepository settingRepository;
    private final ObjectMapper objectMapper;
    private final DeltrixProperties properties;

    public SettingsService(
        SettingRepository settingRepository,
        ObjectMapper objectMapper,
        DeltrixProperties properties
    ) {
        this.settingRepository = settingRepository;
        this.objectMapper = objectMapper;
        this.properties = properties;
    }

    public BigDecimal getMatchTolerance() {
        return getDecimal("match_tolerance", properties.getDefaults().getMatchTolerance());
    }

    public BigDecimal getZoneAccept() {
        return getDecimal("zone_accept", properties.getDefaults().getZoneAccept());
    }

    public BigDecimal getZoneReject() {
        return getDecimal("zone_reject", properties.getDefaults().getZoneReject());
    }

    public int getDueDaysDefault() {
        return getInt("due_days_default", 7);
    }

    /** Returns cause-specific due days if configured in due_days_by_cause, otherwise due_days_default. */
    public int getDueDaysForCause(ExceptionCause cause) {
        int fallback = getDueDaysDefault();
        if (cause == null) {
            return fallback;
        }
        return getDueDaysByCauseMap().getOrDefault(cause.name(), fallback);
    }

    /** Preloads the full per-cause due-days map in a single lookup for batch case creation. */
    public Map<String, Integer> getDueDaysByCauseMap() {
        return settingRepository.findById("due_days_by_cause")
            .map(Setting::getSettingValue)
            .map(this::parseCauseDaysMap)
            .orElseGet(Map::of);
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

        if (nextTolerance.compareTo(BigDecimal.ZERO) < 0) {
            throw ApiException.badRequest("matchTolerance must be >= 0");
        }
        if (nextReject.compareTo(BigDecimal.ZERO) < 0 || nextAccept.compareTo(BigDecimal.ONE) > 0) {
            throw ApiException.badRequest("zoneAccept and zoneReject must be between 0.00 and 1.00");
        }
        if (nextReject.compareTo(nextAccept) >= 0) {
            throw ApiException.badRequest("zoneReject must be strictly less than zoneAccept");
        }
        if (nextDueDays < 1) {
            throw ApiException.badRequest("dueDaysDefault must be >= 1");
        }

        upsertSetting("match_tolerance", nextTolerance.toPlainString());
        upsertSetting("zone_accept", nextAccept.toPlainString());
        upsertSetting("zone_reject", nextReject.toPlainString());
        upsertSetting("due_days_default", String.valueOf(nextDueDays));

        return new SettingsPayload(nextTolerance, nextAccept, nextReject, nextDueDays, getDueDaysByCauseMap());
    }

    private void upsertSetting(String key, String value) {
        Setting setting = settingRepository.findById(key).orElseGet(() -> {
            Setting s = new Setting();
            s.setSettingKey(key);
            return s;
        });
        setting.setSettingValue(value);
        settingRepository.save(setting);
    }

    private BigDecimal getDecimal(String key, BigDecimal fallback) {
        return settingRepository.findById(key)
            .map(Setting::getSettingValue)
            .map(BigDecimal::new)
            .orElse(fallback);
    }

    private int getInt(String key, int fallback) {
        return settingRepository.findById(key)
            .map(Setting::getSettingValue)
            .map(Integer::parseInt)
            .orElse(fallback);
    }

    private Map<String, Integer> parseCauseDaysMap(String json) {
        try {
            Map<String, Integer> parsed = objectMapper.readValue(json, new TypeReference<>() {});
            return new HashMap<>(parsed);
        } catch (Exception ex) {
            return Map.of();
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
        @JsonAlias("due_days_default") Integer dueDaysDefault
    ) {}
}
