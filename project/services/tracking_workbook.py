"""
Suivi Pôle Développement — export Excel au format du classeur de l'équipe (v2).

Mêmes onglets, colonnes et codes couleur que ``SUIVI_POLE_DEVELOPPEMENT_2.xlsx`` :
Tableau de bord, Portefeuille, Actions, Alertes, Suivi quotidien, Temps passé,
Analyse temps, Paramètres (listes des menus déroulants) et Informations.

Les valeurs sont calculées par DevFlow (``tracking_board``) : le fichier est un
instantané fidèle de l'écran, pas un classeur à formules. Les colonnes « à
saisir » (en-tête noir) et « calculées » (en-tête orange) sont conservées pour que
le fichier reste lisible par l'équipe et réimportable (Réf., Catégorie, Action,
Échéance, Réalisée ?, Statut alerte…).
"""

from __future__ import annotations

import io
from datetime import date

from django.db.models import Q
from django.utils import timezone

from project import models as dm
from project.services import tracking_board as board
from project.services.tracking_import import key

FONT = "Arial"
DARK, ORANGE, ZEBRA = "1E1E1E", "C65F00", "F5F5F5"
DATE_FORMAT = "dd/mm/yyyy"
MAX_TIME_ROWS = 20000

# (intitulé, largeur, colonne calculée) — ordre et intitulés du classeur.
PORTFOLIO_COLUMNS = [
    ("Réf.", 7, False), ("Type", 8, False), ("Entité", 15, False), ("Projet / Tâche", 32, False),
    ("Porteur", 18, False), ("Participants", 26, False), ("Interlocuteur(s)", 20, False),
    ("Date début", 11, False), ("Date fin prévue", 11, False), ("Avancement", 12, False), ("Statut", 11, False),
    ("Actions menées", 9, True), ("Actions à mener", 9, True), ("À mener ouvertes", 9, True),
    ("Actions en retard", 9, True), ("Prochaine échéance", 11, True), ("Jours restants (fin prévue)", 10, True),
    ("Heures saisies (DevFlow)", 10, True), ("Alertes ouvertes", 9, True), ("Alerte principale", 34, True),
    ("Santé", 18, True), ("Contrôle de cohérence", 30, True), ("Commentaire", 22, False),
]
ACTION_COLUMNS = [
    ("N°", 9, True), ("Réf.", 7, False), ("Type", 8, True), ("Entité", 14, True), ("Projet / Tâche", 24, True),
    ("Porteur", 17, True), ("Participants", 22, True), ("Catégorie", 10, False), ("Action", 56, False),
    ("Date début", 11, False), ("Échéance (saisie)", 11, False), ("Échéance retenue", 11, True),
    ("Réalisée ?", 9, False), ("Statut action", 12, True), ("Jours restants", 9, True),
    ("Semaine échéance", 9, True), ("Contrôle", 20, True),
]
ALERT_COLUMNS = [
    ("N°", 8, True), ("Réf.", 7, False), ("Entité", 14, True), ("Projet / Tâche", 26, True), ("Porteur", 20, True),
    ("Alerte / point bloquant", 46, False), ("Décision / action attendue", 32, False),
    ("Responsable décision", 18, False), ("Date signalement", 12, False), ("Statut alerte", 11, False),
    ("Date levée", 11, False), ("Jours ouverts", 9, True),
]
TIME_COLUMNS = [
    ("Date", 11, False), ("Semaine", 10, False), ("Collaborateur", 18, False), ("Projet (DevFlow)", 28, False),
    ("Tâche", 26, False), ("Description", 52, False), ("Heures", 8, False), ("Réf. portefeuille", 11, True),
    ("Projet / tâche portefeuille", 28, True), ("Entité", 14, True), ("Mois", 10, True), ("Statut DevFlow", 10, False),
]

STATUS_COLORS = {"Réalisé": ("E2F0D9", "375623"), "En cours": ("FDEBD3", "A65500"),
                 "Suspendu": ("EDEDED", "595959"), "Annulé": ("F2F2F2", "A6A6A6")}
HEALTH_COLORS = {
    "Terminé": ("E2F0D9", "375623"), "Dans les temps": ("DDEBF7", "1F4E79"), "Échéance proche": ("FFF2CC", "7F6000"),
    "Bloqué / en attente": ("FDEBD3", "A65500"), "En retard": ("FADBD8", "9C0006"), "Suspendu": ("EDEDED", "595959"),
    "Annulé": ("F2F2F2", "A6A6A6"),
}
ACTION_COLORS = {"Réalisée": ("E2F0D9", "375623"), "Planifiée": ("DDEBF7", "1F4E79"), "≤ 7 jours": ("FFF2CC", "7F6000"),
                 "En retard": ("FADBD8", "9C0006"), "À planifier": ("EDEDED", "595959")}
