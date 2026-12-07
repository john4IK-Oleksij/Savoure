from typing import Any

from django.db import migrations


def migrate_users_to_profiles(apps: Any, schema_editor: Any) -> None:
    User = apps.get_model("auth", "User")
    Group = apps.get_model("auth", "Group")
    UserProfile = apps.get_model("core", "UserProfile")

    for user in User.objects.all():
        group_names = set(user.groups.values_list("name", flat=True))
        if user.is_superuser:
            role = "superadmin"
            should_be_staff = True
        elif "Manager" in group_names:
            role = "manager"
            should_be_staff = False
        elif "Chef" in group_names:
            role = "chef"
            should_be_staff = False
        else:
            role = "guest"
            should_be_staff = False

        UserProfile.objects.update_or_create(
            user=user,
            defaults={"role": role},
        )
        if user.is_staff != should_be_staff:
            user.is_staff = should_be_staff
            user.save(update_fields=["is_staff"])

    Group.objects.filter(name__in=["Chef", "Manager"]).delete()


def reverse_migrate_users(apps: Any, schema_editor: Any) -> None:
    # Non-destructive reverse: keep UserProfile rows intact
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_initial"),
    ]

    operations = [
        migrations.RunPython(migrate_users_to_profiles, reverse_code=reverse_migrate_users),
    ]
