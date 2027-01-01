package com.deltrix.security;

import com.deltrix.common.ApiException;

import com.deltrix.common.UserRole;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

@Service
public class AdminUserService {

    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;

    public AdminUserService(
            UserRepository userRepository,
            PasswordEncoder passwordEncoder) {

        this.userRepository = userRepository;
        this.passwordEncoder = passwordEncoder;
    }

    @Transactional(readOnly = true)
    public List<AdminUserDtos.UserSummary> getAllUsers() {

        return userRepository.findAll()
                .stream()
                .map(this::toSummary)
                .toList();
    }

    @Transactional
    public AdminUserDtos.UserSummary createUser(
            AdminUserDtos.CreateUserRequest request) {

        String email = request.email().trim().toLowerCase();

        if (userRepository.existsByEmail(email)) {
            throw ApiException.conflict("Email is already registered");
        }

        User user = new User();

        user.setEmail(email);
        user.setPasswordHash(
                passwordEncoder.encode(request.password())
        );
        user.setRole(request.role());
        user.setActive(
                request.active() == null || request.active()
        );

        User savedUser = userRepository.save(user);

        return toSummary(savedUser);
    }

    @Transactional
    public AdminUserDtos.UserSummary updateUser(
            Long id,
            AdminUserDtos.UpdateUserRequest request) {

        User user = userRepository.findById(id)
                .orElseThrow(() ->
                        ApiException.notFound("User not found")
                );

        Long currentUserId = getCurrentUserId();

        boolean isSelf = currentUserId.equals(user.getId());

        if (isSelf && Boolean.FALSE.equals(request.active())) {
            throw ApiException.badRequest(
                    "You cannot deactivate your own account"
            );
        }

        if (isSelf
                && request.role() != null
                && request.role() != UserRole.ADMIN) {

            throw ApiException.badRequest(
                    "You cannot remove your own ADMIN role"
            );
        }

        if (request.role() != null) {
            user.setRole(request.role());
        }

        if (request.active() != null) {
            user.setActive(request.active());
        }

        if (request.password() != null) {

            if (request.password().isBlank()
                    || request.password().length() < 8
                    || request.password().length() > 100) {

                throw ApiException.badRequest(
                        "Password must contain between 8 and 100 characters"
                );
            }

            user.setPasswordHash(
                    passwordEncoder.encode(request.password())
            );
        }

        User updatedUser = userRepository.save(user);

        return toSummary(updatedUser);
    }

    @Transactional(readOnly = true)
    public List<AdminUserDtos.UserOption> getActiveUserOptions() {

        return userRepository.findAll()
                .stream()
                .filter(User::isActive)
                .map(user -> new AdminUserDtos.UserOption(
                        user.getId(),
                        user.getEmail(),
                        user.getRole()
                ))
                .toList();
    }

    private Long getCurrentUserId() {

        Authentication authentication =
                SecurityContextHolder.getContext().getAuthentication();

        if (authentication == null
                || !(authentication.getPrincipal() instanceof UserPrincipal principal)) {

            throw ApiException.badRequest(
                    "Authenticated user information is unavailable"
            );
        }

        return principal.getId();
    }

    private AdminUserDtos.UserSummary toSummary(User user) {

        return new AdminUserDtos.UserSummary(
                user.getId(),
                user.getEmail(),
                user.getRole(),
                user.isActive()
        );
    }
}