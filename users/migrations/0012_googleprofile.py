
from django.db import migrations, models


def ensure_google_profile_table(apps, schema_editor):
    GoogleProfile = apps.get_model("users", "GoogleProfile")
    table_name = GoogleProfile._meta.db_table

    with schema_editor.connection.cursor() as cursor:
        tables = schema_editor.connection.introspection.table_names(cursor)

    if table_name not in tables:
        schema_editor.create_model(GoogleProfile)

    with schema_editor.connection.cursor() as cursor:
        columns = {
            column.name
            for column in schema_editor.connection.introspection.get_table_description(
                cursor, table_name
            )
        }

    if "initial_username" not in columns:
        field = models.CharField(max_length=150, blank=True)
        GoogleProfile.add_to_class("initial_username", field)
        schema_editor.add_field(
            GoogleProfile,
            GoogleProfile._meta.get_field("initial_username"),
        )


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0011_alter_profile_contact_links"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    ensure_google_profile_table,
                    migrations.RunPython.noop,
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="googleprofile",
                    name="initial_username",
                    field=models.CharField(blank=True, max_length=150),
                ),
            ],
        ),
    ]
