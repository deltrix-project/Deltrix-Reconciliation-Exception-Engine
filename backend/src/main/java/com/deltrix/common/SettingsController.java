package com.deltrix.common;

import com.deltrix.common.SettingsService.SettingsPayload;
import com.deltrix.common.SettingsService.SettingsUpdateRequest;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** Exposes live-tunable matching thresholds and tolerance settings. */
@RestController
public class SettingsController {

    private final SettingsService settingsService;

    public SettingsController(SettingsService settingsService) {
        this.settingsService = settingsService;
    }

    @GetMapping("/api/settings")
    public SettingsPayload getSettings() {
        return settingsService.getSettings();
    }

    @PutMapping("/api/settings")
    @PreAuthorize("hasAnyRole('ADMIN','MANAGER')")
    public SettingsPayload updateSettings(@RequestBody SettingsUpdateRequest request) {
        return settingsService.updateSettings(request);
    }
}
