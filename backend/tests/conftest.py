"""Shared fixtures. `users` has one person per role in shared/product.json, all in organisation `org`;
`stranger` owns another organisation, and must never see or change anything in the first one."""

import copy
import itertools
import socket

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient, APIRequestFactory

from accounts.models import User
from core import product
from core.product import role_keys
from orgs.models import Organisation
from orgs.services import create_organisation, join

PASSWORD = "Correct-Horse-42!"
ROLES = role_keys()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture(autouse=True)
def _clean_slate(monkeypatch):
    """A fresh cache and fake provider, and no test may reach the network (the database still works)."""
    from ai.providers import fake, http

    connect = socket.socket.connect

    def guarded(sock, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost") and not str(host).startswith("/"):
            raise AssertionError(f"Outbound network call to {host} from a test")
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    cache.clear()
    fake.reset()
    http.ATTEMPTS.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _notes_switched_on(monkeypatch):
    """ConnectDesk switches the starter's example module off (shared/product.json). The starter's own tests
    use it as their example record, so it is on for them; test_policy.py checks the product as shipped."""
    config = copy.deepcopy(product.get_product())
    config["features"]["notes"] = True
    monkeypatch.setattr(product, "get_product", lambda: config)


@pytest.fixture
def make_user(db):
    counter = itertools.count()

    def _make(org=None, role=None, *, email=None, name=None, password=PASSWORD) -> User:
        n = next(counter)
        user = User.objects.create_user(
            email=email or f"{role or 'person'}{n}@test.example",
            full_name=name or f"Test {role or 'person'} {n}",
            password=password,
        )
        if org is not None:
            join(org, user, role)
        return user

    return _make


@pytest.fixture
def org(db) -> Organisation:
    return Organisation.objects.create(name="First Org")


@pytest.fixture
def users(org, make_user) -> dict[str, User]:
    return {role: make_user(org, role) for role in ROLES}


@pytest.fixture
def stranger(make_user) -> User:
    user = make_user(name="Other Owner")
    create_organisation("Second Org", user)
    return user


def client_as(user=None) -> APIClient:
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def sign_in(user, password=PASSWORD) -> APIClient:
    """A client signed in the real way (cookies), as a browser is."""
    client = APIClient()
    response = client.post("/api/auth/login", {"email": user.email, "password": password})
    assert response.status_code == 200, response.data
    return client


def fake_request(user):
    """What the services need of a request: who is asking."""
    request = APIRequestFactory().post("/")
    request.user = user
    return request
