"""
Suivi Pôle Développement — classeur v2 (Portefeuille / Actions / Alertes).

Import fidèle du classeur de l'équipe, indicateurs du tableau de bord (santé,
contrôles, actions, alertes, temps), export au même format et registre des alertes
(lever / rouvrir), avec isolation entre espaces de travail.

Le classeur de test est synthétique (construit avec openpyxl, mêmes en-têtes que
le fichier de l'équipe) ; dates relatives à aujourd'hui.
"""

from __future__ import annotations

import io
from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from project import models as dm
from project.services import tracking_import as importer
from project.tests_tracking import MEDIA_ROOT, TrackingFixture

TODAY = timezone.localdate()


def day(offset):
    return TODAY + timedelta(days=offset)


PORTFOLIO_HEADER = [
    "Réf.", "Type", "Entité", "Projet / Tâche", "Porteur", "Participants", "Interlocuteur(s)", "Date début",
    "Date fin prévue", "Avancement", "Statut", "Actions menées", "Actions à mener", "À mener ouvertes",
    "Actions en retard", "Prochaine échéance", "Jours restants (fin prévue)", "Heures saisies (DevFlow)",
    "Alertes ouvertes", "Alerte principale", "Santé", "Contrôle de cohérence", "Commentaire",
]
JUNK = [6, 2, 2, 0, None, -15, 101, 1, "Ancienne alerte", "En retard", "OK"]  # colonnes calculées : ignorées
PORTFOLIO_ROWS = [
    ["P01", "Projet", "DATARIUM", "AFFLUX", "Serge OGAH", "Awa Diallo, Charles (photographe)", "M. Koné",
     day(-30), day(60), 0.4, "En cours", *JUNK, "Suivi hebdomadaire avec la DG"],
    ["P02", "Projet", "KAYDAN", "Portail RH", "Inconnu Test", "", "", day(-60), day(-5), 1, "Réalisé", *JUNK, ""],
    ["T01", "Tâche", "KRE / ARTEMIS", "Suivi Parcellaire", "Serge OGAH", "", "", day(-10), day(3), 0.5, "En cours", *JUNK, ""],
    ["T02", "Tâche", "KRE", "Suivi Parcellaire", "Serge OGAH", "", "", day(-5), day(20), 0, "Suspendu", *JUNK, ""],
]
ACTION_HEADER = ["N°", "Réf.", "Type", "Entité", "Projet / Tâche", "Porteur", "Participants", "Catégorie", "Action",
                 "Date début", "Échéance (saisie)", "Échéance retenue", "Réalisée ?", "Statut action"]
ACTION_ROWS = [
    ["ACT-001", "P01", "", "", "", "", "", "Menée", "Cadrage réalisé", None, day(-20), day(-20), "Oui", "Réalisée"],
    ["ACT-002", "P01", "", "", "", "", "", "À mener", "Acheter le capteur", day(-10), day(-2), None, "Non", "x"],
    ["ACT-003", "P01", "", "", "", "", "", "À mener", "Installer le pilote", day(0), None, None, "Non", "x"],
    ["ACT-004", "P01", "", "", "", "", "", "À mener", "Rédiger la note", None, day(3), None, "Oui", "x"],
    ["ACT-005", "T01", "", "", "", "", "", "À mener", "Lever les réserves", None, day(5), None, "Non", "x"],
    ["ACT-006", "X99", "", "", "", "", "", "À mener", "Action orpheline", None, None, None, "Non", "x"],
]
ALERT_HEADER = ["N°", "Réf.", "Entité", "Projet / Tâche", "Porteur", "Alerte / point bloquant",
                "Décision / action attendue", "Responsable décision", "Date signalement", "Statut alerte",
                "Date levée", "Jours ouverts", "Clé"]
ALERT_ROWS = [
    ["ALR-01", "P01", "", "", "", "En attente de l'achat du capteur", "Valider le bon de commande", "Achats",
     day(-10), "Ouverte", None, 10, "P01#1"],
    ["ALR-02", "P01", "", "", "", "Serveur de recette indisponible", "", "DSI", day(-15), "Levée", day(-1), 14, ""],
    ["ALR-03", "T01", "", "", "", "En attente des retours du client", "", "", day(-3), "Ouverte", None, 3, "T01#1"],
]


