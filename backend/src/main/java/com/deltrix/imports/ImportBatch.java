package com.deltrix.imports;

import com.deltrix.common.Source;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;

import java.time.Instant;

@Entity
@Table(
        name = "import_batches",
        uniqueConstraints = @UniqueConstraint(
                name = "uq_batch",
                columnNames = {"client_id", "source", "period", "file_sha256"}
        )
)
public class ImportBatch {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "client_id", nullable = false)
    private Long clientId;

    @Enumerated(EnumType.STRING)
    @Column(name = "source", nullable = false, length = 10)
    private Source source;

    @Column(name = "period", nullable = false, columnDefinition = "CHAR(7)")
    private String period;

    @Column(name = "file_sha256", nullable = false, columnDefinition = "CHAR(64)")
    private String fileSha256;

    @Column(name = "row_count", nullable = false)
    private int rowCount;

    @Column(name = "error_count", nullable = false)
    private int errorCount;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    protected ImportBatch() {
    }

    public ImportBatch(Long clientId, Source source, String period, String fileSha256, int rowCount, int errorCount) {
        this.clientId = clientId;
        this.source = source;
        this.period = period;
        this.fileSha256 = fileSha256;
        this.rowCount = rowCount;
        this.errorCount = errorCount;
    }

    @PrePersist
    void onCreate() {
        if (this.createdAt == null) {
            this.createdAt = Instant.now();
        }
    }

    public Long getId() {
        return id;
    }

    public Long getClientId() {
        return clientId;
    }

    public Source getSource() {
        return source;
    }

    public String getPeriod() {
        return period;
    }

    public String getFileSha256() {
        return fileSha256;
    }

    public int getRowCount() {
        return rowCount;
    }

    public int getErrorCount() {
        return errorCount;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }
}
