"""Leads from a CSV: map the columns, look at the result, then import. Looking changes nothing."""

import re
from datetime import date
from zoneinfo import available_timezones

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from rest_framework.exceptions import ValidationError

from accounts.serializers import PHONE_RE
from calls.csvfile import find_column, read_csv
from contacts.models import Contact, email_index, phone_index
from core.audit import audit
from teams.services import desk_settings

from .models import Lead
from .services import add_leads, get_rep, tags_of

FIELDS = {
    "name": ("name", "full name", "lead", "lead name", "contact"),
    "phone": ("phone", "mobile", "number", "phone number", "mobile number", "telephone"),
    "email": ("email", "e-mail", "email address", "mail"),
    "company": ("company", "organisation", "organization", "business"),
    "source": ("source", "lead source"),
    "consent_source": ("consent", "consent source", "permission"),
    "consent_at": ("consent date",),
    "time_zone": ("time zone", "timezone"),
    "tags": ("tags", "tag", "labels"),
    "notes": ("notes", "note", "comment", "remarks"),
}
LENGTHS = {"name": 160, "company": 160, "source": 80, "consent_source": 160, "notes": 5000}


def guess(columns: list[str]) -> dict[str, int]:
    found = {field: find_column(columns, names) for field, names in FIELDS.items()}
    return {field: at for field, at in found.items() if at is not None}


def _check_mapping(mapping, columns) -> dict[str, int]:
    if not isinstance(mapping, dict) or set(mapping) - set(FIELDS):
        raise ValidationError({"mapping": "Unknown field."})
    out = {}
    for field, at in mapping.items():
        if at is None or at == "":
            continue
        if not isinstance(at, int) or isinstance(at, bool) or not 0 <= at < len(columns):
            raise ValidationError({"mapping": f"Choose a column for {field}."})
        out[field] = at
    if "name" not in out or not {"phone", "email"} & set(out):
        raise ValidationError({"mapping": "Map the name, and the phone or the email."})
    return out


def _read_row(cells: list[str], mapping: dict, defaults: dict) -> tuple[dict, str]:
    """(values, problem)."""
    values = {f: cells[at] for f, at in mapping.items()}
    values = {f: v[: LENGTHS.get(f, 254)] for f, v in values.items()}
    for field, default in defaults.items():
        values[field] = values.get(field) or default
    if not values.get("name"):
        return values, "The name is empty."
    phone, email = values.get("phone", ""), values.get("email", "").lower()
    if not phone and not email:
        return values, "No phone number and no email address."
    if phone and (not PHONE_RE.match(phone) or len(re.sub(r"\D", "", phone)) < 7):
        return values, "The phone number is not valid."
    if email:
        try:
            validate_email(email)
        except DjangoValidationError:
            return values, "The email address is not valid."
    values["email"] = email
    if values["time_zone"] not in available_timezones():
        return values, "Unknown time zone. Write it like Asia/Kolkata."
    if values.get("consent_at"):
        try:
            values["consent_at"] = date.fromisoformat(values["consent_at"])
        except ValueError:
            return values, "Write the consent date as YYYY-MM-DD."
    else:
        values["consent_at"] = None
    values["tags"] = tags_of(values.get("tags", ""))
    return values, ""


@transaction.atomic
def import_leads(
    user,
    content: str,
    *,
    mapping=None,
    commit: bool = False,
    defaults=None,
    owner=None,
    campaign=None,
    request=None,
) -> dict:
    """Without `mapping` it is guessed from the header. Rows with a problem and duplicates are reported and
    left out; the others are imported, all or none."""
    org = user.org
    columns, rows = read_csv(content)
    mapping = _check_mapping(mapping, columns) if mapping is not None else guess(columns)
    report = {
        "columns": columns,
        "mapping": mapping,
        "sample": [cells for _, cells in rows[:5]],
        "total": len(rows),
        "ready": 0,
        "duplicates": [],
        "errors": [],
        "imported": 0,
    }
    if "name" not in mapping or not {"phone", "email"} & set(mapping):
        return report  # the header said too little: the person maps the columns
    defaults = {"source": "CSV import", "consent_source": "", "time_zone": desk_settings(org).time_zone} | {
        k: v for k, v in (defaults or {}).items() if v
    }
    owner = get_rep(org, owner) if owner else None
    known = {
        "lead": _indexes(Lead.objects.for_org(org)),
        "contact": _indexes(Contact.objects.for_org(org)),
    }
    in_file: set[str] = set()
    ready = []
    for line, cells in rows:
        values, problem = _read_row(cells, mapping, defaults)
        if problem:
            report["errors"].append({"row": line, "name": values.get("name", ""), "message": problem})
            continue
        keys = {phone_index(values.get("phone", "")), email_index(values["email"])} - {""}
        where = next((w for w in known if keys & known[w]), "file" if keys & in_file else "")
        if where:
            text = {
                "lead": "Already a lead.",
                "contact": "Already a contact.",
                "file": "Twice in this file.",
            }[where]
            report["duplicates"].append({"row": line, "name": values["name"], "message": text})
            continue
        in_file |= keys
        ready.append(Lead(org=org, owner=owner, **values))
    report["ready"] = len(ready)
    if commit and ready:
        from deskai.coaching import rescore

        for lead in ready:
            lead.save()
            rescore(lead)
        if campaign:
            add_leads(campaign, ready)
        report["imported"] = len(ready)
        audit(
            request,
            "leads.imported",
            actor=user,
            org=org,
            imported=len(ready),
            left_out=len(rows) - len(ready),
        )
    return report


def _indexes(rows) -> set[str]:
    out: set[str] = set()
    for pair in rows.values_list("phone_bidx", "email_bidx"):
        out.update(pair)
    return out - {""}
