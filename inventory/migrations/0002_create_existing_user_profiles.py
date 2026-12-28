from django.db import migrations


def create_profiles(apps, schema_editor):
    user_model = apps.get_model("auth", "User")
    profile_model = apps.get_model("inventory", "UserProfile")

    for user in user_model.objects.all():
        role = "ADMIN" if user.is_superuser else "WAREHOUSE_STAFF"
        profile_model.objects.get_or_create(
            user=user,
            defaults={"role": role},
        )


def remove_profiles(apps, schema_editor):
    profile_model = apps.get_model("inventory", "UserProfile")
    profile_model.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_profiles, remove_profiles),
    ]