ALERT_COLORS = {"Ouverte": ("FADBD8", "9C0006"), "Levée": ("E2F0D9", "375623")}
APPROVAL_LABELS = {"DRAFT": "Brouillon", "SUBMITTED": "Soumise", "APPROVED": "Validée", "REJECTED": "Rejetée"}


# ---------------------------------------------------------------------------
# Données : saisies de temps rattachées aux lignes du suivi (onglet « Temps passé »)
# ---------------------------------------------------------------------------
def time_entries(scope, user, rows, period, limit=MAX_TIME_ROWS) -> list[dict]:
    """
    Saisies de la période sur le périmètre, chacune rattachée à sa ligne du portefeuille
    (projet, activité, sous-tâche d'une activité, activité libre de même intitulé sur le
    projet d'accueil) ; « HORS » sinon — comme la table de correspondance du classeur.
    """
    if not scope["full"] and not scope["assigned"]:
        return []
    allowed = Q(workspace_id__in=scope["full"])
    if scope["assigned"] and user is not None:
        allowed |= Q(workspace_id__in=scope["assigned"], user=user)
    by_project = {r["pk"]: r for r in rows if r["kind"] == "project"}
    by_task = {r["pk"]: r for r in rows if r["kind"] == "task"}
    by_label = {(r["project"]["id"], key(r["title"])): r for r in rows if r["kind"] == "task"}
    out = []
    entries = (dm.TimesheetEntry.objects.filter(allowed, entry_date__gte=period[0], entry_date__lte=period[1],
                                                hours__gt=0)
               .select_related("user", "project", "task").order_by("-entry_date", "user__last_name", "id")[:limit])
    for e in entries:
        row = (by_task.get(e.task_id) or by_task.get(e.task.parent_id if e.task else None)
               or by_project.get(e.project_id)
               or (by_label.get((e.project_id, key(e.description or ""))) if e.task_id is None else None))
        week = e.entry_date.isocalendar()
        out.append({
            "date": e.entry_date, "week": f"S{week[1]:02d} {week[0]}", "user": board._name(e.user),
            "project": e.project.name if e.project else "", "task": e.task.title if e.task else "",
            "description": e.description or "", "hours": float(e.hours),
            "ref": row["ref"] if row else "HORS", "row": row["title"] if row else "Hors portefeuille",
            "entity": " / ".join(row["companies"]) if row else "",
            "month": date(e.entry_date.year, e.entry_date.month, 1),
            "status": APPROVAL_LABELS.get(e.approval_status, e.approval_status),
        })
    return out


# ---------------------------------------------------------------------------
# Mise en forme
# ---------------------------------------------------------------------------
class _Styles:
    def __init__(self):
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        self.Font, self.PatternFill, self.Alignment = Font, PatternFill, Alignment
        thin = Side(style="thin", color="D9D9D9")
        self.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        self.dark = PatternFill("solid", start_color=DARK, end_color=DARK)
        self.orange = PatternFill("solid", start_color=ORANGE, end_color=ORANGE)
        self.soft = PatternFill("solid", start_color=ZEBRA, end_color=ZEBRA)
        self.center = Alignment(horizontal="center", vertical="center", wrap_text=True)
        self.left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    def fill(self, color):
        return self.PatternFill("solid", start_color=color, end_color=color)


def _banner(ws, st, title, subtitle, last_col):
    """Lignes 1 à 3 : titre et sous-titre sur fond noir, légende des en-têtes."""
    for row, text, size, color in ((1, title, 15, "FFFFFF"), (2, subtitle, 9, "D9D9D9")):
        for col in range(1, last_col + 1):
            ws.cell(row=row, column=col).fill = st.dark
        cell = ws.cell(row=row, column=1, value=text)
        cell.font = st.Font(name=FONT, size=size, bold=row == 1, color=color)
    ws.row_dimensions[1].height = 24
    ws["A3"] = "■ Saisie"
    ws["A3"].font = st.Font(name=FONT, size=8, bold=True, color=DARK)
    ws["B3"] = "■ Calcul automatique"
    ws["B3"].font = st.Font(name=FONT, size=8, bold=True, color=ORANGE)


