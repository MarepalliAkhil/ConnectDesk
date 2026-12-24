"""The roles LaunchPad started with, renamed to ConnectDesk's (shared/product.json). Without this, people who
already had an account would keep a role the policy does not know, and be allowed nothing."""

from django.db import migrations

RENAMED = {"owner": "admin", "manager": "supervisor", "member": "agent"}


def rename(apps, schema_editor):
    for model in ("Membership", "Invite"):
        rows = apps.get_model("orgs", model).objects
        for old, new in RENAMED.items():
            rows.filter(role=old).update(role=new)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0001_initial")]
    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]
