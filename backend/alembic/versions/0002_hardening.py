"""Append-only audit log, and no access through Supabase's automatic public API."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Only CareConnect's own tables, in case the database is shared with another project.
TABLES = [
    "ai_summaries",
    "alerts",
    "app_settings",
    "appointments",
    "audit_logs",
    "care_plans",
    "check_in_corrections",
    "check_ins",
    "clinical_notes",
    "consent_records",
    "contact_attempts",
    "departments",
    "discharge_records",
    "doctors",
    "email_codes",
    "follow_up_tasks",
    "hospital_admissions",
    "hospitals",
    "invitations",
    "medications",
    "messages",
    "monitoring_episodes",
    "monitoring_rules",
    "notifications",
    "nurses",
    "patient_care_team",
    "patients",
    "refresh_tokens",
    "symptoms",
    "users",
    "vital_signs",
    "alembic_version",
]


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION forbid_audit_change() RETURNS trigger LANGUAGE plpgsql
        SET search_path = '' AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only';
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION forbid_audit_change();
    """)
    # Row-level security with no policies blocks every role except the table owner (our backend).
    # On Supabase this closes the auto-generated REST API for these tables.
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TRIGGER audit_logs_append_only ON audit_logs")
    op.execute("DROP FUNCTION forbid_audit_change()")
