package com.deltrix.security;

import com.deltrix.common.UserRole;
import jakarta.validation.constraints.NotBlank;

public class AuthDtos {

    public record LoginRequest(
            @NotBlank(message = "Email is required")
            String email,

            @NotBlank(message = "Password is required")
            String password
    ) {
    }

    public record LoginResponse(
            String token,
            UserRole role
    ) {
    }
}
