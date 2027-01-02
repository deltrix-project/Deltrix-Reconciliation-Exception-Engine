package com.deltrix.cases;

import com.deltrix.common.CaseEventType;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface CaseEventRepository extends JpaRepository<CaseEvent, Long> {

    // Return case events in chronological order.
    // ID provides deterministic ordering when timestamps are equal.
    List<CaseEvent> findByExceptionIdOrderByCreatedAtAscIdAsc(Long exceptionId);

    // Check whether this case already has a specific event.
    boolean existsByExceptionIdAndEventType(
            Long exceptionId,
            CaseEventType eventType
    );
}