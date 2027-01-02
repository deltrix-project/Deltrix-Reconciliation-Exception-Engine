package com.deltrix.imports;

import com.deltrix.common.ApiException;
import com.deltrix.common.ClientRepository;
import com.deltrix.common.Source;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class ImportServiceTest {

    @Mock
    private ClientRepository clientRepository;

    @Mock
    private ImportBatchRepository importBatchRepository;

    @Mock
    private SourceRecordRepository sourceRecordRepository;

    @Mock
    private ImportErrorRepository importErrorRepository;

    private ImportService importService;

    @BeforeEach
    void setUp() {
        importService = new ImportService(
                clientRepository,
                importBatchRepository,
                sourceRecordRepository,
                importErrorRepository
        );
    }

    @Test
    void importCsvSavesValidRowsAndRecordsRowErrors() {
        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                eq(1L), eq(Source.BOOKS), eq("2026-12"), anyString()))
                .thenReturn(Optional.empty());
        when(importBatchRepository.save(any(ImportBatch.class))).thenAnswer(invocation -> {
            ImportBatch batch = invocation.getArgument(0);
            var idField = ImportBatch.class.getDeclaredField("id");
            idField.setAccessible(true);
            idField.set(batch, 42L);
            return batch;
        });

        String csv = "\uFEFFid,vendor,invoice,date,amount\n" +
                     "1, Acme Retail Ltd , inv/1001 ,2026-12-28,150.5\n" +
                     "2,Bad Date Vendor,INV-1002,2026-02-30,75.00\n" +
                     "1,Duplicate Id Vendor,INV-1003,2026-12-28,50.00\n";

        ImportUploadResult result = importService.importCsv(
                1L,
                Source.BOOKS,
                "2026-12",
                csv.getBytes(StandardCharsets.UTF_8)
        );

        assertEquals(42L, result.importId());
        assertEquals(3, result.rowCount());
        assertEquals(1, result.validRows());
        assertEquals(2, result.errorCount());
        assertFalse(result.duplicate());

        @SuppressWarnings("unchecked")
        ArgumentCaptor<List<SourceRecord>> recordsCaptor = ArgumentCaptor.forClass(List.class);
        verify(sourceRecordRepository).saveAll(recordsCaptor.capture());
        List<SourceRecord> savedRecords = recordsCaptor.getValue();
        assertEquals(1, savedRecords.size());
        assertEquals(1, savedRecords.get(0).getRowId());
        assertEquals("Acme Retail Ltd", savedRecords.get(0).getVendorRaw());
        assertEquals("ACME RETAIL LTD", savedRecords.get(0).getVendorNorm());
        assertEquals("inv/1001", savedRecords.get(0).getInvoiceRaw());
        assertEquals("INV1001", savedRecords.get(0).getInvoiceNorm());
        assertEquals(LocalDate.of(2026, 12, 28), savedRecords.get(0).getInvoiceDate());
        assertEquals(new BigDecimal("150.50"), savedRecords.get(0).getAmount());

        @SuppressWarnings("unchecked")
        ArgumentCaptor<List<ImportError>> errorsCaptor = ArgumentCaptor.forClass(List.class);
        verify(importErrorRepository).saveAll(errorsCaptor.capture());
        List<ImportError> savedErrors = errorsCaptor.getValue();
        assertEquals(2, savedErrors.size());
        assertEquals(3, savedErrors.get(0).getRowNumber());
        assertEquals("date", savedErrors.get(0).getFieldName());
        assertEquals(4, savedErrors.get(1).getRowNumber());
        assertEquals("id", savedErrors.get(1).getFieldName());
    }

    @Test
    void importCsvReturnsDuplicateBatchWithoutReInserting() throws Exception {
        byte[] bytes = "id,vendor,invoice,date,amount\n1,Acme,INV1,2026-12-28,10.00\n"
                .getBytes(StandardCharsets.UTF_8);
        String expectedSha = ImportService.computeSha256(bytes);

        ImportBatch existingBatch = new ImportBatch(1L, Source.SUPPLIER, "2026-12", expectedSha, 10, 2);
        var idField = ImportBatch.class.getDeclaredField("id");
        idField.setAccessible(true);
        idField.set(existingBatch, 77L);

        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                1L, Source.SUPPLIER, "2026-12", expectedSha))
                .thenReturn(Optional.of(existingBatch));

        ImportUploadResult result = importService.importCsv(1L, Source.SUPPLIER, "2026-12", bytes);

        assertEquals(77L, result.importId());
        assertEquals(10, result.rowCount());
        assertEquals(8, result.validRows());
        assertEquals(2, result.errorCount());
        assertTrue(result.duplicate());

        verify(importBatchRepository, never()).save(any());
        verify(sourceRecordRepository, never()).saveAll(any());
        verify(importErrorRepository, never()).saveAll(any());
    }

    @Test
    void importCsvRejectsUnknownClientWith404() {
        when(clientRepository.existsById(999L)).thenReturn(false);

        ApiException ex = assertThrows(
                ApiException.class,
                () -> importService.importCsv(999L, Source.BOOKS, "2026-12", "id,vendor,invoice,date,amount\n".getBytes())
        );
        assertEquals(HttpStatus.NOT_FOUND, ex.getStatus());
    }

    @Test
    void importCsvRejectsInvalidPeriodWith400() {
        ApiException ex = assertThrows(
                ApiException.class,
                () -> importService.importCsv(1L, Source.BOOKS, "2026-13", "id,vendor,invoice,date,amount\n".getBytes())
        );
        assertEquals(HttpStatus.BAD_REQUEST, ex.getStatus());
    }

    @Test
    void importCsvRejectsMissingHeadersWith400() {
        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                eq(1L), eq(Source.BOOKS), eq("2026-12"), anyString()))
                .thenReturn(Optional.empty());

        ApiException ex = assertThrows(
                ApiException.class,
                () -> importService.importCsv(1L, Source.BOOKS, "2026-12", "id,vendor,invoice\n".getBytes())
        );
        assertEquals(HttpStatus.BAD_REQUEST, ex.getStatus());
        verify(importBatchRepository, never()).save(any());
    }
}