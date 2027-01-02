
package com.deltrix.cases;

import com.deltrix.common.CaseStatus;
import com.deltrix.common.ExceptionCause;

public final class CaseGuidance {

    // BLOCK 1: Utility class constructor

    private CaseGuidance() {
    }

    // BLOCK 2: Resolution status helper

    private static boolean isResolved(CaseStatus status) {
        return status == CaseStatus.RESOLVED_MATCHED
                || status == CaseStatus.RESOLVED_ACCEPTED;
    }

    // BLOCK 3: Recommended next action

    public static String nextStep(
            ExceptionCase c,
            boolean closureProposed) {

        if (isResolved(c.getStatus())) {
            return "No further action required.";
        }

        if (closureProposed) {
            return "Review the proposed match and confirm resolution.";
        }

        if (c.getStatus() == CaseStatus.ESCALATED) {
            return "Refer the exception to an ADMIN or MANAGER.";
        }

        return switch (c.getCause()) {

            case FORMAT ->
                    "Verify invoice formatting and normalized identifiers.";

            case ROUNDING ->
                    "Check the amount difference against the allowed tolerance.";

            case ID_TYPO ->
                    "Verify and correct the invoice identifier.";

            case MISSING_IN_SUPPLIER_DATA ->
                    "Request the missing invoice from the supplier.";

            case MISSING_IN_BOOKS ->
                    "Verify whether the invoice is missing from the books.";

            case AMOUNT_GAP ->
                    "Investigate the amount variance.";

            case DUPLICATE ->
                    "Review possible duplicate invoice records.";

            case TIMING ->
                    "Check whether the invoice belongs to another period.";

            case UNKNOWN ->
                    "Investigate the discrepancy and document the findings.";
        };
    }

    // BLOCK 4: Cause-specific explanation

    private static String causeExplanation(
            ExceptionCause cause) {

        return switch (cause) {

            case FORMAT ->
                    "A formatting discrepancy was identified.";

            case ROUNDING ->
                    "The discrepancy may involve amount rounding.";

            case ID_TYPO ->
                    "The invoice identifier may contain a typing error.";

            case MISSING_IN_SUPPLIER_DATA ->
                    "A corresponding supplier record is missing.";

            case MISSING_IN_BOOKS ->
                    "A corresponding books record is missing.";

            case AMOUNT_GAP ->
                    "An amount discrepancy requires investigation.";

            case DUPLICATE ->
                    "The records may contain a duplicate invoice.";

            case TIMING ->
                    "The discrepancy may relate to accounting periods.";

            case UNKNOWN ->
                    "The cause of the discrepancy requires investigation.";
        };
    }

    // BLOCK 5: Complete explanation

    public static String explanation(
            ExceptionCase c,
            boolean closureProposed) {

        StringBuilder result = new StringBuilder(
                causeExplanation(c.getCause()));

        result.append(" Case value: ")
                .append(c.getValueAmount().toPlainString())
                .append(".");

        result.append(" Status: ")
                .append(c.getStatus())
                .append(".");

        if (c.getDueDate() != null) {
            result.append(" SLA due date: ")
                    .append(c.getDueDate())
                    .append(".");
        }

        if (closureProposed && !isResolved(c.getStatus())) {
            result.append(
                    " A closure proposal exists and requires human review.");
        }

        return result.toString();
    }
}