def _header(ws, st, columns, row=4):
    from openpyxl.utils import get_column_letter

    for col, (label, width, computed) in enumerate(columns, start=1):
        cell = ws.cell(row=row, column=col, value=label)
        cell.font = st.Font(name=FONT, size=9.5, bold=True, color="FFFFFF")
        cell.fill = st.orange if computed else st.dark
        cell.alignment = st.center
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[row].height = 34


def _write_rows(ws, st, values_list, first_row, *, dates=(), percents=(), centered=(), bold=(), grey=()):
    for offset, values in enumerate(values_list):
        r = first_row + offset
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=value)
            cell.font = st.Font(name=FONT, size=9.5, bold=col in bold, color="7F7F7F" if col in grey else None)
            cell.alignment = st.center if col in centered else st.left
            if col in dates:
                cell.number_format = DATE_FORMAT
            elif col in percents:
                cell.number_format = "0%"


def _color_rules(ws, ref, column_letter, first_row, colors):
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font, PatternFill

    for text, (background, foreground) in colors.items():
        ws.conditional_formatting.add(ref, FormulaRule(
            formula=[f'${column_letter}{first_row}="{text}"'],
            fill=PatternFill("solid", start_color=background, end_color=background),
            font=Font(color=foreground)))


def _zebra(ws, ref, column_letter, first_row):
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import PatternFill

    ws.conditional_formatting.add(ref, FormulaRule(
        formula=[f'AND(${column_letter}{first_row}<>"",MOD(ROW(),2)=0)'],
        fill=PatternFill("solid", start_color=ZEBRA, end_color=ZEBRA)))


def _control_rules(ws, ref, column_letter, first_row):
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font

    ws.conditional_formatting.add(ref, FormulaRule(
        formula=[f'AND(${column_letter}{first_row}<>"",${column_letter}{first_row}<>"OK")'], font=Font(color="C00000")))
    ws.conditional_formatting.add(ref, FormulaRule(formula=[f'${column_letter}{first_row}="OK"'],
                                                   font=Font(color="70AD47")))


def _list_validation(ws, formula, ref):
    from openpyxl.worksheet.datavalidation import DataValidation

    validation = DataValidation(type="list", formula1=formula, allow_blank=True)
    ws.add_data_validation(validation)
    validation.add(ref)


def _day(value):
    return date.fromisoformat(value) if value else None


def _names(people):
    return ", ".join(p["name"] for p in people)


# ---------------------------------------------------------------------------
# Onglets
# ---------------------------------------------------------------------------
def _portfolio_sheet(wb, st, rows):
    from openpyxl.formatting.rule import CellIsRule, DataBarRule
    from openpyxl.styles import Font
    from openpyxl.worksheet.datavalidation import DataValidation

    ws = wb.create_sheet("Portefeuille")
    _banner(ws, st, "PORTEFEUILLE — PROJETS & TÂCHES DU PÔLE DÉVELOPPEMENT",
            "Une ligne par projet ou tâche — un seul porteur (responsable), les autres membres en participants. "
            "Compteurs, échéances, heures, santé et contrôles calculés par DevFlow.", len(PORTFOLIO_COLUMNS))
    _header(ws, st, PORTFOLIO_COLUMNS)
    lines = []
    for r in rows:
        owner = r["owners"][0]["name"] if len(r["owners"]) == 1 else _names(r["owners"])
        lines.append([
            r["ref"], r["type_label"], " / ".join(r["companies"]), r["title"], owner, _names(r["participants"]),
            ", ".join(r["contacts"]), _day(r["start"]), _day(r["end"]), (r["progress"] or 0) / 100,
            r["portfolio_status"], r["actions_done"], r["actions_open"], r["actions_open"], r["actions_late"],
            _day(r["next_due"]), r["days_left"], round(r["logged_hours"], 2), len(r["alerts"]), r["main_alert"],
            r["health_label"], r["control"], r["comment"],
        ])
    _write_rows(ws, st, lines, 5, dates=(8, 9, 16), percents=(10,), centered=(1, 2, 8, 9, 10, 11, 12, 13, 14, 15, 16,
                                                                               17, 18, 19, 21), bold=(1,))
    last = 4 + max(1, len(lines))
    ws.freeze_panes = "E5"
    ws.auto_filter.ref = f"A4:W{last}"
    if lines:
        ws.conditional_formatting.add(f"J5:J{last}", DataBarRule(start_type="num", start_value=0, end_type="num",
                                                                 end_value=1, color="63BE7B"))
        _color_rules(ws, f"K5:K{last}", "K", 5, STATUS_COLORS)
        _color_rules(ws, f"U5:U{last}", "U", 5, HEALTH_COLORS)
        _control_rules(ws, f"V5:V{last}", "V", 5)
        ws.conditional_formatting.add(f"O5:O{last}", CellIsRule(operator="greaterThan", formula=["0"],
                                                                font=Font(color="C00000")))
        ws.conditional_formatting.add(f"S5:S{last}", CellIsRule(operator="greaterThan", formula=["0"],
                                                                font=Font(color="A65500")))
        _zebra(ws, f"A5:W{last}", "A", 5)
        _list_validation(ws, "=Paramètres!$A$5:$A$8", f"K5:K{last}")
        _list_validation(ws, "=Paramètres!$B$5:$B$6", f"B5:B{last}")
        progress = DataValidation(type="decimal", operator="between", formula1="0", formula2="1", allow_blank=True)
        ws.add_data_validation(progress)
        progress.add(f"J5:J{last}")
    return ws


