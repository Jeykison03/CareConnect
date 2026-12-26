# CI/CD pipeline

**Continuous integration** checks every change automatically. **Continuous deployment** releases a change only after those checks pass.

```mermaid
flowchart LR
  PR[Pull request or push to develop] --> B[Backend CI]
  PR --> F[Frontend CI]
  MAIN[Push to main] --> B2[Backend CI]
  MAIN --> F2[Frontend CI]
  B2 --> T[Full system in a test environment]
  F2 --> T
  T -->|if a server is configured| S[Test server]
```

| Workflow | What it checks |
|---|---|
| `backend-ci.yml` | Code quality (Ruff) · unit tests · integration tests with PostgreSQL · migrations up, down and up · production image · safe and unsafe configuration |
| `frontend-ci.yml` | ESLint · TypeScript · Vitest · production build and image |
| `deploy.yml` | Both workflows above, then builds and starts the whole system, loads 30 synthetic patients, and runs the 15-step smoke test |

**Failed tests stop deployment.** `test-environment` has `needs: [backend, frontend]`, and `server` has `needs: test-environment`. GitHub skips a job when a job it needs has failed.

## The two test environments

1. **Temporary (always runs).** The system starts on GitHub's build machine, is tested, and disappears. It needs no server or secrets.
2. **Server (optional).** A permanent address over HTTPS. The job is skipped until you configure it. It has not been run yet, because no server has been chosen.

### Set up a server

You need a Linux server with Docker, and a domain name that points to it.

1. On the server, create `careconnect/.env` from `.env.example`. Use new secrets and add `DOMAIN=your.domain`.
2. In GitHub, go to *Settings → Secrets and variables → Actions*.
   - Variables: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_DOMAIN`
   - Secrets: `DEPLOY_SSH_KEY` (a key used only for this) and `DEPLOY_KNOWN_HOSTS` (output of `ssh-keyscan your.domain`, compared with the server's real fingerprint)
3. Push to `main`.

`docker-compose.deploy.yml` adds HTTPS certificates through Caddy and closes the database and backend ports. Registration emails go to the server's private Mailpit inbox until you add real `SMTP_*` settings.

In *Settings → Branches*, protect `main`: require a pull request and require the CI jobs to pass.

## Demonstrate it for the research paper

| Step | Evidence to capture |
|---|---|
| 1. Create a branch. In `check_threshold` in `backend/app/services/rules.py`, change `value >= rule.critical_high` to `value > rule.critical_high`, so a reading exactly on the urgent limit is missed | The code difference |
| 2. Open a pull request | The unit-test check turns red. The failing test is `test_threshold_boundaries` |
| 3. Correct the change and push again | All checks green |
| 4. Merge into `main` | The `deploy.yml` graph and the smoke test in the job summary |

Useful measurements, all shown by GitHub Actions: duration of each job, number of runs, share of failed runs, time from failure to fix, and time from merge to a tested system. Report the values from your own runs.

## Run the same checks locally

| Check | Command |
|---|---|
| Backend | `docker compose run --rm --build test` |
| Frontend | `npm --prefix frontend run lint`, `run typecheck`, `test`, `run build` |
| Whole system | `python backend/scripts/smoke_test.py` |
