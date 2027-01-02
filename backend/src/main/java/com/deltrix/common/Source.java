package com.deltrix.common;

import java.util.Locale;

import com.deltrix.config.ApiException;

public enum Source {
    BOOKS,
    SUPPLIER;

    public static Source fromString(String raw) {
        if (raw == null || raw.isBlank()) {
            throw ApiException.badRequest("Source is required (BOOKS or SUPPLIER)");
        }
        try {
            return Source.valueOf(raw.trim().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException exception) {
            throw ApiException.badRequest("Invalid source: " + raw + " (expected BOOKS or SUPPLIER)");
        }
    }
}