def _actions_sheet(wb, st, rows):
    ws = wb.create_sheet("Actions")
    _banner(ws, st, "ACTIONS — UNE LIGNE PAR ACTION (MENÉE OU À MENER)",
            "Filtrer par Catégorie, Statut action, Porteur, Entité ou Semaine. Actions à mener = tâches DevFlow ; "
            "échéance retenue = échéance saisie, sinon date de fin prévue du projet / de la tâche.", len(ACTION_COLUMNS))
    _header(ws, st, ACTION_COLUMNS)
    lines, number = [], 0
    for r in rows:
        common = [r["ref"], r["type_label"], " / ".join(r["companies"]), r["title"],
                  _names(r["owners"]), _names(r["participants"])]
        for item in r["done"]:
            number += 1
            when = _day(item.get("date"))
            week = f"S{when.isocalendar()[1]:02d}" if when else ""
            lines.append([f"ACT-{number:03d}", *common, "Menée", item["text"], None, None, when, "Oui", "Réalisée",
                          None, week, "OK"])
        for item in r["next"]:
            number += 1
            lines.append([f"ACT-{number:03d}", *common, "À mener", item["text"], _day(item.get("start")),
                          _day(item.get("due")), _day(item["due_effective"]), "Non", item["action_status_label"],
                          item["days_left"], item["week"], item["control"]])
    _write_rows(ws, st, lines, 5, dates=(10, 11, 12), centered=(1, 2, 3, 8, 10, 11, 12, 13, 14, 15, 16),
                grey=(1,), bold=(2,))
    last = 4 + max(1, len(lines))
    ws.freeze_panes = "I5"
    ws.auto_filter.ref = f"A4:Q{last}"
    if lines:
        from openpyxl.formatting.rule import FormulaRule
        from openpyxl.styles import Font

        _color_rules(ws, f"N5:N{last}", "N", 5, ACTION_COLORS)
        for text, color in (("Menée", "375623"), ("À mener", "C65F00")):
            ws.conditional_formatting.add(f"H5:H{last}", FormulaRule(formula=[f'$H5="{text}"'], font=Font(color=color)))
        _control_rules(ws, f"Q5:Q{last}", "Q", 5)
        _zebra(ws, f"A5:Q{last}", "I", 5)
        _list_validation(ws, "=Portefeuille!$A$5:$A$2000", f"B5:B{last}")
        _list_validation(ws, "=Paramètres!$C$5:$C$6", f"H5:H{last}")
        _list_validation(ws, "=Paramètres!$D$5:$D$6", f"M5:M{last}")
    return ws


def _alerts_sheet(wb, st, rows):
    ws = wb.create_sheet("Alertes")
    _banner(ws, st, "ALERTES & DÉCISIONS",
            "Registre des points bloquants et décisions attendues : ouvertes, puis levées. Lever une alerte depuis "
            "DevFlow (Suivi › Alertes) renseigne la date de levée.", len(ALERT_COLUMNS))
    _header(ws, st, ALERT_COLUMNS)
    lines, number = [], 0
    for r in rows:
        for alert in [*r["alerts"], *r.get("alerts_resolved", [])]:
            number += 1
            lines.append([
                f"ALR-{number:02d}", r["ref"], " / ".join(r["companies"]), r["title"], _names(r["owners"]),
                alert["text"], alert.get("expected", ""), alert.get("decision_owner", ""),
                _day(alert.get("reported_on")), alert.get("state_label", "Ouverte"), _day(alert.get("resolved_on")),
                alert.get("days_open"),
            ])
    _write_rows(ws, st, lines, 5, dates=(9, 11), centered=(1, 2, 9, 10, 11, 12), grey=(1,), bold=(2,))
    last = 4 + max(1, len(lines))
    ws.freeze_panes = "F5"
    ws.auto_filter.ref = f"A4:L{last}"
    if lines:
        _color_rules(ws, f"J5:J{last}", "J", 5, ALERT_COLORS)
        _zebra(ws, f"A5:L{last}", "F", 5)
        _list_validation(ws, "=Paramètres!$E$5:$E$6", f"J5:J{last}")
    return ws


