# Publishing the code in parts

The files depend on each other, so half of the backend or frontend would fail its own checks. These five parts each pass on their own.

| Part | Add these files | Runs on GitHub |
|---|---|---|
| 1. Backend | `.gitignore`, `.gitattributes`, `.env.example`, `docker-compose.yml`, `.github/workflows/backend-ci.yml`, and `backend/` except the files in part 3 | Backend CI |
| 2. Frontend | `frontend/`, `.github/workflows/frontend-ci.yml` | Backend and frontend CI |
| 3. Synthetic data | `backend/scripts/seed.py`, `backend/tests/test_seed.py`, `backend/scripts/smoke_test.py` | Backend and frontend CI |
| 4. Deployment | `docker-compose.deploy.yml`, `.github/workflows/deploy.yml` | The full pipeline |
| 5. Documentation | `README.md`, `docs/`, `backend/scripts/export_docs.py` | The full pipeline |

For each part, create a branch, commit the files, push, and open a pull request into `main`. The checks run on the pull request. Before each commit, run `git status` and make sure `.env` is not listed.

Commit dates show when the code was published. [AGILE.md](AGILE.md) describes the planned sprints and the tests that cover them.
