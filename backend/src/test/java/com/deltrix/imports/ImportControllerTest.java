package com.deltrix.imports;

import com.deltrix.config.GlobalExceptionHandler;
import com.deltrix.common.MethodSecurityConfiguration;
import com.deltrix.common.Source;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.security.test.context.support.WithMockUser;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(ImportController.class)
@AutoConfigureMockMvc(addFilters = false)
@Import({
        GlobalExceptionHandler.class,
        MethodSecurityConfiguration.class
})
@WithMockUser(roles = "ADMIN")
class ImportControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private ImportService importService;

    @Test
    void listImportsReturnsEmptyList() throws Exception {
        when(importService.listImports(null)).thenReturn(List.of());

        mockMvc.perform(get("/api/imports"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$").isArray())
                .andExpect(jsonPath("$.length()").value(0));
    }

    @Test
    void getImportErrorsReturnsErrorDetails() throws Exception {
        when(importService.getImportErrors(12L)).thenReturn(List.of(
                new ImportErrorDetail(3, "date", "Invalid date")
        ));

        mockMvc.perform(get("/api/imports/12/errors"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].rowNumber").value(3))
                .andExpect(jsonPath("$[0].field").value("date"))
                .andExpect(jsonPath("$[0].message").value("Invalid date"));
    }

    @Test
    void uploadReturnsImportResult() throws Exception {
        MockMultipartFile file = new MockMultipartFile(
                "file",
                "books.csv",
                "text/csv",
                "id,vendor,invoice,date,amount\n1,ABC,INV1,2026-12-01,100.00"
                        .getBytes()
        );

        when(importService.importCsv(
                any(),
                any(),
                any(),
                any()
        )).thenReturn(new ImportUploadResult(12L, 1, 1, 0, false));

        mockMvc.perform(multipart("/api/imports")
                        .file(file)
                        .param("source", "BOOKS")
                        .param("clientId", "7")
                        .param("period", "2026-12"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.importId").value(12))
                .andExpect(jsonPath("$.rowCount").value(1))
                .andExpect(jsonPath("$.validRows").value(1))
                .andExpect(jsonPath("$.errorCount").value(0))
                .andExpect(jsonPath("$.duplicate").value(false));
    }

    @Test
    void invalidSourceReturnsBadRequestEnvelope() throws Exception {
        MockMultipartFile file = new MockMultipartFile(
                "file",
                "books.csv",
                "text/csv",
                "id,vendor,invoice,date,amount".getBytes()
        );

        mockMvc.perform(multipart("/api/imports")
                        .file(file)
                        .param("source", "UNKNOWN")
                        .param("clientId", "7")
                        .param("period", "2026-12"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.timestamp").exists())
                .andExpect(jsonPath("$.status").value(400))
                .andExpect(jsonPath("$.error").value("Bad Request"))
                .andExpect(jsonPath("$.message").exists())
                .andExpect(jsonPath("$.path").value("/api/imports"));
    }

    @Test
    @WithMockUser(roles = "REVIEWER")
    void reviewerCannotUploadImport() throws Exception {
        MockMultipartFile file = new MockMultipartFile(
                "file",
                "books.csv",
                "text/csv",
                "id,vendor,invoice,date,amount".getBytes()
        );

        mockMvc.perform(multipart("/api/imports")
                        .file(file)
                        .param("source", "BOOKS")
                        .param("clientId", "7")
                        .param("period", "2026-12"))
                .andExpect(status().isForbidden());
    }
}