def _time_sheet(wb, st, entries, period):
    ws = wb.create_sheet("Temps passé")
    _banner(ws, st, "TEMPS PASSÉ — DÉTAIL DES SAISIES DEVFLOW",
            f"Saisies du {period[0]:%d/%m/%Y} au {period[1]:%d/%m/%Y}, rattachées automatiquement au portefeuille "
            "(« HORS » : hors des lignes du suivi).", len(TIME_COLUMNS))
    _header(ws, st, TIME_COLUMNS)
    lines = [[e["date"], e["week"], e["user"], e["project"], e["task"], e["description"], e["hours"], e["ref"],
              e["row"], e["entity"], e["month"], e["status"]] for e in entries]
    _write_rows(ws, st, lines, 5, dates=(1,), centered=(1, 2, 7, 8, 11, 12))
    for r in range(5, 5 + len(lines)):
        ws.cell(row=r, column=11).number_format = "mmm yyyy"
    last = 4 + max(1, len(lines))
    ws.freeze_panes = "D5"
    ws.auto_filter.ref = f"A4:L{last}"
    if lines:
        from openpyxl.formatting.rule import FormulaRule
        from openpyxl.styles import Font

        ws.conditional_formatting.add(f"H5:I{last}", FormulaRule(formula=['$H5="HORS"'], font=Font(color="7F7F7F")))
        ws.conditional_formatting.add(f"L5:L{last}", FormulaRule(formula=['$L5="Brouillon"'], font=Font(color="C65F00")))
        _zebra(ws, f"A5:L{last}", "A", 5)
    return ws


def _daily_sheet(wb, st, time):
    from openpyxl.utils import get_column_letter

    people = time["people"]
    ws = wb.create_sheet("Suivi quotidien")
    width = 3 + len(people) + 1
    _banner(ws, st, "SUIVI QUOTIDIEN DES SAISIES DE TEMPS",
            "Heures saisies par jour et par collaborateur. Rouge : jour ouvré passé sans saisie · Orange : journée "
            f"incomplète (< {time['capacity_day']:g} h) · Vert : journée complète.", max(width, 8))
    ws["A3"], ws["B3"] = None, None
    completion = f"{time['completion']:.0%}" if time["completion"] is not None else "—"
    ws["A4"] = (f"Jours ouvrés écoulés : {time['working_days']} · Journées sans saisie : {time['missing_days']} · "
                f"Taux de complétude : {completion} · Brouillons : {time['drafts']}")
    ws["A4"].font = st.Font(name=FONT, size=9, bold=True)
    columns = [("Date", 11, False), ("Jour", 6, False), ("Sem.", 7, False)]
    columns += [(p["name"], 12, False) for p in people] + [("Total", 9, True)]
    _header(ws, st, columns, row=6)
    red, amber, green = st.fill("FADBD8"), st.fill("FFE7C2"), st.fill("E2F0D9")
    for offset, day in enumerate(time["daily"]):
        r = 7 + offset
        d = date.fromisoformat(day["date"])
        values = [d, day["weekday"], f"S{d.isocalendar()[1]:02d}"]
        values += [day["hours"].get(str(p["user_id"]), 0) for p in people]
        values.append(round(sum(day["hours"].values()), 2))
        _write_rows(ws, st, [values], r, dates=(1,), centered=tuple(range(1, len(values) + 1)))
        if day["workday"] and day["elapsed"]:
            for col, p in enumerate(people, start=4):
                hours = day["hours"].get(str(p["user_id"]), 0)
                ws.cell(row=r, column=col).fill = red if hours == 0 else amber if hours < time["capacity_day"] else green
        elif not day["workday"]:
            for col in range(1, len(values) + 1):
                ws.cell(row=r, column=col).font = st.Font(name=FONT, size=9.5, color="A6A6A6")
    ws.freeze_panes = "D7"
    ws.column_dimensions[get_column_letter(len(columns))].width = 9
    return ws


