
package com.deltrix.cases;

import java.math.BigDecimal;
import java.math.MathContext;
import java.time.LocalDate;

public final class CasePriority {

    // BLOCK 1: Calculation constants

    private static final BigDecimal THIRTY =
            new BigDecimal("30");

    private static final BigDecimal OVERDUE_FACTOR =
            new BigDecimal("2.0");

    private static final BigDecimal DUE_SOON_FACTOR =
            new BigDecimal("1.5");

    private static final BigDecimal NORMAL_FACTOR =
            BigDecimal.ONE;

    private static final MathContext PRECISION =
            MathContext.DECIMAL128;

    // BLOCK 2: Prevent unnecessary object creation

    private CasePriority() {
    }

    // BLOCK 3: Calculate the SLA deadline factor

    public static BigDecimal deadlineFactor(
            LocalDate dueDate,
            LocalDate today) {

        if (dueDate == null) {
            return NORMAL_FACTOR;
        }

        if (dueDate.isBefore(today)) {
            return OVERDUE_FACTOR;
        }

        if (!dueDate.isAfter(today.plusDays(3))) {
            return DUE_SOON_FACTOR;
        }

        return NORMAL_FACTOR;
    }

    // BLOCK 4: Calculate the priority score

    public static BigDecimal calculate(
            BigDecimal valueAmount,
            int ageDays,
            LocalDate dueDate,
            LocalDate today) {

        BigDecimal ageFactor = BigDecimal.ONE.add(
                BigDecimal.valueOf(ageDays)
                        .divide(THIRTY, PRECISION),
                PRECISION);

        BigDecimal deadlineFactor =
                deadlineFactor(dueDate, today);

        return valueAmount
                .multiply(ageFactor, PRECISION)
                .multiply(deadlineFactor, PRECISION);
    }
}
