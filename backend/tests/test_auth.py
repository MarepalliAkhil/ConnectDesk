import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import PasswordToken, User
from accounts.tokens import digest
from core.models import AuditLog
from notifications.models import EmailOutbox
from orgs.models import Membership

from .conftest import PASSWORD, ROLES, client_as, sign_in

ACCESS, REFRESH = settings.ACCESS_COOKIE, settings.REFRESH_COOKIE
NEW = "Brand-New-Pass-77"


def login(client, email, password=PASSWORD, **extra):
    return client.post("/api/auth/login", {"email": email, "password": password}, format="json", **extra)


def register(client, **changes):
    data = {
        "full_name": "Asha Verma",
        "organisation": "Verma Traders",
        "email": "Asha@Mailbox.test",
        "password": "Sturdy-Pass-123",
        "accept_terms": True,
        **changes,
    }
    return client.post("/api/auth/register", data, format="json")


def test_registration_creates_an_organisation_and_signs_in_with_httponly_cookies(db):
    client = APIClient()
    response = register(client)
    assert response.status_code == 201
    assert response.data["user"]["role"] == ROLES[0]
    assert response.data["user"]["org"]["name"] == "Verma Traders"
    access, refresh = response.cookies[ACCESS], response.cookies[REFRESH]
    assert access["httponly"] and access["samesite"] == "Lax"
    assert refresh["httponly"] and refresh["path"] == "/api/auth"
    # The page may read this one: it only says someone signed in here, and holds no token.
    hint = response.cookies[settings.SESSION_HINT_COOKIE]
    assert hint.value == "1" and not hint["httponly"] and hint["path"] == "/"
    assert client.get("/api/auth/me").data["user"]["email"] == "asha@mailbox.test"
    user = User.objects.get(email="asha@mailbox.test")
    assert user.check_password("Sturdy-Pass-123") and user.password != "Sturdy-Pass-123"
    assert user.is_platform_admin is False


@pytest.mark.parametrize(
    "change,field",
    [
        ({"password": "password"}, "password"),
        ({"password": "1234567890123"}, "password"),
        ({"email": "taken@test.example"}, "email"),
        ({"email": "TAKEN@test.example"}, "email"),
        ({"email": "me@demo.example"}, "email"),
        ({"accept_terms": False}, "accept_terms"),
        ({"organisation": ""}, "organisation"),
    ],
)
def test_registration_refuses_bad_details(make_user, change, field):
    make_user(email="taken@test.example")
    response = register(APIClient(), **change)
    assert response.status_code == 400 and field in response.data


def test_registration_cannot_choose_a_role_or_become_the_operator(db):
    register(APIClient(), role="viewer", is_platform_admin=True)
    user = User.objects.get(email="asha@mailbox.test")
    assert user.role == ROLES[0] and user.is_platform_admin is False


@pytest.mark.parametrize("role", ROLES)
def test_every_role_signs_in_and_it_is_audited(role, users):
    response = login(APIClient(), users[role].email.upper())
    assert response.status_code == 200 and response.data["user"]["role"] == role
    assert AuditLog.objects.filter(action="auth.login", actor=users[role], org=users[role].org).exists()


def test_sign_in_failures_look_the_same(users):
    client = APIClient()
    users["agent"].is_active = False
    users["agent"].save()
    answers = [
        login(client, users["admin"].email, "wrong-password"),
        login(client, users["agent"].email),
        login(client, "nobody@test.example"),
    ]
    assert {a.status_code for a in answers} == {401}
    assert len({str(a.data) for a in answers}) == 1
    # Failed sign-ins belong to no organisation, so no organisation's log shows them.
    assert set(AuditLog.objects.filter(action="auth.login_failed").values_list("org", flat=True)) == {None}


def test_a_person_with_no_organisation_left_is_signed_out(users):
    client = sign_in(users["agent"])
    Membership.objects.filter(user=users["agent"]).update(is_active=False)
    assert client.get("/api/auth/me").status_code == 401
    assert login(APIClient(), users["agent"].email).status_code == 403


def test_logout_clears_cookies_and_revokes_the_refresh_token(users):
    client = sign_in(users["agent"])
    old = client.cookies[REFRESH].value
    response = client.post("/api/auth/logout")
    assert response.status_code == 204 and response.cookies[ACCESS].value == ""
    assert response.cookies[settings.SESSION_HINT_COOKIE].value == ""
    client.cookies[REFRESH] = old
    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_rotates_and_the_old_token_is_refused(users):
    client = sign_in(users["agent"])
    old = client.cookies[REFRESH].value
    assert client.post("/api/auth/refresh").status_code == 200
    assert client.cookies[REFRESH].value != old
    client.cookies[REFRESH] = old
    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_after_the_account_is_gone(users):
    client = sign_in(users["agent"])
    users["agent"].delete()
    assert client.post("/api/auth/refresh").status_code == 401