def _analysis_sheet(wb, st, time):
    from openpyxl.utils import get_column_letter

    weeks, people = time["weeks"], time["people"]
    ws = wb.create_sheet("Analyse temps")
    span = 2 + len(weeks) + 2
    _banner(ws, st, "ANALYSE DU TEMPS PASSÉ — CROISEMENTS",
            f"Heures par collaborateur et par semaine ; taux d'occupation = heures / ({time['capacity_week']:g} h × "
            "semaines ouvrées écoulées).", max(span, 6))
    ws["A3"], ws["B3"] = None, None
    columns = [("Collaborateur", 26, False)] + [(w["label"], 11, False) for w in weeks]
    columns += [("Total", 10, True), ("Taux d'occupation", 11, True), ("Jours sans saisie", 10, True)]
    _header(ws, st, columns, row=5)
    lines = []
    for p in people:
        lines.append([p["name"], *[p["weeks"].get(w["key"], 0) for w in weeks], p["hours"], p["occupation"],
                      p["days_missing"]])
    total = ["TOTAL", *[round(sum(p["weeks"].get(w["key"], 0) for p in people), 2) for w in weeks],
             time["hours_total"], None, time["missing_days"]]
    _write_rows(ws, st, [*lines, total], 6, percents=(len(columns) - 1,), centered=tuple(range(2, len(columns) + 1)))
    total_row = 6 + len(lines)
    for col in range(1, len(columns) + 1):
        ws.cell(row=total_row, column=col).font = st.Font(name=FONT, size=9.5, bold=True)
    cursor = total_row + 3
    ws.cell(row=cursor, column=1, value="Heures par rattachement").font = st.Font(name=FONT, size=11, bold=True)
    _header(ws, st, [("Rattachement", 26, False), ("Heures", 11, False), ("% du total", 11, True)], row=cursor + 1)
    total_hours = time["hours_total"] or 0
    inside = round(total_hours - time["hours_outside"], 2)
    split = [["Portefeuille (projets & tâches)", inside, inside / total_hours if total_hours else 0],
             ["Hors portefeuille", time["hours_outside"], time["hours_outside"] / total_hours if total_hours else 0]]
    _write_rows(ws, st, split, cursor + 2, percents=(3,), centered=(2, 3))
    ws.freeze_panes = "B6"
    ws.column_dimensions[get_column_letter(1)].width = 30
    return ws


