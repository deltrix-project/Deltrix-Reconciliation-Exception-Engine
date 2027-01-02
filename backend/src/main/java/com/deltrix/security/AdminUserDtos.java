package com.deltrix.security;

import com.deltrix.common.UserRole;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

public class AdminUserDtos {

    public record CreateUserRequest(
            @NotBlank(message = "Email is required")
            @Email(message = "Enter a valid email")
            @Size(max = 160)
            String email,

            @NotBlank(message = "Password is required")
            @Size(min = 8, max = 100)
            String password,

            @NotNull(message = "Role is required")
            UserRole role,

            Boolean active
    ) {}

    public record UpdateUserRequest(
            UserRole role,
            Boolean active,
            String password
    ) {}

    public record UserSummary(
            Long id,
            String email,
            UserRole role,
            boolean active
    ) {}

    public record UserOption(
            Long id,
            String email,
            UserRole role
    ) {}
}