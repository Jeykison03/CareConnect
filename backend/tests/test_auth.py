from datetime import timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.core import email
from app.core.clock import now
from app.models import AuditLog, EmailCode, Invitation, RefreshToken, User
from tests.conftest import PASSWORD, Api, code_from_email, ok, token_from_email

pytestmark = pytest.mark.integration
NEW = {
    "email": "New.Person@Example.com",
    "full_name": "New Person",
    "password": PASSWORD,
    "date_of_birth": "1980-05-01",
    "accept_data_processing": True,
}


def allow_resend(db):
    db.execute(update(EmailCode).values(created_at=now() - timedelta(minutes=2)))
    db.commit()


def test_registration_requires_email_verification(anon):
    ok(anon.post("/auth/register", json=NEW), 202)
    blocked = anon.post("/auth/login", json={"email": NEW["email"], "password": PASSWORD})
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "email_not_verified"
    session = ok(anon.post("/auth/verify-email", json={"email": NEW["email"], "code": code_from_email()}))
    assert session["user"]["role"] == "patient" and session["user"]["email"] == "new.person@example.com"
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    dashboard = ok(anon.get("/patients/me/dashboard", headers=headers))
    assert dashboard["episode"] is None and dashboard["team"] == []


def test_code_works_once_and_locks_after_five_wrong_tries(anon, db):
    ok(anon.post("/auth/register", json=NEW), 202)
    code = code_from_email()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert anon.post("/auth/verify-email", json={"email": NEW["email"], "code": wrong}).status_code == 400
    assert anon.post("/auth/verify-email", json={"email": NEW["email"], "code": code}).status_code == 400
    allow_resend(db)
    ok(anon.post("/auth/resend-code", json={"email": NEW["email"]}), 202)
    fresh = {"email": NEW["email"], "code": code_from_email()}
    ok(anon.post("/auth/verify-email", json=fresh))
    assert anon.post("/auth/verify-email", json=fresh).status_code == 400


def test_expired_code_is_refused(anon, db):
    ok(anon.post("/auth/register", json=NEW), 202)
    db.execute(update(EmailCode).values(expires_at=now() - timedelta(seconds=1)))
    db.commit()
    assert anon.post("/auth/verify-email", json={"email": NEW["email"], "code": code_from_email()}).status_code == 400


def test_registration_does_not_reveal_existing_accounts(anon):
    first = anon.post("/auth/register", json=NEW)
    second = anon.post("/auth/register", json=NEW | {"email": "doctor@example.com"})
    assert (first.status_code, first.json()) == (second.status_code, second.json())
    assert len(email.outbox) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"password": "short1"},
        {"password": "onlyletters"},
        {"password": "1111111111"},
        {"email": "nope"},
        {"date_of_birth": "2999-01-01"},
        {"role": "admin"},
    ],
)
def test_invalid_registration(anon, change):
    result = anon.post("/auth/register", json=NEW | change)
    assert result.status_code == 422
    assert str(change.get("password", "never")) not in result.text, "errors must not echo passwords"


def test_registration_needs_consent(anon):
    assert anon.post("/auth/register", json=NEW | {"accept_data_processing": False}).status_code == 400


def test_login_failure_messages_match_and_account_locks(anon):
    unknown = anon.post("/auth/login", json={"email": "ghost@example.com", "password": "x"})
    wrong = [anon.post("/auth/login", json={"email": "nurse@example.com", "password": "x"}) for _ in range(5)]
    assert unknown.status_code == 401 and unknown.json() == wrong[0].json()
    assert anon.post("/auth/login", json={"email": "nurse@example.com", "password": PASSWORD}).status_code == 401


def test_protected_routes_need_a_valid_token(anon):
    assert anon.get("/patients").status_code == 401
    assert anon.get("/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_refresh_rotates_and_reuse_cancels_the_session(as_user, db):
    browser = as_user("doctor")
    stolen = browser.client.cookies["careconnect_refresh"]
    ok(browser.post("/auth/refresh"))
    assert browser.client.cookies["careconnect_refresh"] != stolen
    db.execute(
        update(RefreshToken).where(RefreshToken.revoked_at.is_not(None)).values(revoked_at=now() - timedelta(minutes=5))
    )
    db.commit()
    thief = Api()
    thief.client.cookies.set("careconnect_refresh", stolen)
    assert thief.post("/auth/refresh").status_code == 401
    assert browser.post("/auth/refresh").status_code == 401


def test_logout_ends_the_session(as_user):
    browser = as_user("doctor")
    token = browser.client.cookies["careconnect_refresh"]
    ok(browser.post("/auth/logout"), 204)
    again = Api()
    again.client.cookies.set("careconnect_refresh", token)
    assert again.post("/auth/refresh").status_code == 401


def test_password_reset_signs_out_other_devices(anon, as_user):
    old = as_user("doctor")
    ok(anon.post("/auth/forgot-password", json={"email": "doctor@example.com"}), 202)
    ok(
        anon.post(
            "/auth/reset-password",
            json={"email": "doctor@example.com", "code": code_from_email(), "password": "brand-new-pass-7"},
        )
    )
    assert old.get("/auth/me").status_code == 401
    assert anon.post("/auth/login", json={"email": "doctor@example.com", "password": PASSWORD}).status_code == 401
    ok(anon.post("/auth/login", json={"email": "doctor@example.com", "password": "brand-new-pass-7"}))


def test_forgot_password_is_silent_for_unknown_addresses(anon):
    ok(anon.post("/auth/forgot-password", json={"email": "ghost@example.com"}), 202)
    assert email.outbox == []


def test_invitation_activates_once(anon, as_user, world):
    admin = as_user("admin")
    ok(
        admin.post(
            "/patients",
            json={
                "email": "invited@example.com",
                "full_name": "Invited Person",
                "date_of_birth": "1970-01-01",
                "sex": "female",
                "hospital_id": str(world.hospital.id),
                "doctor_id": str(world.doctor.id),
            },
        ),
        201,
    )
    body = {"token": token_from_email(), "password": PASSWORD}
    assert ok(anon.post("/auth/invitation", json={"token": body["token"]}))["full_name"] == "Invited Person"
    assert anon.post("/auth/activate", json=body).status_code == 400, "patients must consent first"
    ok(anon.post("/auth/activate", json=body | {"accept_data_processing": True}))
    assert anon.post("/auth/activate", json=body | {"accept_data_processing": True}).status_code == 400


def test_expired_invitation(anon, as_user, world, db):
    ok(
        as_user("admin").post(
            "/nurses",
            json={"email": "n3@example.com", "full_name": "Nurse Three", "hospital_id": str(world.hospital.id)},
        ),
        201,
    )
    db.execute(update(Invitation).values(expires_at=now() - timedelta(seconds=1)))
    db.commit()
    assert anon.post("/auth/activate", json={"token": token_from_email(), "password": PASSWORD}).status_code == 400


def test_secrets_are_stored_hashed(anon, db):
    ok(anon.post("/auth/register", json=NEW), 202)
    user = db.scalar(select(User).where(User.email == "new.person@example.com"))
    assert user.password_hash.startswith("$argon2id$")
    assert db.scalar(select(EmailCode.code_hash)) != code_from_email()


def test_audit_log_cannot_be_changed(as_user, db):
    as_user("doctor")
    assert db.scalar(select(AuditLog).where(AuditLog.action == "login"))
    for statement in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(statement))
        db.rollback()


def test_row_level_security_is_on_for_every_table(world, db):
    open_tables = db.scalars(
        text(
            "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE nspname = 'public' AND relkind = 'r' AND NOT relrowsecurity"
        )
    ).all()
    assert open_tables == []