def _dashboard_sheet(wb, st, rows, summary, time, now, period):
    from openpyxl.utils import get_column_letter

    ws = wb.active
    ws.title = "Tableau de bord"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 2
    for col in range(2, 17):
        ws.column_dimensions[get_column_letter(col)].width = 13
    ws["B2"] = "TABLEAU DE BORD — PÔLE DÉVELOPPEMENT"
    ws["B2"].font = st.Font(name=FONT, size=18, bold=True, color=DARK)
    ws["L2"] = "Situation au"
    ws["M2"] = now.date()
    ws["M2"].number_format = DATE_FORMAT
    ws["B3"] = "Suivi des projets, tâches, actions, alertes et temps passé — généré par DevFlow"
    ws["B3"].font = st.Font(name=FONT, size=9, color="7F7F7F")
    ws["B5"] = f"Période (heures) : du {period[0]:%d/%m/%Y} au {period[1]:%d/%m/%Y}"
    ws["B5"].font = st.Font(name=FONT, size=9, bold=True)

    k = summary["kpis"]
    share = f"{k['items_done'] / k['items_total']:.0%}" if k["items_total"] else "0%"
    cards = [
        [("PROJETS & TÂCHES", k["items_total"], f"{k['projects_total']} projets · {k['activities_total']} tâches"),
         ("EN COURS", k["items_active"], f"dont {k['items_active_zero']} à 0 %"),
         ("RÉALISÉS", k["items_done"], f"{share} du portefeuille"),
         ("AVANCEMENT MOYEN", k["items_progress_avg"] / 100, "éléments en cours"),
         ("EN RETARD", k["health_late"], "projets / tâches"),
         ("BLOQUÉS / EN ATTENTE", k["health_blocked"], f"{k['items_suspended']} suspendu(s)")],
        [("ACTIONS MENÉES", k["actions_done"], "réalisées à date"),
         ("ACTIONS À MENER", k["actions_open"], f"{k['actions_unplanned']} sans échéance"),
         ("ACTIONS EN RETARD", k["actions_late"], "échéance dépassée"),
         ("ÉCHÉANCES ≤ 7 JOURS", k["actions_soon"], "à surveiller"),
         ("ALERTES OUVERTES", k["alerts_open"], f"{k['alerts_resolved']} levée(s)"),
         ("HEURES SAISIES", time["hours_total"], f"dont {time['hours_outside']:g} h hors portefeuille")],
    ]
    for block, top in ((cards[0], 7), (cards[1], 11)):
        for index, (label, value, hint) in enumerate(block):
            col = 2 + index * 2
            for r in range(top, top + 3):
                for c in (col, col + 1):
                    ws.cell(row=r, column=c).fill = st.soft
                ws.merge_cells(start_row=r, start_column=col, end_row=r, end_column=col + 1)
            ws.cell(row=top, column=col, value=label).font = st.Font(name=FONT, size=8, bold=True, color="7F7F7F")
            cell = ws.cell(row=top + 1, column=col, value=value)
            cell.font = st.Font(name=FONT, size=22, bold=True, color=DARK)
            cell.alignment = st.Alignment(horizontal="left")
            if label == "AVANCEMENT MOYEN":
                cell.number_format = "0%"
            ws.cell(row=top + 2, column=col, value=hint).font = st.Font(name=FONT, size=8, color="7F7F7F")

    def table(top, title, columns, lines, *, percents=(), dates=(), total=False):
        ws.cell(row=top, column=2, value=title).font = st.Font(name=FONT, size=11, bold=True, color=DARK)
        for index, label in enumerate(columns):
            cell = ws.cell(row=top + 1, column=2 + index, value=label)
            cell.font = st.Font(name=FONT, size=8.5, bold=True, color="FFFFFF")
            cell.fill = st.dark
            cell.alignment = st.center
        ws.row_dimensions[top + 1].height = 30
        for offset, values in enumerate(lines):
            for index, value in enumerate(values):
                cell = ws.cell(row=top + 2 + offset, column=2 + index, value=value)
                is_total = total and offset == len(lines) - 1
                cell.font = st.Font(name=FONT, size=9, bold=is_total)
                cell.alignment = st.left if index == 0 or isinstance(value, str) and len(value) > 14 else st.center
                if index in percents:
                    cell.number_format = "0%"
                elif index in dates:
                    cell.number_format = DATE_FORMAT
        return top + 2 + max(1, len(lines)) + 2

    # Répartition par santé (à droite des indicateurs).
    ws.cell(row=6, column=15, value="Répartition par santé").font = st.Font(name=FONT, size=9, bold=True)
    for index, label in enumerate(("Santé", "Nombre")):
        cell = ws.cell(row=7, column=15 + index, value=label)
        cell.font, cell.fill, cell.alignment = st.Font(name=FONT, size=8.5, bold=True, color="FFFFFF"), st.dark, st.center
    ws.column_dimensions["O"].width = 20
    for offset, point in enumerate(summary["charts"]["by_health"]):
        ws.cell(row=8 + offset, column=15, value=point["label"]).font = st.Font(name=FONT, size=9)
        background, foreground = HEALTH_COLORS[point["label"]]
        ws.cell(row=8 + offset, column=15).fill = st.fill(background)
        ws.cell(row=8 + offset, column=15).font = st.Font(name=FONT, size=9, color=foreground)
        ws.cell(row=8 + offset, column=16, value=point["value"]).alignment = st.center

    cursor = table(16, "Synthèse par entité", [
        "Entité", "Projets", "Tâches", "En cours", "Réalisés", "Avancement moyen", "Actions ouvertes",
        "Actions en retard", "Alertes ouvertes", "Heures (période)", "Santé : en retard", "Santé : bloqués"],
        [[e["label"], e["projects"], e["tasks"], e["active"], e["done"], e["progress_avg"] / 100, e["actions_open"],
          e["actions_late"], e["alerts_open"], e["hours"], e["late"], e["blocked"]] for e in summary["entities"]],
        percents=(5,), total=bool(summary["entities"]))
    cursor = table(cursor, "Charge par collaborateur", [
        "Collaborateur", "Projets / tâches portés", "dont en cours", "Participations", "Actions ouvertes (porteur)",
        "Actions en retard", "Alertes ouvertes", "Heures (période)", "Taux d'occupation"],
        [[p["name"], p["carried"], p["carried_active"], p["participations"], p["actions_open"], p["actions_late"],
          p["alerts_open"], p["hours"], p["occupation"]] for p in summary["people"]], percents=(8,))
    cursor = table(cursor, f"Prochaines échéances & actions en retard ({board.UPCOMING_LIMIT} premières, par date)",
                   ["Échéance", "Jours", "Réf.", "Projet / Tâche", "Action", "Porteur", "Statut"],
                   [[_day(u["due"]), u["days_left"], u["ref"], u["title"], u["action"], u["owner"], u["status_label"]]
                    for u in summary["upcoming"]], dates=(0,))
    table(cursor, "Projets / tâches nécessitant une attention (en retard ou bloqués)",
          ["Réf.", "Entité", "Projet / Tâche", "Avancement", "Santé", "Alerte principale / contrôle"],
          [[a["ref"], " / ".join(a["companies"]), a["title"], a["progress"] / 100, a["health_label"], a["reason"]]
           for a in summary["attention"]], percents=(3,))
    ws.freeze_panes = "A6"
    return ws


