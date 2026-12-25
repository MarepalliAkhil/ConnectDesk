# Adding a module

A module is one business area: suppliers, tickets, invoices. Copy the shape of `notes`, which has every part. This guide adds a module called `suppliers`.

## 1. The app

```
cd backend
python manage.py startapp suppliers
```

Delete the `admin.py`, `tests.py` and `views.py` it makes. Add `"suppliers"` to `INSTALLED_APPS` in `config/settings.py`, next to `"notes"`.

**`suppliers/models.py`** Start from `OrgModel`:

```python
from django.db import models
from orgs.scoping import OrgModel

class Supplier(OrgModel):
    name = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(OrgModel.Meta):
        ordering = ["name"]
```

`OrgModel` adds the organisation. `Supplier.objects.for_org(user.org)` is the only normal way to query: `Supplier.objects.all()` raises `UnscopedQuery`. `Supplier.everything` skips the check and belongs only in clean-up jobs.

Personal data such as a phone number goes in an encrypted field with a blind index for exact search. See `accounts/models.py` (`Profile.phone`).

**`suppliers/services.py`** Put the rules here: who may change which record, what is audited, who is told. The API, the assistant and the demo data all call these functions, so a rule holds everywhere.

**`suppliers/views.py`** Use `PolicyAPIView` and name the policy action for each method. Copy `get_note()`: a record of another organisation must answer 404.

**`suppliers/urls.py`**, and one line in `config/urls.py`:

```python
path("api/", include("suppliers.urls")),
```

Then:

```
python manage.py makemigrations suppliers
python manage.py migrate
```

## 2. Permissions

In `shared/policy.json`, add the page under `routes` and each action under `actions`:

```json
"/suppliers": { "roles": ["authenticated"] }
```

```json
"suppliers.read": { "roles": ["authenticated"], "description": "Read the suppliers" },
"suppliers.create": { "roles": ["admin", "supervisor", "agent", "sales_rep"], "description": "Add a supplier" }
```

Whatever the file does not mention is refused. `scopes` in the same file say how much a role sees (`in_scope(user, ...)` in `core/policy.py`); `teams.services.only_visible` uses one. Add `"feature": "suppliers"` to each line, and `"suppliers": true` under `features` in `shared/product.json`, if you want an on/off switch.

## 3. Optional parts

Each is one file in the module. The starter finds it by its name; there is nothing to register.

| File | Contains | Gives you |
| --- | --- | --- |
| `dashboard.py` | `widgets(user)` | Tiles and charts on the dashboard |
| `ai_tools.py` | `register(Tool(...))` | Things the assistant can look up or prepare (`docs/AI.md`) |
| `demo_seed.py` | `seed(ctx)`, `count(org)` | Demo data. Use `get_or_create`, so a second run adds nothing |
| `scheduled.py` | `tick(now)`, `nightly(now)` | Work done on every tick (every 5 minutes on the free deployment), or at night |

For notifications, call `notify(...)` from `notifications/services.py` in your service, and add the kind to `TEMPLATES` in `notifications/templates.py`.

## 4. The page

1. `frontend/src/lib/types.ts`: the type of a record.
2. `frontend/src/pages/app/SuppliersPage.tsx`: copy `NotesPage.tsx`.
3. `frontend/src/App.tsx`: a `lazyPage(...)` line, and a line in `APP_PAGES`.
4. `shared/product.json`: a line under `nav`. The icon names are in `src/lib/product.ts`.
5. `frontend/vercel.json`: add `suppliers` to both `:section(...)` lists, or the page answers 404 online. A test checks this.

Use `can(user.role, 'suppliers.create')` to decide whether to show a button. The server decides again.

## 5. Tests

In `backend/tests/test_policy.py`, add every endpoint to `ENDPOINTS`:

```python
E("suppliers.read", "get", "/api/suppliers"),
E("suppliers.create", "post", "/api/suppliers"),
E("suppliers.read", "get", "/api/suppliers/{supplier}"),
```

`{supplier}` is a record's id: create one in the `world` fixture in the same file. Those lines give you a test for every role, allowed and refused, and for the 404 another organisation gets. A test fails while an action has no endpoint listed.

Write the module's own rules in `backend/tests/test_suppliers.py`, as in `test_notes.py`. In `frontend/src/test/desk.ts`, add the answer to `GET /suppliers`; the page is then opened and checked for accessibility with the others.

```
pytest
cd ..\frontend
npm test
```

## Removing the example

Set `"notes": false` under `features` to hide it. To delete it, remove:

- `backend/notes/`, its lines in `INSTALLED_APPS` and `config/urls.py`, and the `note_shared` template
- its lines in `policy.json`, and in `nav` and `features` of `product.json`
- `NotesPage.tsx` and its lines in `App.tsx`, `types.ts`, `schemas.ts` and `vercel.json`
- `tests/test_notes.py`, the notes lines in `test_policy.py`, and the note cases in `ai/evals/`

Several tests of the starter use notes as their example record (organisations, assistant, demo). Do this once your first module can take its place.
