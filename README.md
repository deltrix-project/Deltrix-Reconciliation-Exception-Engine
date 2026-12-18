# Deltrix v3 — AI-Assisted Reconciliation & Exception Engine

Compare two record sets (**books** vs **supplier**), explain every match, route doubtful pairs to human review, and track every unresolved discrepancy as an auditable exception case.

- **Start Here:** [docs/team-rebuild-pack/README.md](./docs/team-rebuild-pack/README.md) (4-Way Vertical Cross-Stack Ownership plan, `Dec 18, 2026 – Feb 1, 2027`)
- **Single Source of Truth:** [docs/team-rebuild-pack/CONTRACTS.md](./docs/team-rebuild-pack/CONTRACTS.md)
- **Architecture & Demo Guide:** [docs/DELTRIX-BLUEPRINT.md](./docs/DELTRIX-BLUEPRINT.md)
- **Team Rules:** Nobody pushes directly to `main`; work on your vertical branch (`karishma/database`, `neha/backend`, `yugal/frontend`, `anant/ml`); open weekend PRs into `main` with `.github/pull_request_template.md` proof; never commit `.env` secrets (copy `.env.example` to `.env`).
