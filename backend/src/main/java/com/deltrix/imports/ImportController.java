package com.deltrix.imports;

import com.deltrix.config.ApiException;
import com.deltrix.common.Source;
import org.springframework.http.MediaType;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.util.List;

@RestController
@RequestMapping("/api/imports")
public class ImportController {

    private final ImportService importService;

    public ImportController(ImportService importService) {
        this.importService = importService;
    }

    @GetMapping
    @PreAuthorize("isAuthenticated()")
    public List<ImportBatchSummary> listImports(
            @RequestParam(required = false) Long clientId
    ) {
        return importService.listImports(clientId);
    }

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @PreAuthorize("hasAnyRole('ADMIN', 'MANAGER', 'PREPARER')")
    public ImportUploadResult uploadImport(
            @RequestPart("file") MultipartFile file,
            @RequestParam("source") String sourceValue,
            @RequestParam("clientId") Long clientId,
            @RequestParam("period") String period
    ) {
        Source source;
        try {
            source = Source.fromString(sourceValue);
        } catch (IllegalArgumentException exception) {
            throw ApiException.badRequest(exception.getMessage());
        }

        try {
            return importService.importCsv(
                    clientId,
                    source,
                    period,
                    file.getBytes()
            );
        } catch (IOException exception) {
            throw ApiException.badRequest("Unable to read uploaded CSV file");
        }
    }

    @GetMapping("/{id}/errors")
    @PreAuthorize("isAuthenticated()")
    public List<ImportErrorDetail> getImportErrors(
            @PathVariable("id") Long importId
    ) {
        return importService.getImportErrors(importId);
    }
}
