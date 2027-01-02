package com.deltrix.imports;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.*;

class NormalizerTest {

    @Test
    void normalizeInvoiceKeepsOnlyUppercaseUnicodeLettersAndDigits() {
        assertEquals("INV1001", Normalizer.normalizeInvoice(" inv/1001- "));
        assertEquals("CAFÉ１２", Normalizer.normalizeInvoice("café１２"));
    }

    @Test
    void normalizeInvoiceRejectsNullAndEmptyValues() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.normalizeInvoice(null));
        assertThrows(IllegalArgumentException.class, () -> Normalizer.normalizeInvoice("---"));
    }

    @Test
    void normalizeVendorTrimsAndUppercases() {
        assertEquals("ACME RETAIL LTD", Normalizer.normalizeVendor("  Acme Retail Ltd  "));
    }

    @Test
    void normalizeVendorRejectsBlankValues() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.normalizeVendor("   "));
    }

    @Test
    void parseDateAcceptsStrictIsoDate() {
        assertEquals(LocalDate.of(2026, 12, 27), Normalizer.parseDate("2026-12-27"));
    }

    @Test
    void parseDateRejectsInvalidCalendarDate() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parseDate("2026-02-30"));
    }

    @Test
    void parseDateRejectsNonIsoDate() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parseDate("27/12/2026"));
    }

    @Test
    void parsePositiveAmountReturnsScaleTwoBigDecimal() {
        BigDecimal result = Normalizer.parsePositiveAmount("125.5");
        assertEquals(new BigDecimal("125.50"), result);
        assertEquals(2, result.scale());
    }

    @Test
    void parsePositiveAmountRejectsZeroAndNegativeValues() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parsePositiveAmount("0"));
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parsePositiveAmount("-10.00"));
    }

    @Test
    void parsePositiveAmountRejectsMoreThanTwoDecimalPlaces() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parsePositiveAmount("10.001"));
    }

    @Test
    void parsePositiveAmountRejectsScientificNotation() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parsePositiveAmount("1e3"));
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parsePositiveAmount("1E3"));
    }

    @Test
    void parsePositiveAmountAcceptsMaximumSupportedValue() {
        assertEquals(new BigDecimal("9999999999999.99"), Normalizer.parsePositiveAmount("9999999999999.99"));
    }

    @Test
    void parsePositiveAmountRejectsValueAboveMaximum() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parsePositiveAmount("10000000000000.00"));
    }

    @Test
    void parseUniqueIdAcceptsFirstOccurrence() {
        Set<Integer> seen = new HashSet<>();
        assertEquals(12, Normalizer.parseUniqueId("12", seen));
    }

    @Test
    void parseUniqueIdRejectsDuplicateWithinFile() {
        Set<Integer> seen = new HashSet<>();
        Normalizer.parseUniqueId("12", seen);
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parseUniqueId("12", seen));
    }

    @Test
    void parseUniqueIdRejectsNonInteger() {
        assertThrows(IllegalArgumentException.class, () -> Normalizer.parseUniqueId("12.5", new HashSet<>()));
    }

    @Test
    void validateHeadersAcceptsCaseInsensitiveHeaders() {
        List<String> headers = List.of("ID", "Vendor", "INVOICE", "Date", "Amount");
        assertDoesNotThrow(() -> Normalizer.validateHeaders(headers));
    }

    @Test
    void validateHeadersRejectsMissingRequiredHeader() {
        List<String> headers = List.of("id", "vendor", "invoice", "date");
        assertThrows(IllegalArgumentException.class, () -> Normalizer.validateHeaders(headers));
    }

    @Test
    void validateHeadersRejectsDuplicateHeaders() {
        List<String> headers = List.of("id", "vendor", "invoice", "date", "amount", "ID");
        assertThrows(IllegalArgumentException.class, () -> Normalizer.validateHeaders(headers));
    }

    @Test
    void validateHeadersHandlesUtf8BomOnFirstHeader() {
        List<String> headers = List.of("\uFEFFid", "vendor", "invoice", "date", "amount");
        assertDoesNotThrow(() -> Normalizer.validateHeaders(headers));
    }

      @Test
    void stripUtf8BomRemovesOnlyLeadingBom() {
        assertEquals("id", Normalizer.stripUtf8Bom("\uFEFFid"));
        assertEquals("vendor", Normalizer.stripUtf8Bom("vendor"));
    }

    @Test
    void normalizeInvoicePreservesSupplementaryUnicodeLetters() {
        String input = new String(Character.toChars(0x10428));
        String expected = new String(Character.toChars(0x10400));

        assertEquals(expected, Normalizer.normalizeInvoice(input));
    }

    @Test
    void validateHeadersHandlesBomBeforeWhitespace() {
        List<String> headers = List.of(
                "\uFEFF id ", "vendor", "invoice", "date", "amount");

        assertDoesNotThrow(() -> Normalizer.validateHeaders(headers));
    }
}
