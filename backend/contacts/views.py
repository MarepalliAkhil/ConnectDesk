from django.db.models import Count
from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response

from accounts.serializers import PHONE_RE
from core.masking import phone_for, sees_numbers
from core.utils import paginate
from core.views import PolicyAPIView

from . import services
from .models import Company, Contact


class ContactSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    company = serializers.UUIDField(required=False, allow_null=True)
    tags = services.TagsField(required=False)
    language = serializers.CharField(max_length=40, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    owner = serializers.UUIDField(required=False, allow_null=True)

    def validate_email(self, value):
        return value.lower()

    def validate_phone(self, value):
        if value and not PHONE_RE.match(value):
            raise serializers.ValidationError("Use digits, spaces, +, - or brackets (7 to 20).")
        return value


class CompanySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    domain = serializers.CharField(max_length=120, required=False, allow_blank=True)
    plan = serializers.CharField(max_length=60, required=False, allow_blank=True)
    size = serializers.IntegerField(min_value=1, max_value=1_000_000, required=False, allow_null=True)


class NoteSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=5000)


class MergeSerializer(serializers.Serializer):
    other = serializers.UUIDField()


def contact_dict(c: Contact, viewer) -> dict:
    """`viewer` decides whether the phone number is shown in full (scope phones.full)."""
    return {
        "id": str(c.pk),
        "name": c.name,
        "email": c.email,
        "phone": phone_for(viewer, c.phone),
        "phone_masked": bool(c.phone) and not sees_numbers(viewer),
        "company": {"id": str(c.company_id), "name": c.company.name} if c.company else None,
        "tags": c.tags,
        "language": c.language,
        "notes": c.notes,
        "owner": {"id": str(c.owner_id), "name": c.owner.full_name} if c.owner else None,
        "created_at": c.created_at.isoformat(),
    }


def company_dict(c: Company) -> dict:
    return {
        "id": str(c.pk),
        "name": c.name,
        "domain": c.domain,
        "plan": c.plan,
        "size": c.size,
    }


def get_contact(request, pk) -> Contact:
    contact = services.contacts(request.user.org).filter(pk=pk).first()
    if contact is None:
        raise Http404
    return contact


class ContactListView(PolicyAPIView):
    policy_actions = {"GET": "contacts.read", "POST": "contacts.create"}

    def get(self, request):
        rows = services.contacts(request.user.org)
        params = request.query_params
        if q := params.get("q", "").strip():
            rows = rows.filter(services.matching(q))
        if tag := params.get("tag", "").strip().lower():
            rows = rows.filter(tags__contains=[tag])
        if company := params.get("company", ""):
            rows = rows.filter(company=serializers.UUIDField().run_validation(company))
        return paginate(self, request, rows, lambda c: contact_dict(c, request.user))

    def post(self, request):
        """The answer names contacts with the same email or phone, so the page can offer to merge."""
        data = ContactSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        contact = services.create_contact(request.user, data.validated_data, request)
        same = [contact_dict(c, request.user) for c in services.duplicates_of(contact)[:5]]
        return Response({**contact_dict(contact, request.user), "duplicates": same}, status=201)


class ContactView(PolicyAPIView):
    policy_actions = {"GET": "contacts.read", "PATCH": "contacts.update"}

    def get(self, request, pk):
        contact = get_contact(request, pk)
        return Response(
            {
                **contact_dict(contact, request.user),
                "timeline": services.timeline(request.user, contact),
                "duplicates": [contact_dict(c, request.user) for c in services.duplicates_of(contact)[:5]],
            }
        )

    def patch(self, request, pk):
        contact = get_contact(request, pk)
        data = ContactSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(
            contact_dict(
                services.update_contact(request.user, contact, data.validated_data, request), request.user
            )
        )


class ContactNoteView(PolicyAPIView):
    policy_action = "contacts.note"

    def post(self, request, pk):
        contact = get_contact(request, pk)
        data = NoteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.add_note(request.user, contact, data.validated_data["body"], request)
        return Response({"timeline": services.timeline(request.user, contact)}, status=201)


class ContactMergeView(PolicyAPIView):
    """POST {"other": id}: the contact in the address stays, the other one goes."""

    policy_action = "contacts.merge"

    def post(self, request, pk):
        contact = get_contact(request, pk)
        data = MergeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        other = get_contact(request, data.validated_data["other"])
        return Response(
            contact_dict(services.merge_contacts(request.user, contact, other, request), request.user)
        )


class DuplicatesView(PolicyAPIView):
    policy_action = "contacts.read"

    def get(self, request):
        groups = services.duplicate_groups(request.user.org)[:50]
        ids = {pk for g in groups for pk in g["ids"]}
        rows = {
            c.pk: contact_dict(c, request.user)
            for c in services.contacts(request.user.org).filter(pk__in=ids)
        }
        return Response(
            {
                "results": [
                    {"same": g["same"], "contacts": [row for pk, row in rows.items() if pk in g["ids"]]}
                    for g in groups
                ]
            }
        )


class CompanyListView(PolicyAPIView):
    policy_actions = {"GET": "contacts.read", "POST": "companies.create"}

    def get(self, request):
        org = request.user.org
        rows = services.companies(org)
        if q := request.query_params.get("q", "").strip():
            rows = rows.filter(name__icontains=q)
        counts = dict(
            services.contacts(org)
            .exclude(company=None)
            .order_by()
            .values_list("company")
            .annotate(n=Count("pk"))
        )

        def row(c):
            return {**company_dict(c), "contacts": counts.get(c.pk, 0)}

        return paginate(self, request, rows, row, max_page_size=200)

    def post(self, request):
        data = CompanySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        company = services.save_company(request.user, None, data.validated_data, request)
        return Response(company_dict(company), status=201)


class CompanyView(PolicyAPIView):
    policy_actions = {"PATCH": "companies.update"}

    def patch(self, request, pk):
        company = services.companies(request.user.org).filter(pk=pk).first()
        if company is None:
            raise Http404
        data = CompanySerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(
            company_dict(services.save_company(request.user, company, data.validated_data, request))
        )
