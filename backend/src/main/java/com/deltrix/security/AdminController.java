package com.deltrix.security;

import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
public class AdminController {

    private final AdminUserService adminUserService;

    public AdminController(AdminUserService adminUserService) {
        this.adminUserService = adminUserService;
    }

    // Get all users (ADMIN only)
    @GetMapping("/api/admin/users")
    public ResponseEntity<List<AdminUserDtos.UserSummary>> getAllUsers() {
        return ResponseEntity.ok(adminUserService.getAllUsers());
    }

    // Create a new user (ADMIN only)
    @PostMapping("/api/admin/users")
    public ResponseEntity<AdminUserDtos.UserSummary> createUser(
            @Valid @RequestBody AdminUserDtos.CreateUserRequest request) {

        AdminUserDtos.UserSummary user = adminUserService.createUser(request);

        return ResponseEntity.status(HttpStatus.CREATED).body(user);
    }

    // Update user using PATCH (ADMIN only)
    @PatchMapping("/api/admin/users/{id}")
    public ResponseEntity<AdminUserDtos.UserSummary> patchUser(
            @PathVariable Long id,
            @Valid @RequestBody AdminUserDtos.UpdateUserRequest request) {

        return ResponseEntity.ok(adminUserService.updateUser(id, request));
    }

    // Update user using PUT (ADMIN only)
    @PutMapping("/api/admin/users/{id}")
    public ResponseEntity<AdminUserDtos.UserSummary> updateUser(
            @PathVariable Long id,
            @Valid @RequestBody AdminUserDtos.UpdateUserRequest request) {

        return ResponseEntity.ok(adminUserService.updateUser(id, request));
    }

    // Get active users for dropdowns (any authenticated user)
    @GetMapping("/api/users/options")
    public ResponseEntity<List<AdminUserDtos.UserOption>> getUserOptions() {
        return ResponseEntity.ok(adminUserService.getActiveUserOptions());
    }
}