def test_a_garbage_cookie_is_anonymous(db):
    client = APIClient()
    client.cookies[ACCESS] = "not-a-jwt"
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_is_enforced_on_every_write(users):
    client = APIClient(enforce_csrf_checks=True)
    assert login(client, users["agent"].email).status_code == 403
    client.get("/api/auth/csrf")
    token = client.cookies[settings.CSRF_COOKIE_NAME].value
    assert login(client, users["agent"].email, HTTP_X_CSRFTOKEN=token).status_code == 200
    body = {"job_title": "Baker"}
    assert client.patch("/api/profile", body, format="json").status_code == 403
    assert client.patch("/api/profile", body, format="json", HTTP_X_CSRFTOKEN=token).status_code == 200


def test_sign_in_is_limited_per_address_and_per_visitor(users):
    client = APIClient()
    email = users["agent"].email
    assert [login(client, email, "wrong").status_code for _ in range(5)] == [401] * 5
    assert login(client, email).status_code == 429  # even the right password waits
    assert [login(client, f"p{i}@test.example", "x").status_code for i in range(5)] == [401] * 4 + [429]


def test_production_hasher_is_argon2():
    import config.settings as production

    assert production.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher")


# ---------------------------------------------------------------- forgotten and changed passwords
def ask_for_link(email) -> str:
    assert APIClient().post("/api/auth/password-reset", {"email": email}).status_code == 202
    return re.search(r"token=(\S+)", EmailOutbox.objects.filter(kind="password_reset")[0].body).group(1)


def confirm(token, password=NEW):
    return APIClient().post("/api/auth/password-reset/confirm", {"token": token, "password": password})


def test_password_reset_works_once_and_signs_out_every_device(users):
    user = users["agent"]
    other_device = sign_in(user)
    token = ask_for_link(user.email.upper())
    assert PasswordToken.objects.get().token_hash == digest(token)  # the link itself is never stored
    assert confirm("wrong").status_code == 400
    assert confirm(token, "short").status_code == 400
    assert confirm(token).status_code == 200
    assert other_device.get("/api/auth/me").status_code == 401
    assert other_device.post("/api/auth/refresh").status_code == 401
    sign_in(user, NEW)
    assert confirm(token, "Another-Pass-88").data["code"] == "used"


def test_password_link_expires_and_a_newer_one_replaces_it(users):
    first = ask_for_link(users["agent"].email)
    second = ask_for_link(users["agent"].email)
    assert confirm(first).data["code"] == "used"
    PasswordToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert confirm(second).data["code"] == "expired"


def test_password_reset_never_says_whether_an_account_exists(users):
    known = APIClient().post("/api/auth/password-reset", {"email": users["agent"].email})
    unknown = APIClient().post("/api/auth/password-reset", {"email": "ghost@test.example"})
    assert known.data == unknown.data and known.status_code == unknown.status_code
    assert EmailOutbox.objects.count() == 1


def test_changing_the_password_keeps_this_device_and_signs_out_the_others(users):
    user = users["agent"]
    here, there = sign_in(user), sign_in(user)
    wrong = here.post("/api/profile/password", {"current_password": "nope", "new_password": NEW})
    assert wrong.status_code == 400 and "current_password" in wrong.data
    done = here.post("/api/profile/password", {"current_password": PASSWORD, "new_password": NEW})
    assert done.status_code == 200
    assert here.get("/api/auth/me").status_code == 200
    assert there.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------- profile
def test_profile_encrypts_the_phone_number_and_can_still_find_it(users):
    from django.db import connection

    from core.crypto import blind_index

    client = client_as(users["agent"])
    response = client.patch("/api/profile", {"phone": "+91 98765 43210", "job_title": "Baker"})
    assert response.data["phone"] == "+91 98765 43210"
    with connection.cursor() as cursor:
        cursor.execute("SELECT phone, phone_bidx FROM accounts_profile WHERE phone_bidx <> ''")
        stored, index = cursor.fetchone()
    assert stored.startswith("v1:") and "98765" not in stored
    assert index == blind_index("+91-98765-43210", "phone")
    assert client.patch("/api/profile", {"phone": "call me"}).status_code == 400
