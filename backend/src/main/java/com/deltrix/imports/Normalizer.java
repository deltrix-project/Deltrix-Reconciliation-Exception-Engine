
package com.deltrix.imports;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.ResolverStyle;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

public final class Normalizer {

    private static final DateTimeFormatter DATE_FORMATTER =
            DateTimeFormatter.ofPattern("uuuu-MM-dd")
                    .withResolverStyle(ResolverStyle.STRICT);

    private static final BigDecimal MAX_AMOUNT =
            new BigDecimal("9999999999999.99");

    private static final List<String> REQUIRED_HEADERS =
            List.of("id", "vendor", "invoice", "date", "amount");

    private static final Pattern SCIENTIFIC_NOTATION =
            Pattern.compile(".*[eE].*");

    private Normalizer() {
    }

    public static String normalizeInvoice(String raw) {
        if (raw == null) {
            throw new IllegalArgumentException("Invoice is required");
        }

        String upper = raw.toUpperCase(Locale.ROOT);
        StringBuilder normalized = new StringBuilder(upper.length());

        upper.codePoints()
                .filter(Character::isLetterOrDigit)
                .forEach(normalized::appendCodePoint);

        int characterCount =
                normalized.codePointCount(0, normalized.length());

        if (characterCount == 0) {
            throw new IllegalArgumentException(
                    "Invoice must contain letters or digits");
        }

        if (characterCount > 60) {
            throw new IllegalArgumentException(
                    "Invoice must not exceed 60 characters");
        }

        return normalized.toString();
    }

    public static String normalizeVendor(String raw) {
        if (raw == null) {
            throw new IllegalArgumentException("Vendor is required");
        }

        String normalized = raw.trim().toUpperCase(Locale.ROOT);

        if (normalized.isEmpty()) {
            throw new IllegalArgumentException("Vendor is required");
        }

        if (normalized.length() > 60) {
            throw new IllegalArgumentException(
                    "Vendor must not exceed 60 characters");
        }

        return normalized;
    }

    public static LocalDate parseDate(String raw) {
        if (raw == null || raw.isBlank()) {
            throw new IllegalArgumentException("Date is required");
        }

        try {
            return LocalDate.parse(raw.trim(), DATE_FORMATTER);
        } catch (RuntimeException exception) {
            throw new IllegalArgumentException(
                    "Date must be a valid date in uuuu-MM-dd format",
                    exception);
        }
    }

    public static BigDecimal parsePositiveAmount(String raw) {
        if (raw == null || raw.isBlank()) {
            throw new IllegalArgumentException("Amount is required");
        }

        String value = raw.trim();

        if (SCIENTIFIC_NOTATION.matcher(value).matches()) {
            throw new IllegalArgumentException(
                    "Scientific notation is not allowed");
        }

        final BigDecimal amount;

        try {
            amount = new BigDecimal(value);
        } catch (NumberFormatException exception) {
            throw new IllegalArgumentException(
                    "Amount must be a valid decimal number", exception);
        }

        if (amount.scale() > 2) {
            throw new IllegalArgumentException(
                    "Amount must have at most 2 decimal places");
        }

        if (amount.compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException(
                    "Amount must be greater than zero");
        }

        if (amount.compareTo(MAX_AMOUNT) > 0) {
            throw new IllegalArgumentException(
                    "Amount exceeds the maximum supported value");
        }

        return amount.setScale(2, RoundingMode.UNNECESSARY);
    }

    public static int parseUniqueId(String raw, Set<Integer> seenIds) {
        if (raw == null || raw.isBlank()) {
            throw new IllegalArgumentException("ID is required");
        }

        if (seenIds == null) {
            throw new IllegalArgumentException(
                    "ID tracking set is required");
        }

        final int id;

        try {
            id = Integer.parseInt(raw.trim());
        } catch (NumberFormatException exception) {
            throw new IllegalArgumentException(
                    "ID must be an integer", exception);
        }

        if (!seenIds.add(id)) {
            throw new IllegalArgumentException("Duplicate ID: " + id);
        }

        return id;
    }

    public static List<String> validateHeaders(List<String> headers) {
        if (headers == null || headers.isEmpty()) {
            throw new IllegalArgumentException(
                    "CSV header row is required");
        }

        Set<String> actualHeaders = new HashSet<>();
        List<String> normalizedHeaders = new java.util.ArrayList<>();

        for (int i = 0; i < headers.size(); i++) {
            String header = headers.get(i);

            if (header == null) {
                throw new IllegalArgumentException(
                        "CSV headers must not be empty");
            }

            // Strip BOM before trimming whitespace.
            String cleaned = header;

            if (i == 0) {
                cleaned = stripUtf8Bom(cleaned);
            }

            cleaned = cleaned.trim();

            String normalized = cleaned.toLowerCase(Locale.ROOT);

            if (normalized.isEmpty()) {
                throw new IllegalArgumentException(
                        "CSV headers must not be empty");
            }

            if (!actualHeaders.add(normalized)) {
                throw new IllegalArgumentException(
                        "Duplicate CSV header: " + normalized);
            }

            normalizedHeaders.add(normalized);
        }

        for (String required : REQUIRED_HEADERS) {
            if (!actualHeaders.contains(required)) {
                throw new IllegalArgumentException(
                        "Missing required CSV header: " + required);
            }
        }

        return List.copyOf(normalizedHeaders);
    }

    public static String stripUtf8Bom(String value) {
        if (value == null || value.isEmpty()) {
            return value;
        }

        if (value.charAt(0) == '\uFEFF') {
            return value.substring(1);
        }

        return value;
    }
}
