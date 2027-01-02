package com.deltrix.security;

import com.deltrix.config.DeltrixProperties;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;

import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.stereotype.Service;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.Date;

@Service
public class JwtService {

    private final DeltrixProperties properties;

    public JwtService(DeltrixProperties properties) {
        this.properties = properties;
    }

    // Generate JWT signing key
    private SecretKey getSigningKey() {

        String secret = properties.getJwt().getSecret();

        return Keys.hmacShaKeyFor(
                secret.getBytes(StandardCharsets.UTF_8)
        );
    }

    // Generate JWT token
    public String generateToken(UserPrincipal user) {

        Date issuedAt = new Date();

        Date expiration = new Date(
                issuedAt.getTime()
                        + properties.getJwt().getExpirationHours()
                        * 60L * 60L * 1000L
        );

        return Jwts.builder()
                .subject(user.getUsername())
                .claim("userId", user.getId())
                .claim("role", user.getRole().name())
                .issuedAt(issuedAt)
                .expiration(expiration)
                .signWith(getSigningKey())
                .compact();
    }

    // Extract email from JWT
    public String extractEmail(String token) {

        return extractAllClaims(token).getSubject();
    }

    // Extract user ID from JWT
    public Long extractUserId(String token) {

        return extractAllClaims(token).get("userId", Long.class);
    }

    // Extract all JWT claims
    public Claims extractAllClaims(String token) {

        return Jwts.parser()
                .verifyWith(getSigningKey())
                .build()
                .parseSignedClaims(token)
                .getPayload();
    }

    // Validate JWT token
    public boolean isTokenValid(
            String token,
            UserDetails userDetails
    ) {

        try {

            String email = extractEmail(token);

            Date expiration = extractAllClaims(token).getExpiration();

            return email.equals(userDetails.getUsername())
                    && expiration != null
                    && expiration.after(new Date());

        } catch (JwtException | IllegalArgumentException exception) {

            return false;
        }
    }
}