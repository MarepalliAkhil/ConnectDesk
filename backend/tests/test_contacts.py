"""Contacts: encryption, search by exact address or number, duplicates, merging and the timeline."""

import pytest
from django.db import connection

from contacts import services
from contacts.models import Contact
from inbox import services as inbox
from tickets.models import Ticket

from .conftest import client_as
from .desk import email_from, put_in, team, ticket_for


def add(client, **values):
    response = client.post("/api/contacts", {"name": "Mina Das", **values}, format="json")
    assert response.status_code == 201, response.data
    return response.data


def test_email_and_phone_are_not_stored_in_clear_text(users):
    row = add(client_as(users["agent"]), email="mina@mailbox.in", phone="+91 98765 43210")
    with connection.cursor() as cursor:
        cursor.execute("select * from contacts_contact where id = %s", [row["id"]])
        stored = str(cursor.fetchone())
    assert "mina@" not in stored and "43210" not in stored
    assert row["email"] == "mina@mailbox.in" and row["phone"] == "+91 98765 43210"


@pytest.mark.parametrize("q", ["mina", "MINA@mailbox.in", "98765 43210", "098765-43210", "traders"])
def test_search(users, q):
    client = client_as(users["viewer"])
    company = services.save_company(users["admin"], None, {"name": "Das Traders"})
    values = {"email": "mina@mailbox.in", "phone": "+91 98765 43210", "company": str(company.pk)}
    add(client_as(users["agent"]), **values)
    add(client_as(users["agent"]), name="Somebody Else", email="else@mailbox.in")
    assert [c["name"] for c in client.get("/api/contacts", {"q": q}).data["results"]] == ["Mina Das"]


def test_part_of_an_address_finds_nobody(users):
    add(client_as(users["agent"]), email="mina@mailbox.in")
    assert client_as(users["agent"]).get("/api/contacts?q=@mailbox.in").data["count"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"email": "nonsense"},
        {"phone": "call me"},
        {"email": "a@b.in", "company": "00000000-0000-4000-8000-000000000000"},
        {"email": "a@b.in", "tags": ["x" * 31]},
    ],
)
def test_bad_contacts_are_refused(users, bad):
    response = client_as(users["agent"]).post("/api/contacts", {"name": "X Y", **bad}, format="json")
    assert response.status_code == 400


def test_links_to_another_organisation_are_refused(users, stranger):
    company = services.save_company(stranger, None, {"name": "Theirs"})
    client = client_as(users["agent"])
    for link in ({"company": str(company.pk)}, {"owner": str(stranger.pk)}):
        body = {"name": "X Y", "email": "a@b.in", **link}
        assert client.post("/api/contacts", body, format="json").status_code == 400


def test_duplicates_are_found_by_email_or_phone(users, stranger):
    client = client_as(users["agent"])
    first = add(client, email="mina@mailbox.in", phone="9876543210")
    assert first["duplicates"] == []
    second = add(client, name="M. Das", email="other@mailbox.in", phone="+91-98765-43210")
    assert [d["id"] for d in second["duplicates"]] == [first["id"]]
    third = add(client, name="Mina", email="MINA@mailbox.in")
    groups = client.get("/api/contacts/duplicates").data["results"]
    assert {(tuple(g["same"]), frozenset(c["id"] for c in g["contacts"])) for g in groups} == {
        (("phone",), frozenset({first["id"], second["id"]})),
        (("email",), frozenset({first["id"], third["id"]})),
    }
    assert client_as(stranger).get("/api/contacts/duplicates").data["results"] == []


def test_merging_moves_everything_and_fills_the_blanks(users, org):
    put_in(team(org), users["agent"])
    old = ticket_for(org, "mina@mailbox.in").contact
    services.update_contact(users["agent"], old, {"tags": ["vip"], "language": "Hindi", "notes": "Old"})
    services.add_note(users["agent"], old, "Called twice")
    keep = services.create_contact(
        users["agent"], {"name": "Mina Das", "phone": "9876543210", "tags": ["new"]}
    )
    url, body = f"/api/contacts/{keep.pk}/merge", {"other": str(old.pk)}
    assert client_as(users["agent"]).post(url, body, format="json").status_code == 403
    merged = client_as(users["supervisor"]).post(url, body, format="json")
    assert merged.status_code == 200
    assert merged.data["email"] == "mina@mailbox.in" and merged.data["phone"] == "9876543210"
    assert merged.data["tags"] == ["new", "vip"] and merged.data["language"] == "Hindi"
    assert Contact.objects.for_org(org).count() == 1
    assert Ticket.objects.for_org(org).get().contact_id == keep.pk
    kinds = {
        row["kind"] for row in client_as(users["agent"]).get(f"/api/contacts/{keep.pk}").data["timeline"]
    }
    assert kinds == {"conversation", "ticket", "note"}
    # The merged address leads to the contact that stayed.
    assert services.contact_for(org, email="mina@mailbox.in").pk == keep.pk


def test_merging_with_itself_or_a_stranger_is_refused(users, stranger):
    client = client_as(users["admin"])
    mine = add(client, email="mina@mailbox.in")
    theirs = add(client_as(stranger), email="mina@mailbox.in")
    url = f"/api/contacts/{mine['id']}/merge"
    assert client.post(url, {"other": mine["id"]}, format="json").status_code == 400
    assert client.post(url, {"other": theirs["id"]}, format="json").status_code == 404


def test_the_timeline_shows_an_agent_only_their_teams(users, org):
    put_in(team(org), users["agent"])
    put_in(team(org, "Sales"), users["sales_rep"])
    contact = email_from(org).contact
    ticket_for(org, team_name="Sales")
    inbox.log_call(users["agent"], contact, {"direction": "incoming", "outcome": "answered", "notes": "Hi"})
    seen = {}
    for role in ("agent", "sales_rep", "viewer"):
        rows = client_as(users[role]).get(f"/api/contacts/{contact.pk}").data["timeline"]
        seen[role] = sorted(r["kind"] for r in rows)
    assert seen["agent"] == ["call", "conversation"]
    assert seen["sales_rep"] == ["conversation", "ticket"]
    assert seen["viewer"] == ["call", "conversation", "conversation", "ticket"]


def test_a_company_keeps_only_its_domain(users):
    client = client_as(users["sales_rep"])
    made = client.post(
        "/api/companies", {"name": "Das", "domain": "https://www.Das.example/shop"}, format="json"
    )
    assert made.data["domain"] == "das.example"
    changed = client.patch(f"/api/companies/{made.data['id']}", {"plan": "Gold"}, format="json")
    assert changed.data["plan"] == "Gold" and changed.data["domain"] == "das.example"
