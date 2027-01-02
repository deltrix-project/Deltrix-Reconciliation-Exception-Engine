
package com.deltrix.cases;

import com.deltrix.common.CaseStatus;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;

public interface ExceptionCaseRepository
        extends JpaRepository<ExceptionCase, Long> {

    // Find all cases belonging to a client.
    List<ExceptionCase> findByClientId(Long clientId);

    // Find cases belonging to a client with a specific status.
    List<ExceptionCase> findByClientIdAndStatus(
            Long clientId,
            CaseStatus status
    );

    // Find cases with a specific status when no client filter is supplied.
    List<ExceptionCase> findByStatus(CaseStatus status);

    // Find unresolved cases from periods earlier than the current period.
    List<ExceptionCase> findByFirstPeriodLessThanAndStatusIn(
            String firstPeriod,
            Collection<CaseStatus> statuses
    );
}
