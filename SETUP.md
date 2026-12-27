# Deltrix team starter

Ready: database tables (V1 to V5), ML service, Docker files.
To build: backend and frontend. They are empty but they run.

## First time

Install Git, Docker Desktop, JDK 17 and Node.js 22.12 or newer. In Docker Desktop, turn on Settings > General > Start Docker Desktop when you sign in.

```powershell
git clone <repo-url> deltrix
cd deltrix
git switch -c <your-branch>
Copy-Item .env.example .env
docker compose up -d --build --wait
```

The first build downloads a lot and needs internet.

| Part | Address |
|---|---|
| Frontend | http://localhost:5173 |
| Backend | http://localhost:8080/actuator/health |
| ML | http://localhost:8000/health |
| Database | localhost:3307 |

The containers start again with Docker Desktop, unless you stopped them with `docker compose down`.

## After you change code

```powershell
docker compose up -d --build --wait
```

If it fails: `docker compose logs backend` (or `frontend`).

## Rules

- Do not edit `ml/` or the files in `db/migration`. A new table change is a new `V6` file; ask Anant first.
- Add your files by name. Do not use `git add .`
- Never commit `.env`.
- Weekly: push your branch and open a pull request. After the merge run `git fetch origin` then `git merge origin/main`.
- `docker compose down -v` erases your database.
