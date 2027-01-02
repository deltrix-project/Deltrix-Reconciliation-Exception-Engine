package com.deltrix.imports;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;

import java.math.BigDecimal;
import java.time.LocalDate;

@Entity
@Table(
        name = "source_records",
        uniqueConstraints = @UniqueConstraint(
                name = "uq_row",
                columnNames = {"batch_id", "row_id"}
        )
)
public class SourceRecord {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "batch_id", nullable = false)
    private Long batchId;

    @Column(name = "row_id", nullable = false)
    private int rowId;

    @Column(name = "vendor_raw", nullable = false, length = 60)
    private String vendorRaw;

    @Column(name = "vendor_norm", nullable = false, length = 60)
    private String vendorNorm;

    @Column(name = "invoice_raw", nullable = false, length = 60)
    private String invoiceRaw;

    @Column(name = "invoice_norm", nullable = false, length = 60)
    private String invoiceNorm;

    @Column(name = "invoice_date", nullable = false)
    private LocalDate invoiceDate;

    @Column(name = "amount", nullable = false, precision = 15, scale = 2)
    private BigDecimal amount;

    protected SourceRecord() {
    }

    public SourceRecord(
            Long batchId,
            int rowId,
            String vendorRaw,
            String vendorNorm,
            String invoiceRaw,
            String invoiceNorm,
            LocalDate invoiceDate,
            BigDecimal amount
    ) {
        this.batchId = batchId;
        this.rowId = rowId;
        this.vendorRaw = vendorRaw;
        this.vendorNorm = vendorNorm;
        this.invoiceRaw = invoiceRaw;
        this.invoiceNorm = invoiceNorm;
        this.invoiceDate = invoiceDate;
        this.amount = amount;
    }

    public Long getId() {
        return id;
    }

    public Long getBatchId() {
        return batchId;
    }

    public int getRowId() {
        return rowId;
    }

    public String getVendorRaw() {
        return vendorRaw;
    }

    public String getVendorNorm() {
        return vendorNorm;
    }

    public String getInvoiceRaw() {
        return invoiceRaw;
    }

    public String getInvoiceNorm() {
        return invoiceNorm;
    }

    public LocalDate getInvoiceDate() {
        return invoiceDate;
    }

    public BigDecimal getAmount() {
        return amount;
    }
}
