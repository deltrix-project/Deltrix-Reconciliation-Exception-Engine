package com.deltrix;

import com.deltrix.common.Client;
import com.deltrix.common.ClientRepository;
import com.deltrix.common.UserRole;
import com.deltrix.security.User;
import com.deltrix.security.UserRepository;

import org.junit.jupiter.api.Test;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest
@Transactional
class DatabaseLayerIntegrationTest {

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private ClientRepository clientRepository;

    @Autowired
    private PasswordEncoder passwordEncoder;

    @Test
    void shouldFindAllFourSeededUsers() {

        List<String> emails = List.of(
                "admin@deltrix.local",
                "manager@deltrix.local",
                "reviewer@deltrix.local",
                "preparer@deltrix.local"
        );

        for (String email : emails) {
            assertThat(userRepository.findByEmail(email))
                    .isPresent();
        }
    }

    @Test
    void shouldVerifyAdminUserAndBcryptPassword() {

        User admin = userRepository
                .findByEmail("admin@deltrix.local")
                .orElseThrow();

        assertThat(admin.getRole()).isEqualTo(UserRole.ADMIN);
        assertThat(admin.isActive()).isTrue();

        assertThat(passwordEncoder.matches(
                "deltrix-dev-2026",
                admin.getPasswordHash()
        )).isTrue();
    }

    @Test
    void shouldFindSeededClient() {

        List<Client> clients = clientRepository.findAll();

        assertThat(clients)
                .extracting(Client::getName)
                .contains("Acme Retail Ltd");
    }
}