def v2_bytes(portfolio=None, actions=None, alerts=None) -> bytes:
    wb = Workbook()
    dash = wb.active
    dash.title = "Tableau de bord"
    # En-têtes du tableau de bord proches de ceux des onglets : ne doivent rien déclencher.
    for col, label in enumerate(["Échéance", "Jours", "Réf.", "Projet / Tâche", "Action", "Porteur", "Statut"], 2):
        dash.cell(46, col, label)
    for title, header, rows in (("Portefeuille", PORTFOLIO_HEADER, PORTFOLIO_ROWS if portfolio is None else portfolio),
                                ("Actions", ACTION_HEADER, ACTION_ROWS if actions is None else actions),
                                ("Alertes", ALERT_HEADER, ALERT_ROWS if alerts is None else alerts)):
        ws = wb.create_sheet(title)
        ws["A1"] = title.upper()
        for col, label in enumerate(header, 1):
            ws.cell(4, col, label)
        for line, values in enumerate(rows, 5):
            for col, value in enumerate(values, 1):
                cell = ws.cell(line, col, value)
                if title == "Portefeuille" and col == 10:
                    cell.number_format = "0%"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class PortfolioParserTests(SimpleTestCase):
    def parsed(self, data=None):
        return importer.parse_workbook(io.BytesIO(data or v2_bytes()))

    def test_v2_workbook_is_recognised_and_computed_columns_ignored(self):
        result = self.parsed()
        self.assertEqual(result["format"], importer.FORMAT_PORTFOLIO)
        self.assertEqual([(s["kind"], s["rows"]) for s in result["sections"]],
                         [(importer.PROJECTS, 2), (importer.TASKS, 2)])
        self.assertEqual(result["sources"]["actions"]["rows"], 5)
        self.assertEqual(result["sources"]["alerts"]["rows"], 3)
        rows = {r["ref"]: r for r in result["rows"]}
        afflux = rows["P01"]
        self.assertEqual((afflux["title"], afflux["companies"], afflux["owners"]), ("AFFLUX", ["DATARIUM"], ["Serge OGAH"]))
        self.assertEqual(afflux["participants"], ["Awa Diallo", "Charles (photographe)"])
        self.assertEqual(afflux["contacts"], ["M. Koné"])
        self.assertEqual((afflux["progress"], afflux["status_key"]), (40, "en_cours"))
        self.assertEqual(afflux["comment"], "Suivi hebdomadaire avec la DG")
        # Colonnes calculées (« Actions menées » = 6, « Alerte principale »…) jamais lues comme données.
        self.assertEqual([i["text"] for i in afflux["done"]], ["Cadrage réalisé"])
        self.assertNotIn("Ancienne alerte", [a["text"] for a in afflux["alerts"]])

    def test_entity_is_a_single_value(self):
        rows = {r["ref"]: r for r in self.parsed()["rows"]}
        self.assertEqual(rows["T01"]["companies"], ["KRE / ARTEMIS"])  # une entité, pas deux
        self.assertNotIn("ambiguous_company", [w["code"] for w in rows["T01"]["warnings"]])

    def test_progress_fraction_is_not_ambiguous(self):
        rows = {r["ref"]: r for r in self.parsed()["rows"]}
        self.assertEqual(rows["P02"]["progress"], 100)
        self.assertEqual(rows["P02"]["ambiguities"], [])
        self.assertEqual(rows["T01"]["progress"], 50)

    def test_actions_and_alerts_are_attached_by_reference(self):
        result = self.parsed()
        rows = {r["ref"]: r for r in result["rows"]}
        nxt = {i["text"]: i for i in rows["P01"]["next"]}
        self.assertEqual(set(nxt), {"Acheter le capteur", "Installer le pilote", "Rédiger la note"})
        self.assertEqual((nxt["Acheter le capteur"]["start"], nxt["Acheter le capteur"]["due"]),
                         (day(-10).isoformat(), day(-2).isoformat()))
        self.assertTrue(nxt["Rédiger la note"]["done"])
        self.assertEqual(rows["P01"]["done"][0]["date"], day(-20).isoformat())
        alerts = {a["text"]: a for a in rows["P01"]["alerts"]}
        capteur = alerts["En attente de l'achat du capteur"]
        self.assertEqual((capteur["expected"], capteur["decision_owner"], capteur["resolved"]),
                         ("Valider le bon de commande", "Achats", False))
        self.assertTrue(alerts["Serveur de recette indisponible"]["resolved"])
        self.assertEqual(alerts["Serveur de recette indisponible"]["resolved_on"], day(-1).isoformat())
        self.assertEqual([a["text"] for a in rows["T01"]["alerts"]], ["En attente des retours du client"])
        self.assertEqual([w["code"] for w in result["warnings"]], ["unknown_ref"])
        self.assertIn("X99", result["warnings"][0]["message"])

    def test_legacy_workbook_still_uses_the_historical_parser(self):
        from project.tests_tracking import workbook_bytes

        result = importer.parse_workbook(io.BytesIO(workbook_bytes()))
        self.assertEqual(result["format"], importer.FORMAT_LEGACY)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PortfolioImportTests(TrackingFixture):
    def test_analysis_reports_the_v2_format(self):
        analysis = self.upload(data=v2_bytes(), name="SUIVI_V2.xlsx").json()["analysis"]
        self.assertEqual((analysis["format"], analysis["version"]), ("portfolio", 2))
        self.assertEqual(analysis["stats"]["actions_completed"], 1)
        self.assertEqual(analysis["stats"]["alerts_resolved"], 1)
        self.assertEqual(analysis["stats"]["participants"], 2)
        self.assertIn("unknown_ref", [w["code"] for w in analysis["warnings"]])
        people = {p["name"]: p for p in analysis["people"]}
        self.assertEqual(people["Awa Diallo"]["roles"], ["PARTICIPANT"])
        self.assertEqual(people["Awa Diallo"]["default"]["user_id"], self.dev.pk)

    def run_import(self, data=None):
        created = self.upload(data=data or v2_bytes())
        self.assertEqual(created.status_code, 201, created.content)
        applied = self.apply(created.json()["id"])
        self.assertEqual(applied.status_code, 200, applied.content)
        return applied.json()

    def test_import_creates_portfolio_objects(self):
        self.run_import()
        afflux = dm.Project.objects.get(workspace=self.ws, name="AFFLUX")
        self.assertEqual((afflux.code, afflux.owner, afflux.progress_percent), ("P01", self.pm, 40))
        # Deux tâches de même intitulé restent distinctes grâce à leur référence.
        parcels = dm.Task.objects.filter(workspace=self.ws, title="Suivi Parcellaire").order_by("code")
        self.assertEqual([t.code for t in parcels], ["T01", "T02"])
        # Participant connu : membre du projet ; inconnu : partie prenante nommée.
        self.assertTrue(dm.ProjectMember.objects.filter(project=afflux, user=self.dev, role="Participant").exists())
        self.assertEqual(set(dm.ProjectStakeholder.objects.filter(project=afflux, role="PARTICIPANT")
                             .values_list("name", flat=True)), {"Awa Diallo", "Charles (photographe)"})
        note = dm.Task.objects.get(project=afflux, title="Rédiger la note")
        self.assertEqual(note.status, dm.Task.Status.DONE)
        capteur = dm.Task.objects.get(project=afflux, title="Acheter le capteur")
        self.assertEqual((capteur.start_date, capteur.due_date), (day(-10), day(-2)))
        risk = dm.Risk.objects.get(project=afflux, title="En attente de l'achat du capteur")
        self.assertEqual((risk.mitigation_plan, risk.decision_owner, risk.reported_on, risk.status),
                         ("Valider le bon de commande", "Achats", day(-10), dm.Risk.Status.OPEN))
        lifted = dm.Risk.objects.get(project=afflux, title="Serveur de recette indisponible")
        self.assertEqual((lifted.status, lifted.resolved_on), (dm.Risk.Status.CLOSED, day(-1)))
        comment = dm.ActivityLog.objects.get(project=afflux, metadata__kind="comment")
        self.assertEqual(comment.description, "Suivi hebdomadaire avec la DG")

    def test_reimport_is_idempotent_and_rollback_restores(self):
        self.run_import()
        before = self.counts()
        second = self.run_import()
        self.assertEqual(self.counts(), before, second)
        imports = dm.ProjectDocumentImport.objects.order_by("-id")
        response = self.api(self.pm).post(f"/api/v1/tracking/imports/{imports[0].pk}/rollback/", {}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.counts(), before)  # le 2e import n'avait rien créé

    def test_reimport_lifts_an_alert_marked_levee(self):
        self.run_import()
        rows = [list(r) for r in ALERT_ROWS]
        rows[0][9], rows[0][10] = "Levée", day(0)
        self.run_import(v2_bytes(alerts=rows))
        risk = dm.Risk.objects.get(title="En attente de l'achat du capteur")
        self.assertEqual((risk.status, risk.resolved_on), (dm.Risk.Status.CLOSED, day(0)))


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PortfolioBoardTests(TrackingFixture):
    def setUp(self):
        super().setUp()
        created = self.upload(data=v2_bytes())
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(self.apply(created.json()["id"]).status_code, 200)
        self.afflux = dm.Project.objects.get(workspace=self.ws, name="AFFLUX")
        # Projets de la fixture commune hors sujet : seules les 4 lignes du classeur restent.
        dm.Project.objects.filter(pk__in=[self.project.pk, self.project2.pk]).update(is_archived=True)

    def data(self, user=None, **params):
        response = self.board(user, **params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def rows(self, **params):
        return {r["ref"]: r for r in self.data(**params)["rows"]}

    def test_rows_carry_reference_participants_health_and_controls(self):
        rows = self.rows()
        afflux = rows["P01"]
        self.assertEqual((afflux["type_label"], afflux["portfolio_status"]), ("Projet", "En cours"))
        self.assertEqual([o["name"] for o in afflux["owners"]], ["Serge OGAH"])
        self.assertEqual({p["name"] for p in afflux["participants"]}, {"Awa Diallo", "Charles (photographe)"})
        self.assertEqual(afflux["comment"], "Suivi hebdomadaire avec la DG")
        # Action en retard → santé « En retard », comme la colonne Santé du classeur.
        self.assertEqual((afflux["health"], afflux["health_label"]), ("late", "En retard"))
        self.assertEqual((afflux["actions_done"], afflux["actions_open"], afflux["actions_late"]), (2, 2, 1))
        self.assertEqual(afflux["next_due"], day(-2).isoformat())
        actions = {i["text"]: i for i in afflux["next"]}
        self.assertEqual(actions["Acheter le capteur"]["action_status_label"], "En retard")
        # Sans échéance saisie : échéance retenue = fin prévue du projet.
        pilot = actions["Installer le pilote"]
        self.assertEqual((pilot["due_effective"], pilot["due_inherited"], pilot["action_status"]),
                         (day(60).isoformat(), True, "planned"))
        alert = afflux["alerts"][0]
        self.assertEqual((alert["expected"], alert["decision_owner"], alert["days_open"], alert["state_label"]),
                         ("Valider le bon de commande", "Achats", 10, "Ouverte"))
        self.assertEqual([a["text"] for a in afflux["alerts_resolved"]], ["Serveur de recette indisponible"])
        self.assertEqual(rows["P02"]["health_label"], "Terminé")
        # Porteur sans compte DevFlow : renseigné (partie prenante), seul le manque d'actions est signalé.
        self.assertEqual(rows["P02"]["checks"], ["Aucune action renseignée"])
        self.assertEqual(rows["T01"]["health"], "blocked")  # alerte ouverte, aucune action en retard
        self.assertEqual(rows["T02"]["health_label"], "Suspendu")
        self.assertIn("Aucune action renseignée", rows["T02"]["checks"])

    def test_dashboard_blocks_match_the_workbook(self):
        data = self.data()
        k = data["kpis"]
        self.assertEqual((k["items_total"], k["items_active"], k["items_done"], k["items_suspended"]), (4, 2, 1, 1))
        self.assertEqual((k["actions_late"], k["alerts_open"], k["alerts_resolved"]), (1, 2, 1))
        self.assertEqual(sum(p["value"] for p in data["charts"]["by_health"]), 4)
        entities = {e["label"]: e for e in data["entities"]}
        self.assertEqual((entities["KRE"]["tasks"], entities["KRE / ARTEMIS"]["tasks"], entities["Total"]["projects"]),
                         (1, 1, 2))
        self.assertEqual([r["ref"] for r in data["rows"]], ["P01", "P02", "T01", "T02"])  # ordre du portefeuille
        people = {p["name"]: p for p in data["people"]}
        self.assertEqual((people["Serge OGAH"]["carried"], people["Awa Diallo"]["participations"]), (3, 1))
        self.assertEqual(data["upcoming"][0]["action"], "Acheter le capteur")
        self.assertIn("P01", [a["ref"] for a in data["attention"]])

    def test_health_filter_and_reference_search(self):
        self.assertEqual(set(self.rows(health="suspended")), {"T02"})
        self.assertEqual(set(self.rows(q="P01")), {"P01"})
        self.assertEqual(self.board(health="bogus").status_code, 400)

    def test_time_summary_counts_hours_missing_days_and_outside_time(self):
        monday = TODAY - timedelta(days=TODAY.weekday() + 7)  # lundi de la semaine dernière
        for offset, hours, status in ((0, "8", "APPROVED"), (1, "4", "DRAFT")):
            dm.TimesheetEntry.objects.create(user=self.pm, workspace=self.ws, project=self.afflux,
                                             entry_date=monday + timedelta(days=offset), hours=Decimal(hours),
                                             approval_status=status)
        hidden = dm.Project.objects.create(workspace=self.ws, name="Archivé", is_archived=True)
        dm.TimesheetEntry.objects.create(user=self.pm, workspace=self.ws, project=hidden, approval_status="APPROVED",
                                         entry_date=monday + timedelta(days=2), hours=Decimal("2"))
        dm.TimesheetEntry.objects.create(user=self.bob, workspace=self.other, project=self.foreign_project,
                                         entry_date=monday, hours=Decimal("9"))
        time = self.data(**{"from": monday.isoformat(), "to": (monday + timedelta(days=4)).isoformat()})["time"]
        people = {p["name"]: p for p in time["people"]}
        self.assertEqual(people["Serge OGAH"]["hours"], 14)
        self.assertEqual(people["Serge OGAH"]["drafts"], 1)
        self.assertEqual(people["Serge OGAH"]["days_missing"], 2)  # jeudi et vendredi sans saisie
        self.assertEqual(time["hours_outside"], 2)
        self.assertNotIn("bob", people)  # autre espace : jamais compté
        self.assertEqual(time["working_days"], 5)

    def test_member_time_summary_only_shows_own_entries(self):
        dm.TimesheetEntry.objects.create(user=self.pm, workspace=self.ws, project=self.afflux, entry_date=day(-1),
                                         hours=Decimal("3"))
        dm.TimesheetEntry.objects.create(user=self.dev, workspace=self.ws, project=self.afflux, entry_date=day(-1),
                                         hours=Decimal("5"))
        time = self.data(self.dev)["time"]
        self.assertEqual([p["name"] for p in time["people"]], ["Awa Diallo"])
        self.assertEqual(time["hours_total"], 5)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PortfolioExportTests(TrackingFixture):
    SHEETS = ["Tableau de bord", "Portefeuille", "Actions", "Alertes", "Suivi quotidien", "Temps passé",
              "Analyse temps", "Paramètres", "Informations"]

    def setUp(self):
        super().setUp()
        created = self.upload(data=v2_bytes())
        self.assertEqual(self.apply(created.json()["id"]).status_code, 200)
        self.afflux = dm.Project.objects.get(workspace=self.ws, name="AFFLUX")
        dm.Project.objects.filter(pk__in=[self.project.pk, self.project2.pk]).update(is_archived=True)

    def v2(self, user=None, **params):
        response = self.api(user or self.pm).get("/api/v1/tracking/export/", params)
        self.assertEqual(response.status_code, 200, response.content)
        return response, load_workbook(io.BytesIO(response.content))

    @staticmethod
    def table(ws, header_row=4):
        headers = [c.value for c in ws[header_row]]
        return [dict(zip(headers, (c.value for c in row))) for row in ws.iter_rows(min_row=header_row + 1)
                if any(c.value is not None for c in row)]

    def test_default_export_reproduces_the_team_workbook(self):
        _response, wb = self.v2()
        self.assertEqual(wb.sheetnames, self.SHEETS)
        portfolio = wb["Portefeuille"]
        self.assertEqual([c.value for c in portfolio[4]][:23], PORTFOLIO_HEADER)
        rows = {r["Réf."]: r for r in self.table(portfolio)}
        afflux = rows["P01"]
        self.assertEqual((afflux["Type"], afflux["Porteur"], afflux["Avancement"], afflux["Statut"], afflux["Santé"]),
                         ("Projet", "Serge OGAH", 0.4, "En cours", "En retard"))
        self.assertEqual(afflux["Participants"], "Awa Diallo, Charles (photographe)")
        self.assertEqual(portfolio.freeze_panes, "E5")
        actions = self.table(wb["Actions"])
        self.assertEqual({a["Catégorie"] for a in actions}, {"Menée", "À mener"})
        late = next(a for a in actions if a["Action"] == "Acheter le capteur")
        self.assertEqual((late["Réf."], late["Statut action"], late["Réalisée ?"]), ("P01", "En retard", "Non"))
        alerts = {a["Alerte / point bloquant"]: a for a in self.table(wb["Alertes"])}
        self.assertEqual(alerts["Serveur de recette indisponible"]["Statut alerte"], "Levée")
        self.assertEqual(alerts["En attente de l'achat du capteur"]["Responsable décision"], "Achats")
        self.assertEqual(wb["Tableau de bord"]["B2"].value, "TABLEAU DE BORD — PÔLE DÉVELOPPEMENT")

    def test_time_sheet_maps_entries_to_the_portfolio(self):
        dm.TimesheetEntry.objects.create(user=self.pm, workspace=self.ws, project=self.afflux, entry_date=day(-1),
                                         hours=Decimal("3"), description="Recette")
        dm.TimesheetEntry.objects.create(user=self.bob, workspace=self.other, project=self.foreign_project,
                                         entry_date=day(-1), hours=Decimal("9"), description="Secret")
        _response, wb = self.v2()
        lines = self.table(wb["Temps passé"])
        self.assertEqual([(line["Réf. portefeuille"], line["Heures"]) for line in lines], [("P01", 3)])

    def test_export_reads_back_as_a_v2_workbook(self):
        response, _wb = self.v2()
        parsed = importer.parse_workbook(io.BytesIO(response.content))
        self.assertEqual(parsed["format"], importer.FORMAT_PORTFOLIO)
        board_rows = self.board().json()["rows"]
        self.assertEqual(sorted(r["ref"] for r in parsed["rows"]), sorted(r["ref"] for r in board_rows))
        afflux = next(r for r in parsed["rows"] if r["ref"] == "P01")
        self.assertEqual((afflux["progress"], afflux["status_key"]), (40, "en_cours"))
        self.assertEqual(len(afflux["alerts"]), 2)
        self.assertEqual(parsed["warnings"], [])

    def test_export_stays_within_the_user_scope(self):
        _response, wb = self.v2(self.dev)
        refs = {r["Réf."] for r in self.table(wb["Portefeuille"])}
        self.assertEqual(refs, {"P01"})  # participant du projet AFFLUX uniquement

    def test_selection_export_uses_the_v2_layout_by_default(self):
        body = {"projects": [self.afflux.pk], "mode": "full", "period": {"kind": "year", "year": TODAY.year}}
        response = self.api(self.pm).post("/api/v1/tracking/export/", body, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        wb = load_workbook(io.BytesIO(response.content))
        self.assertEqual(wb.sheetnames, self.SHEETS)
        self.assertEqual(self.api(self.pm).post("/api/v1/tracking/export/", {**body, "layout": "bogus"},
                                                format="json").status_code, 400)

    def test_unknown_layout_is_refused(self):
        self.assertEqual(self.api(self.pm).get("/api/v1/tracking/export/", {"layout": "x"}).status_code, 400)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class TrackingAlertEndpointTests(TrackingFixture):
    def setUp(self):
        super().setUp()
        self.risk = dm.Risk.objects.create(workspace=self.ws, project=self.project, title="Capteur en attente",
                                           category="BLOCKER")
        self.foreign_risk = dm.Risk.objects.create(workspace=self.other, project=self.foreign_project,
                                                   title="Risque secret")
        self.decision = dm.MeetingDecision.objects.create(workspace=self.ws, title="Valider le budget",
                                                          status=dm.MeetingDecision.Status.PENDING)
        self.decision.projects.add(self.project)
        dm.ProjectMember.objects.create(project=self.project, user=self.dev, role="Développeur")

    def post(self, user, kind, pk, action="resolve"):
        return self.api(user).post(f"/api/v1/tracking/alerts/{kind}/{pk}/", {"action": action}, format="json")

    def test_project_manager_lifts_and_reopens_a_risk(self):
        response = self.post(self.pm, "risk", self.risk.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual((response.json()["state"], response.json()["resolved_on"]), ("resolved", TODAY.isoformat()))
        self.risk.refresh_from_db()
        self.assertEqual((self.risk.status, self.risk.resolved_on), (dm.Risk.Status.CLOSED, TODAY))
        row = next(r for r in self.board().json()["rows"] if r["pk"] == self.project.pk and r["kind"] == "project")
        self.assertEqual([a["text"] for a in row["alerts_resolved"]], ["Capteur en attente"])
        self.assertEqual(self.post(self.pm, "risk", self.risk.pk, "reopen").json()["state"], "open")
        self.risk.refresh_from_db()
        self.assertIsNone(self.risk.resolved_on)

    def test_pending_decision_is_validated(self):
        response = self.post(self.pm, "decision", self.decision.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.decision.refresh_from_db()
        self.assertEqual((self.decision.status, self.decision.decided_by), (dm.MeetingDecision.Status.VALIDATED, self.pm))

    def test_other_workspace_alert_is_not_found(self):
        """Non-régression multi-tenant : user A (Alpha) ne peut pas atteindre l'alerte de user B (Beta)."""
        self.assertEqual(self.post(self.pm, "risk", self.foreign_risk.pk).status_code, 404)
        self.assertEqual(self.post(self.bob, "risk", self.risk.pk).status_code, 404)
        self.assertEqual(self.post(self.bob, "decision", self.decision.pk).status_code, 404)
        self.foreign_risk.refresh_from_db()
        self.assertEqual(self.foreign_risk.status, dm.Risk.Status.OPEN)

    def test_rights_and_validation(self):
        self.assertEqual(self.post(self.dev, "risk", self.risk.pk).status_code, 403)  # voit, mais ne modifie pas
        self.assertEqual(self.post(self.customer, "risk", self.risk.pk).status_code, 404)
        self.assertEqual(self.post(self.pm, "risk", self.risk.pk, "delete").status_code, 400)
        self.assertEqual(self.post(self.pm, "other", self.risk.pk).status_code, 404)
        self.assertEqual(self.api(self.pm).get(f"/api/v1/tracking/alerts/risk/{self.risk.pk}/").status_code, 405)
