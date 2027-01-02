# Wave 1 Handoff — Settings API, Exception Handling & Initial ML Proxy

> **Status:** Complete & Verified  
> **Scope:** `SettingsController`, `SettingsService`, `GlobalExceptionHandler`, temporary `MlController`

---

## 1. Deliverables Completed in Wave 1
- **Settings API (`GET /api/settings`, `PUT /api/settings`):** Verified against database schema and Flyway migrations (`V1`–`V5`).
- **404 Route Handling:** Updated `GlobalExceptionHandler` to return `404 Not Found` for unmapped routes (`NoResourceFoundException`) instead of `500`.
- **Exception Alignment:** Standardized `CaseService.java` to import `com.deltrix.config.ApiException`.
- **Initial ML Info Proxy:** Confirmed `GET /api/ml/info` routing via `com.deltrix.matching.MlController` (subsequently removed in commit `8f1f4be` when porting the full `com.deltrix.ml` package).

---

## 2. Request & Error Handling Flow

```mermaid
sequenceDiagram
    participant C as Client / Frontend
    participant G as GlobalExceptionHandler
    participant S as SettingsController / Service
    participant DB as PostgreSQL

    C->>S: GET / PUT /api/settings
    S->>DB: Query / Persist Setting rows
    DB-->>S: Updated settings
    S-->>C: 200 OK (JSON)

    C->>G: GET /api/unknown-route
    G-->>C: 404 Not Found (NoResourceFoundException)
```
