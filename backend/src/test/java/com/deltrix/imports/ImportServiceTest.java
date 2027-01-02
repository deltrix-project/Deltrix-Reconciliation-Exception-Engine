
package com.deltrix.imports;

import com.deltrix.config.ApiException;
import com.deltrix.common.ClientRepository;
import com.deltrix.common.Source;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.ParameterizedPreparedStatementSetter;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionStatus;

import java.nio.charset.StandardCharsets;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class ImportServiceTest {

    @Mock
    private ClientRepository clientRepository;

    @Mock
    private ImportBatchRepository importBatchRepository;

    @Mock
    private ImportErrorRepository importErrorRepository;

    @Mock
    private JdbcTemplate jdbcTemplate;

    @Mock
    private PlatformTransactionManager transactionManager;

    @Mock
    private TransactionStatus transactionStatus;

    private ImportService importService;

    @BeforeEach
    void setUp() {
        lenient().when(transactionManager.getTransaction(any(TransactionDefinition.class)))
                .thenReturn(transactionStatus);

        importService = new ImportService(
                clientRepository,
                importBatchRepository,
                importErrorRepository,
                jdbcTemplate,
                transactionManager
        );
    }

    @Test
    void importCsvSavesBatchAndUsesJdbcBatchUpdates() throws Exception {
        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                eq(1L), eq(Source.BOOKS), eq("2026-12"), anyString()))
                .thenReturn(Optional.empty());

        when(importBatchRepository.saveAndFlush(any(ImportBatch.class)))
                .thenAnswer(invocation -> {
                    ImportBatch batch = invocation.getArgument(0);
                    var idField = ImportBatch.class.getDeclaredField("id");
                    idField.setAccessible(true);
                    idField.set(batch, 42L);
                    return batch;
                });

        String csv = "\uFEFFid,vendor,invoice,date,amount\n"
                + "1,Acme Retail Ltd,inv/1001,2026-12-28,150.50\n"
                + "2,Bad Date Vendor,INV-1002,2026-02-30,75.00\n";

        ImportUploadResult result = importService.importCsv(
                1L, Source.BOOKS, "2026-12", csv.getBytes(StandardCharsets.UTF_8)
        );

        assertEquals(42L, result.importId());
        assertEquals(2, result.rowCount());
        assertEquals(1, result.validRows());
        assertEquals(1, result.errorCount());
        assertFalse(result.duplicate());

        verify(jdbcTemplate).batchUpdate(
                eq(ImportService.SOURCE_RECORD_INSERT_SQL),
                anyCollection(),
                eq(ImportService.BATCH_SIZE),
                any(ParameterizedPreparedStatementSetter.class)
        );

        verify(jdbcTemplate).batchUpdate(
                eq(ImportService.IMPORT_ERROR_INSERT_SQL),
                anyCollection(),
                eq(ImportService.BATCH_SIZE),
                any(ParameterizedPreparedStatementSetter.class)
        );

        verify(transactionManager).getTransaction(argThat(
                definition -> definition.getPropagationBehavior()
                        == TransactionDefinition.PROPAGATION_REQUIRES_NEW
        ));
        verify(transactionManager).commit(transactionStatus);
    }

    @Test
    void importCsvReturnsDuplicateBatchWithoutReInserting() throws Exception {
        byte[] bytes = (
                "id,vendor,invoice,date,amount\n"
                + "1,Acme,INV1,2026-12-28,10.00\n"
        ).getBytes(StandardCharsets.UTF_8);

        String sha = ImportService.computeSha256(bytes);

        ImportBatch existing = new ImportBatch(
                1L, Source.SUPPLIER, "2026-12", sha, 10, 2
        );

        var idField = ImportBatch.class.getDeclaredField("id");
        idField.setAccessible(true);
        idField.set(existing, 77L);

        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                1L, Source.SUPPLIER, "2026-12", sha
        )).thenReturn(Optional.of(existing));

        ImportUploadResult result = importService.importCsv(
                1L, Source.SUPPLIER, "2026-12", bytes
        );

        assertEquals(77L, result.importId());
        assertEquals(10, result.rowCount());
        assertEquals(8, result.validRows());
        assertEquals(2, result.errorCount());
        assertTrue(result.duplicate());

        verify(importBatchRepository, never()).saveAndFlush(any());
        verifyNoInteractions(jdbcTemplate, transactionManager);
    }

    @Test
    void importCsvHandlesConcurrentDuplicateBatch() throws Exception {
        byte[] bytes = (
                "id,vendor,invoice,date,amount\n"
                + "1,Acme,INV1,2026-12-28,10.00\n"
        ).getBytes(StandardCharsets.UTF_8);

        String sha = ImportService.computeSha256(bytes);

        ImportBatch winningBatch = new ImportBatch(
                1L, Source.SUPPLIER, "2026-12", sha, 1, 0
        );

        var idField = ImportBatch.class.getDeclaredField("id");
        idField.setAccessible(true);
        idField.set(winningBatch, 88L);

        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                1L, Source.SUPPLIER, "2026-12", sha
        )).thenReturn(Optional.empty(), Optional.of(winningBatch));

        when(importBatchRepository.saveAndFlush(any(ImportBatch.class)))
                .thenThrow(new DataIntegrityViolationException("Duplicate batch"));

        ImportUploadResult result = importService.importCsv(
                1L, Source.SUPPLIER, "2026-12", bytes
        );

        assertEquals(88L, result.importId());
        assertEquals(1, result.rowCount());
        assertEquals(1, result.validRows());
        assertEquals(0, result.errorCount());
        assertTrue(result.duplicate());

        verifyNoInteractions(jdbcTemplate);
        verify(transactionManager).rollback(transactionStatus);
    }

    @Test
    void importCsvRejectsUnknownClientWith404() {
        when(clientRepository.existsById(999L)).thenReturn(false);

        ApiException exception = assertThrows(
                ApiException.class,
                () -> importService.importCsv(
                        999L,
                        Source.BOOKS,
                        "2026-12",
                        "id,vendor,invoice,date,amount\n".getBytes(StandardCharsets.UTF_8)
                )
        );

        assertEquals(HttpStatus.NOT_FOUND, exception.getStatus());
    }

    @Test
    void importCsvRejectsInvalidPeriodWith400() {
        ApiException exception = assertThrows(
                ApiException.class,
                () -> importService.importCsv(
                        1L,
                        Source.BOOKS,
                        "2026-13",
                        "id,vendor,invoice,date,amount\n".getBytes(StandardCharsets.UTF_8)
                )
        );

        assertEquals(HttpStatus.BAD_REQUEST, exception.getStatus());
    }

    @Test
    void importCsvRejectsMissingHeadersWith400() {
        when(clientRepository.existsById(1L)).thenReturn(true);
        when(importBatchRepository.findByClientIdAndSourceAndPeriodAndFileSha256(
                eq(1L), eq(Source.BOOKS), eq("2026-12"), anyString()
        )).thenReturn(Optional.empty());

        ApiException exception = assertThrows(
                ApiException.class,
                () -> importService.importCsv(
                        1L,
                        Source.BOOKS,
                        "2026-12",
                        "id,vendor,invoice\n".getBytes(StandardCharsets.UTF_8)
                )
        );

        assertEquals(HttpStatus.BAD_REQUEST, exception.getStatus());
        verify(importBatchRepository, never()).saveAndFlush(any());
    }
}
