package com.deltrix;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import org.junit.jupiter.api.Test;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
class SecurityIntegrationTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    private String login(String email) throws Exception {

        String requestBody = objectMapper.writeValueAsString(
                new LoginRequest(email, "deltrix-dev-2026")
        );

        MvcResult result = mockMvc.perform(
                post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(requestBody)
        )
        .andExpect(status().isOk())
        .andReturn();

        JsonNode response = objectMapper.readTree(
                result.getResponse().getContentAsString()
        );

        return response.get("token").asText();
    }

    @Test
    void unauthenticatedRequestShouldReturn401() throws Exception {

        mockMvc.perform(get("/api/clients"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.timestamp").exists())
                .andExpect(jsonPath("$.status").value(401))
                .andExpect(jsonPath("$.error").value("Unauthorized"))
                .andExpect(jsonPath("$.message").exists())
                .andExpect(jsonPath("$.path").value("/api/clients"));
    }

    @Test
    void adminShouldAccessAdminUsers() throws Exception {

        String token = login("admin@deltrix.local");

        mockMvc.perform(
                get("/api/admin/users")
                        .header("Authorization", "Bearer " + token)
        )
        .andExpect(status().isOk());
    }

    @Test
    void managerShouldNotAccessAdminUsers() throws Exception {

        String token = login("manager@deltrix.local");

        mockMvc.perform(
                get("/api/admin/users")
                        .header("Authorization", "Bearer " + token)
        )
        .andExpect(status().isForbidden())
        .andExpect(jsonPath("$.status").value(403));
    }

    @Test
    void preparerShouldNotAccessAdminUsers() throws Exception {

        String token = login("preparer@deltrix.local");

        mockMvc.perform(
                get("/api/admin/users")
                        .header("Authorization", "Bearer " + token)
        )
        .andExpect(status().isForbidden());
    }

    @Test
    void reviewerShouldAccessUserOptions() throws Exception {

        String token = login("reviewer@deltrix.local");

        mockMvc.perform(
                get("/api/users/options")
                        .header("Authorization", "Bearer " + token)
        )
        .andExpect(status().isOk());
    }

    private record LoginRequest(String email, String password) {}
}