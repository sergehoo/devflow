"""
Suivi Pôle Développement — classeur v2 (Portefeuille / Actions / Alertes).

* ``Task.code`` : référence de suivi d'une tâche / activité (« T01 »), pendant de ``Project.code`` (« P01 ») ;
* ``Risk.decision_owner`` / ``reported_on`` / ``resolved_on`` : registre des alertes (responsable de la
  décision, date de signalement, date de levée) ;
* ``ProjectStakeholder.Role.PARTICIPANT`` : participants nommés (le classeur n'a qu'UN porteur par ligne).

Rattrapage : une alerte déjà maîtrisée ou close reçoit comme date de levée sa dernière mise à jour.
"""
from django.db import migrations, models


def backfill_resolved_on(apps, schema_editor):
    Risk = apps.get_model("project", "Risk")
    for pk, updated in (Risk.objects.filter(status__in=("MITIGATED", "CLOSED"), resolved_on__isnull=True)
                        .values_list("id", "updated_at").iterator()):
        Risk.objects.filter(pk=pk).update(resolved_on=updated.date() if updated else None)


class Migration(migrations.Migration):

    dependencies = [
        ('project', '0060_sync_chat_read_with_message_notifications'),
    ]

    operations = [
        migrations.AddField(
            model_name='risk',
            name='decision_owner',
            field=models.CharField(blank=True, max_length=160),
        ),
        migrations.AddField(
            model_name='risk',
            name='reported_on',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='risk',
            name='resolved_on',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='task',
            name='code',
            field=models.CharField(blank=True, default='', help_text='Référence de suivi (ex. « T01 » du portefeuille du Pôle Développement).', max_length=30),
        ),
        migrations.AlterField(
            model_name='projectstakeholder',
            name='role',
            field=models.CharField(choices=[('PORTEUR', 'Porteur'), ('PARTICIPANT', 'Participant'), ('INTERLOCUTEUR', 'Interlocuteur')], default='INTERLOCUTEUR', max_length=15),
        ),
        migrations.AlterField(
            model_name='risk',
            name='mitigation_plan',
            field=models.TextField(blank=True, help_text="Décision ou action attendue pour lever l'alerte."),
        ),
        migrations.RunPython(backfill_resolved_on, migrations.RunPython.noop),
    ]
