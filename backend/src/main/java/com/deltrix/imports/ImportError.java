package com.deltrix.imports;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "import_errors")
public class ImportError {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "batch_id", nullable = false)
    private Long batchId;

    @Column(name = "`row_number`", nullable = false)
    private int rowNumber;

    @Column(name = "field_name", nullable = false, length = 40)
    private String fieldName;

    @Column(name = "message", nullable = false, length = 300)
    private String message;

    protected ImportError() {
    }

    public ImportError(Long batchId, int rowNumber, String fieldName, String message) {
        this.batchId = batchId;
        this.rowNumber = rowNumber;
        this.fieldName = fieldName;
        this.message = message;
    }

    public Long getId() {
        return id;
    }

    public Long getBatchId() {
        return batchId;
    }

    public int getRowNumber() {
        return rowNumber;
    }

    public String getFieldName() {
        return fieldName;
    }

    public String getMessage() {
        return message;
    }
}
