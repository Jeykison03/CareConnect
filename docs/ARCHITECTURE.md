# Architecture

## Overview

```mermaid
flowchart LR
  B[Browser: React app] -->|HTTPS| N[nginx: static files and /api proxy]
  N --> F[FastAPI backend]
  F --> P[(PostgreSQL)]
  F --> M[Email server]
  F -. consented, redacted facts .-> A[AI provider, optional]
```

The browser never talks to the database or the AI provider directly. Every rule about who may see what is enforced in the backend.

## Backend layout

| Folder | Responsibility |
|---|---|
| `app/api` | HTTP routes: check permission, call a service, return data |
| `app/services` | The actual work: rules, alerts, trends, AI, notifications, audit |
| `app/models` | Database tables |
| `app/core` | Settings, security, database session, access checks, errors |
| `alembic/versions` | Database migrations |

## Frontend layout

| Folder | Responsibility |
|---|---|
| `src/lib` | API client, session, types, formatting |
| `src/components` | Design system, charts, navigation, the two recovery illustrations |
| `src/pages` | Pages for `auth`, `patient`, `clinical` and `admin`. Each role downloads only its own |

## What happens after a check-in

```mermaid
sequenceDiagram
  participant P as Patient
  participant API
  participant R as Rules engine
  participant AI as Summary writer
  participant S as Nurse and doctor
  P->>API: Submit check-in
  API->>API: Validate and save
  API->>R: Compare with the doctor's limits and earlier readings
  R-->>API: Findings with severity
  API->>S: One alert listing all findings
  API->>AI: Structured facts
  AI-->>API: Summary, checked before saving
  API-->>P: Confirmation, or urgent instructions
```

**Fixed rules decide alerts. AI never does.** The rules engine (`services/rules.py`) is plain code with no database or network access, so its behaviour can be tested exhaustively and explained line by line.

Alerts move from open to acknowledged, escalated and resolved. Once a nurse escalates an alert, only a doctor can resolve it. A doctor cannot close a monitoring episode while alerts are open.

## AI features

| Feature | How it works |
|---|---|
| Trend analysis | A Theil–Sen slope over seven days. One mistyped value cannot create a trend. If the latest reading contradicts the slope, it is reported as "varying" |
| Recovery summary | Written by the chosen AI model or by local templates, from structured facts only |
| Message analysis | Urgent phrases are found by fixed rules first. The message is then categorised and summarised |

Safeguards on AI text:

1. Names, emails, phone numbers and record numbers are removed before anything is sent.
2. Nothing is sent without the patient's AI consent. Patients' own words also need `AI_SEND_FREE_TEXT=true`.
3. The reply is rejected if it contains clinical advice, a number that is not in the data, or a symptom the patient did not report.
4. A rejected or failed reply is replaced by the local template, and the record says so.
5. Each summary shows its source, and staff can mark it as reviewed.

These checks lower the risk of wrong text. They cannot remove it, which is why the interface asks staff to check the record.

## Security

| Topic | Approach |
|---|---|
| Passwords | Argon2 hashing, minimum strength, lockout after repeated failures |
| Session | 15-minute access token kept in memory. Rotating refresh token in an HttpOnly, SameSite cookie. Reuse of an old token ends the session |
| Email verification | Six-digit code, stored hashed, valid 15 minutes, five attempts |
| Staff accounts | Created by an administrator, activated through a single-use emailed link |
| Patient access | Role check **and** an active row in `patient_care_team`, on every request |
| Unassigned patients | The answer is "not found", so staff cannot learn that the record exists |
| Administrators | Refused on all clinical routes |
| Corrections | A patient's correction keeps the original value, the new value and the reason |
| Audit log | Records views, changes and refusals. A database trigger blocks editing and deleting |
| Supabase | Row-level security is on with no policies, so Supabase's public Data API returns nothing |
| Logs | No medical data, passwords or tokens |
| Browser | Content Security Policy, no framing, no third-party scripts or fonts |

## Design choices

- **Direction:** calm, warm and editorial, avoiding the usual cold hospital blue. The recovery path is the signature: an illustration at sign-in, and the patient's own days on their home page.
- **Patients** get large targets, one question at a time, and a phone tab bar.
- **Staff** get a dense list sorted by urgency, with the reasons beside each alert.
- **Status** always uses an icon and words as well as colour. The chart colours were checked for colour-blind separation. Charts have a table view, and animation respects the reduced-motion setting.
