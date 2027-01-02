
package com.deltrix.cases;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.LocalDate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;

class CasePriorityTest {

    // BLOCK 1: Fixed test data

    private static final LocalDate TODAY =
            LocalDate.of(2027, 1, 2);

    private static final BigDecimal AMOUNT =
            new BigDecimal("10000.00");

    // BLOCK 2: Decimal comparison helper

    private void assertDecimal(
            String expected,
            BigDecimal actual) {

        assertEquals(
                0,
                new BigDecimal(expected).compareTo(actual),
                "Unexpected priority score");
    }

    // BLOCK 3: Normal priority

    @Test
    void shouldCalculateNormalPriority() {

        BigDecimal result = CasePriority.calculate(
                AMOUNT,
                0,
                TODAY.plusDays(10),
                TODAY);

        assertDecimal("10000", result);
    }

    // BLOCK 4: Overdue priority

    @Test
    void shouldDoublePriorityWhenOverdue() {

        BigDecimal result = CasePriority.calculate(
                AMOUNT,
                30,
                TODAY.minusDays(1),
                TODAY);

        assertDecimal("40000", result);
    }

    // BLOCK 5: Due today

    @Test
    void shouldIncreasePriorityWhenDueToday() {

        BigDecimal result = CasePriority.calculate(
                AMOUNT,
                30,
                TODAY,
                TODAY);

        assertDecimal("30000", result);
    }

    // BLOCK 6: Three-day SLA boundary

    @Test
    void shouldIncreasePriorityWhenDueInThreeDays() {

        BigDecimal result = CasePriority.calculate(
                AMOUNT,
                15,
                TODAY.plusDays(3),
                TODAY);

        assertDecimal("22500", result);
    }

    // BLOCK 7: Four-day SLA boundary

    @Test
    void shouldUseNormalFactorWhenDueInFourDays() {

        BigDecimal result = CasePriority.calculate(
                AMOUNT,
                15,
                TODAY.plusDays(4),
                TODAY);

        assertDecimal("15000", result);
    }

    // BLOCK 8: Missing deadline

    @Test
    void shouldUseNormalFactorWhenDueDateIsNull() {

        BigDecimal result = CasePriority.calculate(
                AMOUNT,
                30,
                null,
                TODAY);

        assertDecimal("20000", result);
    }

    // BLOCK 9: Zero amount

    @Test
    void shouldReturnZeroForZeroAmount() {

        BigDecimal result = CasePriority.calculate(
                BigDecimal.ZERO,
                30,
                TODAY.minusDays(1),
                TODAY);

        assertDecimal("0", result);
    }

    // BLOCK 10: Repeating decimal division

    @Test
    void shouldHandleRepeatingDecimalDivision() {

        BigDecimal result = assertDoesNotThrow(() ->
                CasePriority.calculate(
                        AMOUNT,
                        1,
                        TODAY.plusDays(10),
                        TODAY));

        assertDecimal(
                "10333.33",
                result.setScale(
                        2,
                        java.math.RoundingMode.HALF_UP));
    }
}
