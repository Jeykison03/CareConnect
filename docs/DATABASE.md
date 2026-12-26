# Database design

PostgreSQL, 31 tables, managed by Alembic migrations. Every column is listed in [DATABASE_TABLES.md](DATABASE_TABLES.md).

## People and access

```mermaid
erDiagram
  users ||--o| doctors : "is a"
  users ||--o| nurses : "is a"
  users ||--o| patients : "is a"
  hospitals ||--o{ departments : has
  hospitals ||--o{ doctors : employs
  hospitals ||--o{ nurses : employs
  hospitals |o--o{ patients : treats
  patients ||--o{ patient_care_team : "is cared for by"
  users ||--o{ patient_care_team : "belongs to"
  patients ||--o{ consent_records : gives
  patients |o--o{ audit_logs : "is subject of"
```

## Care and monitoring

```mermaid
erDiagram
  patients ||--o{ hospital_admissions : has
  hospital_admissions ||--o| discharge_records : "ends with"
  discharge_records ||--o| monitoring_episodes : starts
  monitoring_episodes ||--o{ care_plans : "has versions of"
  care_plans ||--o{ monitoring_rules : defines
  monitoring_episodes ||--o{ medications : includes
  monitoring_episodes ||--o{ check_ins : collects
  check_ins ||--o{ vital_signs : contains
  check_ins ||--o{ symptoms : reports
  check_ins ||--o{ check_in_corrections : "corrected by"
  check_ins |o--o{ ai_summaries : "summarised in"
  check_ins |o--o{ alerts : raises
  messages |o--o{ alerts : raises
  alerts |o--o{ follow_up_tasks : "leads to"
  alerts |o--o{ contact_attempts : "leads to"
```

## Why it is built this way

- **The 21 requested tables all exist.** The other ten support them: `monitoring_episodes`, `monitoring_rules`, `check_in_corrections`, `clinical_notes`, `contact_attempts`, `notifications`, `app_settings`, `refresh_tokens`, `email_codes` and `invitations`.
- **Access is data.** A doctor or nurse can open a record only while a `patient_care_team` row has no end date. Ending it removes access at once and keeps the history.
- **Care plans are never overwritten.** An update adds a version with its author and reason.
- **Vital signs are one row per measurement**, so a doctor can request any combination without empty columns.
- **`audit_logs` only accepts new rows.** A trigger rejects changes and deletions.

## Migrations

| Task | Command (inside the backend container) |
|---|---|
| Apply all | `alembic upgrade head` (also runs at start-up) |
| Check that models and database match | `alembic check` |
| Create a new migration | `alembic revision --autogenerate -m "what changes"` |

## Using Supabase

Supabase is a hosted PostgreSQL, so no code changes are needed. Create a new, separate project, put its **session pooler** address in `DATABASE_URL`, and start the backend. The migrations then create the tables above. Do not point it at a project that already holds other tables.
