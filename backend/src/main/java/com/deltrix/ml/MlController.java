package com.deltrix.ml;

import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** Exposes live ML model card metadata, service status, and AI copilot analysis for the UI. */
@RestController
public class MlController {

    private final LiveMlClient liveMlClient;
    private final AiAssistService aiAssistService;

    public MlController(LiveMlClient liveMlClient, AiAssistService aiAssistService) {
        this.liveMlClient = liveMlClient;
        this.aiAssistService = aiAssistService;
    }

    @GetMapping("/api/ml/info")
    public Map<String, Object> getModelInfo() {
        return liveMlClient.fetchModelInfo();
    }

    @PostMapping("/api/ai/analyze")
    public Map<String, Object> analyze(@RequestBody Map<String, Object> request) {
        return aiAssistService.analyze(request);
    }
}
