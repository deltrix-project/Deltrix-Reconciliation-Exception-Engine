
package com.deltrix.cases;

import com.deltrix.common.CaseStatus;
import com.deltrix.security.UserPrincipal;

import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/cases")
@PreAuthorize("isAuthenticated()")
public class CaseController {

    // BLOCK 1: Service dependency

    private final CaseService caseService;

    // BLOCK 2: Constructor injection

    public CaseController(CaseService caseService) {
        this.caseService = caseService;
    }

    // BLOCK 3: List cases with optional filters

    @GetMapping
    public List<CaseDtos.CaseListResponse> listCases(

            @RequestParam(
                    name = "status",
                    required = false)
            CaseStatus status,

            @RequestParam(
                    name = "sort",
                    defaultValue = "priority")
            String sort,

            @RequestParam(
                    name = "clientId",
                    required = false)
            Long clientId) {

        return caseService.listCases(
                status,
                sort,
                clientId);
    }

    // BLOCK 4: Retrieve complete case details

    @GetMapping("/{id}")
    public CaseDtos.CaseDetailResponse getCase(

            @PathVariable("id") Long caseId) {

        return caseService.getCase(caseId);
    }

    // BLOCK 5: Update case status or owner

    @PatchMapping("/{id}")
    public CaseDtos.CaseDetailResponse patchCase(

            @PathVariable("id") Long caseId,

            @RequestBody
            CaseDtos.PatchCaseRequest request,

            @AuthenticationPrincipal
            UserPrincipal actor) {

        return caseService.patchCase(
                caseId,
                request,
                actor);
    }

    // BLOCK 6: Append a manual note

    @PostMapping("/{id}/events")
    public CaseDtos.CaseEventResponse addEvent(

            @PathVariable("id") Long caseId,

            @RequestBody
            CaseDtos.CreateEventRequest request,

            @AuthenticationPrincipal
            UserPrincipal actor) {

        return caseService.addEvent(
                caseId,
                request,
                actor);
    }
}
