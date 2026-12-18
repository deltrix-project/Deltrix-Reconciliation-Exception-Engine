```text
DELTRIX_AI_ASSISTED_RECONCILIATION_EXCEPTION_ENGINE-ui-brand-polish/
├── .env.example
├── .gitignore
├── README.md
├── package-lock.json
├── docker-compose.yml
├── scripts/
│   ├── reset-db.ps1
│   └── smoke-test.ps1
├── sample-data/
│   └── synthetic/
│       ├── README.md
│       ├── answer_key.csv
│       ├── books.csv
│       └── supplier.csv
├── backend/
│   ├── .gitattributes
│   ├── .gitignore
│   ├── ASSUMPTIONS.md                    # [QUARANTINE - DO NOT COPY]
│   ├── mvnw
│   ├── mvnw.cmd
│   ├── pom.xml
│   ├── .mvn/wrapper/maven-wrapper.properties
│   ├── starter/
│   │   └── ImportController.java         # [QUARANTINE - DO NOT COPY]
│   └── src/
│       ├── main/
│       │   ├── resources/
│       │   │   ├── application.properties
│       │   │   └── db/migration/
│       │   │       ├── V1__init.sql
│       │   │       ├── V2__seed_defaults.sql
│       │   │       ├── V3__import_errors_and_decision_note.sql
│       │   │       └── V4__roles_active_and_model_choice.sql
│       │   └── java/com/deltrix/
│       │       ├── BackendApplication.java
│       │       ├── cases/
│       │       │   ├── CarryOverService.java
│       │       │   ├── CaseController.java
│       │       │   ├── CaseDtos.java
│       │       │   ├── CaseEvent.java
│       │       │   ├── CaseEventRepository.java
│       │       │   ├── CaseGuidance.java
│       │       │   ├── CaseService.java
│       │       │   ├── ExceptionCase.java
│       │       │   └── ExceptionCaseRepository.java
│       │       ├── common/
│       │       │   ├── CaseEventType.java
│       │       │   ├── CaseStatus.java
│       │       │   ├── Client.java
│       │       │   ├── ClientController.java
│       │       │   ├── ClientRepository.java
│       │       │   ├── ExceptionCause.java
│       │       │   ├── MatchZone.java
│       │       │   ├── Setting.java
│       │       │   ├── SettingRepository.java
│       │       │   ├── SettingsController.java
│       │       │   ├── SettingsService.java
│       │       │   ├── Source.java
│       │       │   └── UserRole.java
│       │       ├── config/
│       │       │   ├── ApiException.java
│       │       │   ├── CorsConfig.java
│       │       │   ├── DeltrixProperties.java
│       │       │   ├── ErrorResponse.java
│       │       │   └── GlobalExceptionHandler.java
│       │       ├── imports/
│       │       │   ├── ImportBatch.java
│       │       │   ├── ImportBatchRepository.java
│       │       │   ├── ImportController.java
│       │       │   ├── ImportDtos.java
│       │       │   ├── ImportError.java
│       │       │   ├── ImportErrorRepository.java
│       │       │   ├── ImportService.java
│       │       │   ├── Normalizer.java
│       │       │   ├── SourceRecord.java
│       │       │   └── SourceRecordRepository.java
│       │       ├── matching/
│       │       │   ├── ExactMatchPass.java
│       │       │   ├── InsightsService.java
│       │       │   ├── MatchPair.java
│       │       │   ├── MatchPairRepository.java
│       │       │   ├── MatchPass.java
│       │       │   ├── MatchingDtos.java
│       │       │   ├── Pair.java
│       │       │   ├── ReconciliationController.java
│       │       │   ├── ReconciliationRun.java
│       │       │   ├── ReconciliationRunRepository.java
│       │       │   ├── ReconciliationService.java
│       │       │   ├── RuleMatcher.java
│       │       │   ├── ToleranceMatchPass.java
│       │       │   └── TypoMatchPass.java
│       │       ├── ml/
│       │       │   ├── AiAssistService.java
│       │       │   ├── LiveMlClient.java
│       │       │   ├── MlController.java
│       │       │   ├── MlDtos.java
│       │       │   ├── MlMatcherService.java
│       │       │   └── OfflineMlLoader.java
│       │       └── security/
│       │           ├── AdminController.java
│       │           ├── AdminUserService.java
│       │           ├── AuthController.java
│       │           ├── AuthDtos.java
│       │           ├── AuthService.java
│       │           ├── JwtAuthFilter.java
│       │           ├── JwtService.java
│       │           ├── SecurityConfig.java
│       │           ├── User.java
│       │           ├── UserPrincipal.java
│       │           └── UserRepository.java
│       └── test/
│           ├── resources/
│           │   ├── application-test.properties
│           │   ├── application.properties
│           │   ├── sample_books.csv
│           │   ├── sample_offline_scores.csv
│           │   └── sample_supplier.csv
│           └── java/com/deltrix/
│               ├── BackendApplicationTests.java
│               ├── DatabaseLayerIntegrationTest.java
│               ├── ImportIntegrationTest.java
│               ├── MlIntegrationTest.java
│               ├── ReconciliationAndCaseIntegrationTest.java
│               ├── SecurityIntegrationTest.java
│               ├── imports/
│               │   └── NormalizerTest.java
│               └── matching/
│                   └── RuleMatcherTest.java
├── frontend/
│   ├── .gitignore
│   ├── ASSUMPTIONS.md                    # [QUARANTINE - DO NOT COPY]
│   ├── README.md
│   ├── eslint.config.js
│   ├── index.html
│   ├── package-lock.json
│   ├── package.json
│   ├── vite.config.js
│   ├── public/
│   │   ├── favicon.svg
│   │   ├── icons.svg
│   │   └── brand/
│   │       └── deltrix-logo.png
│   └── src/
│       ├── App.css
│       ├── App.jsx
│       ├── index.css
│       ├── main.jsx
│       ├── api/
│       │   ├── admin.js
│       │   ├── ai.js
│       │   ├── auth.js
│       │   ├── authStorage.js
│       │   ├── cases.js
│       │   ├── client.js
│       │   ├── clients.js
│       │   ├── config.js
│       │   ├── enums.js
│       │   ├── health.js
│       │   ├── imports.js
│       │   ├── ml.js
│       │   ├── pairUtils.js
│       │   ├── reconciliations.js
│       │   └── settings.js
│       ├── assets/
│       │   ├── hero.png
│       │   ├── react.svg
│       │   └── vite.svg
│       ├── components/
│       │   ├── AiCopilotCard.jsx
│       │   ├── Badge.jsx
│       │   ├── CaseTimeline.jsx
│       │   ├── CommandBarModal.jsx
│       │   ├── DataTable.jsx
│       │   ├── DegradedBanner.jsx
│       │   ├── EmptyState.jsx
│       │   ├── ErrorBox.jsx
│       │   ├── EvidencePanel.jsx
│       │   ├── FileUploadForm.jsx
│       │   ├── Layout.jsx
│       │   ├── MockScenarioToolbar.jsx
│       │   ├── ModelCardModal.jsx
│       │   ├── NoteForm.jsx
│       │   ├── Skeleton.jsx
│       │   ├── Spinner.jsx
│       │   ├── Tabs.jsx
│       │   ├── ThresholdSettingsPanel.jsx
│       │   └── ToastProvider.jsx
│       ├── hooks/
│       │   ├── useAsyncAction.js
│       │   ├── useAuth.js
│       │   ├── useCaseDetail.js
│       │   ├── useCases.js
│       │   ├── useTheme.js
│       │   └── useToast.js
│       ├── mocks/
│       │   ├── mockDb.js
│       │   └── scenarios.js
│       ├── pages/
│       │   ├── AdminUsersPage.jsx
│       │   ├── CaseDetailPage.jsx
│       │   ├── DashboardPage.jsx
│       │   ├── ImportErrorsPage.jsx
│       │   ├── LoginPage.jsx
│       │   ├── ResultsPage.jsx
│       │   ├── ReviewQueuePage.jsx
│       │   ├── UploadPage.jsx
│       │   ├── VendorsPage.jsx
│       │   └── WorklistPage.jsx
│       ├── routes/
│       │   ├── AppRoutes.jsx
│       │   └── ProtectedRoute.jsx
│       └── styles/
│           ├── auraPointer.js
│           └── deltrix-motion.css
├── ml/
│   ├── README.md
│   ├── __init__.py
│   ├── analyze_errors.py
│   ├── analyze_robustness.py
│   ├── assign_matches.py
│   ├── cause_classifier.py
│   ├── check_leakage_v3.py
│   ├── decision_zones.py
│   ├── evaluate_final.py
│   ├── evaluate_matcher.py
│   ├── evaluate_v3.py
│   ├── features.py
│   ├── features_v3.py
│   ├── gemini_copilot.py
│   ├── generate.py
│   ├── generate_v2.py
│   ├── generate_v3.py
│   ├── group_detector.py
│   ├── reference_matcher.py
│   ├── requirements.txt
│   ├── run_v3_pipeline.ps1
│   ├── score_offline.py
│   ├── scoring_service.py
│   ├── split_dataset.py
│   ├── split_dataset_v3.py
│   ├── train_model.py
│   ├── train_v3.py
│   ├── tune_thresholds.py
│   ├── config/
│   │   └── cost_matrix.json
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── test_m17_pipeline.py
│   │   └── test_v3_pipeline.py
│   └── artifacts/
│       ├── m08/
│       │   └── logistic_regression_metadata.json
│       └── v3/
│           ├── benchmarks_v3.json
│           ├── cause-v3-20261210.joblib                  # [QUARANTINE - SUPERSEDED]
│           ├── cause-v3-20261210_metadata.json         # [QUARANTINE - SUPERSEDED]
│           ├── cause-v3-20261213.joblib
│           ├── cause-v3-20261213_metadata.json
│           ├── latest.json
│           ├── scorer-v3-20261210.joblib                 # [QUARANTINE - SUPERSEDED]
│           ├── scorer-v3-20261210_metadata.json        # [QUARANTINE - SUPERSEDED]
│           ├── scorer-v3-20261213.joblib
│           ├── scorer-v3-20261213_metadata.json
│           ├── scorer-v3-hgb-20261213.joblib
│           ├── scorer-v3-hgb-20261213_metadata.json
│           ├── scorer-v3-logreg-20261213.joblib
│           ├── scorer-v3-logreg-20261213_metadata.json
│           ├── scorer-v3-rf-20261213.joblib
│           └── scorer-v3-rf-20261213_metadata.json
└── docs/
    ├── api.md
    ├── data-dictionary.md
    ├── evaluation.md
    ├── evaluation_v3.md
    ├── final-draft.md
    ├── blueprint/
    │   └── R4-V3-handoff.md
    ├── figures/                          # [QUARANTINE - DUPLICATE FIGURES]
    ├── final-report-bundle/
    │   ├── PROJECT_REPORT_MASTER.md
    │   ├── diagrams/
    │   ├── figures/                      # [QUARANTINE - DUPLICATE FIGURES]
    │   ├── qa/
    │   │   └── live_e2e_report.json      # [QUARANTINE - HISTORICAL SNAPSHOT]
    │   └── screenshots/
    └── v3-verified/
        ├── CURRENT_STATE.md
        ├── README.md
        ├── api-reference.md
        ├── database-schema.md
        ├── diagrams/
        ├── figures/                      # [QUARANTINE - DUPLICATE FIGURES]
        └── screenshots/
```
