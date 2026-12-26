# Agile planning

This is the plan for the project: backlog, sprints and acceptance criteria. "Verified by" names the automated test files that cover each sprint's goals. Record real dates and outcomes in your project board as you work.

## Product backlog

| ID | User story | Priority | Sprint |
|---|---|---|---|
| US-01 | As a patient, I want to confirm my email and sign in, so that only I can use my account | Must | 1 |
| US-02 | As a hospital, I want staff to see only their assigned patients, so that records stay private | Must | 1 |
| US-03 | As an administrator, I want to manage hospitals, staff and accounts | Must | 2 |
| US-04 | As a user, I want a start page for my role, so that I see what matters first | Must | 2 |
| US-05 | As a doctor, I want to register a patient and send an invitation | Must | 3 |
| US-06 | As a doctor, I want to record a discharge with diagnosis, instructions and medication | Must | 3 |
| US-07 | As a doctor, I want to set measurements and limits for each patient | Must | 4 |
| US-08 | As a patient, I want a short daily check-in | Must | 4 |
| US-09 | As a patient, I want to correct a mistake without hiding the original | Should | 4 |
| US-10 | As a nurse, I want an alert with reasons when a check-in needs review | Must | 5 |
| US-11 | As a doctor, I want a short summary and trends | Should | 5 |
| US-12 | As a patient, I want clear emergency instructions when I report urgent symptoms | Must | 5 |
| US-13 | As a nurse, I want to log contact, create tasks and escalate | Must | 6 |
| US-14 | As a doctor, I want to review, schedule a visit and close an episode | Must | 6 |
| US-15 | As a care team, we want messages to be sorted by topic and urgency | Should | 6 |
| US-16 | As an auditor, I want to see who opened or changed a record | Must | 7 |
| US-17 | As a researcher, I want realistic synthetic patients | Must | 7 |
| US-18 | As a developer, I want every change tested before it is deployed | Must | 8 |

## Sprints

| Sprint | Goal | Main tasks | Acceptance criteria | Verified by |
|---|---|---|---|---|
| 1 | Architecture, database, authentication | Compose file, models, migrations, sessions, email codes | A wrong or expired code is refused. Unassigned staff get "not found" | `test_auth.py`, `test_permissions.py`, `auth.test.tsx` |
| 2 | Roles and dashboards | Admin API, design system, navigation, four start pages | Administrators cannot open clinical data | `test_permissions.py`, `staff.test.tsx` |
| 3 | Registration and discharge | Invitations, admissions, discharge form | An invitation works once. A discharge starts monitoring | `test_workflows.py` |
| 4 | Care plans and check-ins | Versioned plans, limits, wizard, charts | Impossible values are refused. Old plan versions stay visible | `test_workflows.py`, `patient.test.tsx`, `charts.test.ts` |
| 5 | Analysis and alerts | Rules engine, trends, summaries, output checks | Rules work without AI. Invented symptoms or numbers are rejected | `test_rules.py`, `test_workflows.py` |
| 6 | Follow-up | Tasks, contact log, escalation, messages, closing | Only a doctor can resolve an escalated alert | `test_workflows.py`, `staff.test.tsx` |
| 7 | Security, data and fixes | Audit trigger, row-level security, seed script | Audit rows cannot be changed. Seed data is marked synthetic | `test_permissions.py`, `test_seed.py` |
| 8 | CI/CD, deployment, documentation | Three workflows, smoke test, HTTPS setup, docs | A failed test blocks deployment | `deploy.yml`, `smoke_test.py` |

## Definition of done

1. Acceptance criteria are met and covered by a test, including a case that must fail.
2. Lint, type checks and all tests pass.
3. Permissions are checked in the backend.
4. The page works on a phone and with a keyboard.
5. Documentation is updated.