def _parameters_sheet(wb, st, rows, time):
    ws = wb.create_sheet("Paramètres")
    ws["A1"] = "PARAMÈTRES & LISTES DE RÉFÉRENCE"
    ws["A1"].font = st.Font(name=FONT, size=13, bold=True)
    ws["A2"] = "Listes utilisées par les menus déroulants des onglets Portefeuille, Actions et Alertes."
    lists = {
        1: ("Statuts", list(board.PORTFOLIO_STATUS.values())),
        2: ("Types", ["Projet", "Tâche"]),
        3: ("Catégorie action", ["Menée", "À mener"]),
        4: ("Oui / Non", ["Oui", "Non"]),
        5: ("Statut alerte", ["Ouverte", "Levée"]),
        6: ("Entités", sorted({c for r in rows for c in r["companies"]}, key=key)),
        8: ("Collaborateur", sorted({o["name"] for r in rows for o in (*r["owners"], *r["participants"])}, key=key)),
        17: ("Capacité hebdo (h)", [time["capacity_week"]]),
    }
    from openpyxl.utils import get_column_letter

    for col, (title, values) in lists.items():
        header = ws.cell(row=4, column=col, value=title)
        header.font, header.fill = st.Font(name=FONT, size=9, bold=True, color="FFFFFF"), st.dark
        ws.column_dimensions[get_column_letter(col)].width = 18
        for offset, value in enumerate(values):
            ws.cell(row=5 + offset, column=col, value=value).font = st.Font(name=FONT, size=9)
    ws.freeze_panes = "A5"
    return ws


def _info_sheet(wb, st, *, exporter, now, scope_text, filter_lines, period, rows, extra_info):
    from openpyxl.styles import Alignment

    info = wb.create_sheet("Informations")
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 110
    for index, (label, value) in enumerate((
            ("Origine", board.GENERATED_MENTION),
            ("Date de génération", f"{now:%d/%m/%Y %H:%M}"),
            ("Exporté par", exporter),
            ("Périmètre appliqué", scope_text),
            ("Filtres appliqués", "\n".join(filter_lines) if filter_lines else "aucun"),
            ("Période", f"du {period[0]:%d/%m/%Y} au {period[1]:%d/%m/%Y} (heures, saisies et actions menées "
                        "issues des saisies de temps)"),
            ("Projets", sum(1 for r in rows if r["kind"] == "project")),
            ("Tâches / activités", sum(1 for r in rows if r["kind"] == "task")),
            ("Références", "« P-12 » / « T-34 » : projet ou tâche sans référence de suivi (identifiant DevFlow)."),
            ("Réimport", "Le fichier peut être réimporté (Suivi › Importer le suivi) : onglets Portefeuille, "
                         "Actions et Alertes."),
            *(extra_info or ()),
    ), start=1):
        info.cell(row=index, column=1, value=label).font = st.Font(name=FONT, bold=True)
        info.cell(row=index, column=2, value=value).alignment = Alignment(wrap_text=True, vertical="top")
    return info


def export_workbook(rows, *, user, scope_text, filter_lines, period, time, entries, now=None, today=None,
                    extra_info=None) -> bytes:
    """Classeur de suivi v2 : tableau de bord, portefeuille, actions, alertes, temps (voir module)."""
    from openpyxl import Workbook

    now = timezone.localtime(now or timezone.now())
    today = today or now.date()
    summary = board.summarize(rows, today, time=time)
    st = _Styles()
    wb = Workbook()
    _dashboard_sheet(wb, st, rows, summary, time, now, period)
    _portfolio_sheet(wb, st, rows)
    _actions_sheet(wb, st, rows)
    _alerts_sheet(wb, st, rows)
    _daily_sheet(wb, st, time)
    _time_sheet(wb, st, entries, period)
    _analysis_sheet(wb, st, time)
    _parameters_sheet(wb, st, rows, time)
    _info_sheet(wb, st, exporter=board._name(user) or "DevFlow", now=now, scope_text=scope_text,
                filter_lines=filter_lines, period=period, rows=rows, extra_info=extra_info)
    for ws in wb.worksheets:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.oddFooter.left.text = board.GENERATED_MENTION
        ws.oddFooter.right.text = "Page &P / &N"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()

