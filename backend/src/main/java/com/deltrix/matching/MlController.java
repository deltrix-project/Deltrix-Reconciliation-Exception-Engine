package com.deltrix.matching;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.Map;

@RestController
@RequestMapping("/api/ml")
public class MlController {

    private final RestClient restClient;
    private final String mlBaseUrl;

    public MlController(@Value("${deltrix.ml.base-url:http://ml:8000}") String mlBaseUrl) {
        this.mlBaseUrl = mlBaseUrl;
        this.restClient = RestClient.builder().baseUrl(mlBaseUrl).build();
    }

    @GetMapping("/info")
    public ResponseEntity<?> info() {
        try {
            String body = restClient.get()
                    .uri("/health")
                    .accept(MediaType.APPLICATION_JSON)
                    .retrieve()
                    .body(String.class);
            return ResponseEntity.ok()
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(body);
        } catch (RestClientException ex) {
            return ResponseEntity.status(502)
                    .body(Map.of(
                            "status", "degraded",
                            "mlBaseUrl", mlBaseUrl,
                            "error", ex.getMessage()
                    ));
        }
    }
}