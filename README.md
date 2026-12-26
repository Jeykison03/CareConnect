# CareConnect AI

Intelligent post-hospital discharge monitoring. Patients report how they are recovering at home, and their assigned doctor and nurse see what needs attention.

> **University research prototype.** All patient data is synthetic. The software does not diagnose, prescribe or make clinical decisions, and it has not been clinically validated or certified. It is designed with GDPR principles in mind, but no legal compliance assessment has been done.

## Problem and objectives

After discharge, warning signs can go unnoticed until the next appointment. Paper instructions get lost, and staff have no daily picture of recovery at home. CareConnect AI aims to:

1. collect a short daily check-in from each patient;
2. compare it with limits set by that patient's own doctor;
3. show staff the patients who need review first, with the reasons;
4. summarise recent changes in plain language;
5. keep an auditable record of who saw and did what.

## Features

| Role | Main features |
|---|---|
| Patient | Sign-up with email code, recovery path, two-minute check-in wizard, progress charts, medication timeline, appointments, messages, request a call, consent settings |
| Nurse | Review queue, alerts, tasks, contact log, nursing notes, escalation to the doctor |
| Doctor | Everything a nurse can review, plus discharge records, versioned care plans and limits, medication, appointments, closing an episode |
| Administrator | Hospitals, departments, staff, accounts, care-team assignment, settings, statistics, audit log. No access to medical records |

## Technology

React 19, Vite, TypeScript, Tailwind CSS, Recharts, React Router, Axios · FastAPI, SQLAlchemy, Pydantic, Alembic · PostgreSQL · pandas, SciPy · Docker, GitHub Actions, pytest, Vitest.

scikit-learn was considered and left out. Seven days of readings from one patient is too little to train a model honestly, and a score could be mistaken for a validated risk prediction. A robust statistical slope (Theil–Sen) does the job and is easy to explain.

## Run it

You need Docker Desktop and Python 3.

```powershell
python backend/scripts/make_env.py
```
```powershell
docker compose up -d --build --wait
```
```powershell
docker compose exec backend python -m scripts.seed
```

| Address | What it is |
|---|---|
| http://localhost:8080 | The application |
| http://localhost:8025 | Test inbox (Mailpit). Verification codes and invitations arrive here |
| http://localhost:8000/api/docs | Interactive API documentation |

Demo accounts: `admin@`, `doctor@`, `nurse@` and `patient@careconnect.test`. They share the `DEMO_PASSWORD` in your `.env` file.

The database is migrated automatically when the backend starts. `docker compose down` stops everything and keeps the data.

### Develop with live reload

Leave the containers running and start the frontend separately at http://localhost:5173:

```powershell
npm --prefix frontend ci
```
```powershell
npm --prefix frontend run dev
```

After a backend change, run `docker compose up -d --build --wait backend`.

## Environment variables

`.env.example` lists them all. `.env` is ignored by Git and must never be committed.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Signs sessions and codes. At least 32 characters |
| `POSTGRES_PASSWORD` | Local database password |
| `DATABASE_URL` | Leave empty for the local database, or use a Supabase session-pooler address |
| `PUBLIC_URL` | Address used in emailed links. Must be HTTPS for staging and production |
| `SMTP_*`, `MAIL_FROM` | Real email delivery. The default is the local test inbox |
| `AI_PROVIDER` | `demo` (no AI model), `anthropic`, or `openai` for any compatible service |
| `AI_API_KEY`, `AI_MODEL`, `AI_BASE_URL` | Settings for the chosen provider |
| `AI_SEND_FREE_TEXT` | Whether patients' own words may be sent to the provider. Default `false` |
| `DEMO_PASSWORD` | Password of the demo accounts |

### Turn on a real AI model

By default, **demonstration mode** writes summaries from fixed templates using the patient's real entries. The interface labels these "Local templates, no AI model". To use a model, set `AI_PROVIDER` and `AI_API_KEY` in `.env`, then run `docker compose up -d backend`. Only patients who gave AI consent are included. If the model fails or its text does not pass the checks, the local template is used instead.

## Synthetic data

`scripts.seed` creates 150 fictional patients with recovery scenarios: normal, rising pain, temperature changes, missed check-ins, missed medication, swelling, follow-up needed, and completed. Everything is marked `is_synthetic`.

| Command (inside the backend container) | Effect |
|---|---|
| `python -m scripts.seed --patients 100` | Choose the number of patients |
| `python -m scripts.seed --reset` | Replace the data. Refuses if any patient is not marked synthetic |
| `python -m scripts.seed --synthea /tmp/synthea` | Use demographics and encounters from [Synthea](https://synthetichealth.github.io/synthea/) CSV files |

Synthea supplies people and hospital stays. It has no daily home-monitoring data, so the check-ins come from the project's own simulator. To use Synthea, run its JAR with `--exporter.csv.export true -p 190`, then copy `output/csv` into the container with `docker compose cp output/csv backend:/tmp/synthea`.

## Tests

| What | Command |
|---|---|
| Backend: lint, unit and integration tests | `docker compose run --rm --build test` |
| Frontend | `npm --prefix frontend test` |
| Running system, from outside | `python backend/scripts/smoke_test.py` (with `DEMO_PASSWORD` set) |

Backend tests use a real PostgreSQL database that is separate from the demo data. They include proof that doctors and nurses cannot reach unassigned patients.

## Documentation

- [Architecture, security and AI](docs/ARCHITECTURE.md)
- [Database design](docs/DATABASE.md) and [table reference](docs/DATABASE_TABLES.md)
- [API endpoints](docs/API.md)
- [CI/CD, deployment and research demonstration](docs/CI_CD.md)
- [Product backlog, user stories and sprints](docs/AGILE.md)
- [Publishing the code in parts](docs/PUBLISHING.md)

## Known limitations

- The monitoring limits are illustrative and need clinical review before any real use.
- Nobody watches the system around the clock. Patients are told to call emergency services.
- Notifications appear in the app and refresh every 30 seconds. There are no phone push messages or SMS.
- Login rate limits and the hourly missed-check-in scan assume one backend process.
- Real AI providers are implemented and tested with simulated replies. They have not been run with a live key.
- Interface text is English only. No formal accessibility or usability study has been done.
