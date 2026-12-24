"""
Suivi Pôle Développement : vue consolidée, indicateurs, synthèse et exports.

Rien n'est stocké ici. Chaque ligne est recalculée à partir des données
existantes : projets et tâches (porteurs, dates, avancement, statut), journal
d'activité et tâches terminées (actions menées), tâches ouvertes (actions à
venir), risques ouverts et décisions en attente (alertes / décisions).

Le périmètre (``board_scope``) est le seul point d'entrée des droits : la vue,
les indicateurs et tous les exports partent des mêmes lignes filtrées.
"""

from __future__ import annotations

import io
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from html import escape

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from project import models as dm
from project.services.rbac import rbac_workspace_ids
from project.services.tracking_import import (
    ALERT_LABELS, CONTAINER_CATEGORY, PROJECTS, SOURCE, STATUS_LABELS, TASKS, key,
)

# Statuts DevFlow → vocabulaire du suivi (4 statuts).
PROJECT_STATUS_KEY = {
    "PLANNED": "en_cours", "IN_PROGRESS": "en_cours", "IN_DELIVERY": "en_cours", "DELAYED": "en_cours",
    "BLOCKED": "suspendu", "ON_HOLD": "suspendu", "DONE": "realise", "CANCELLED": "annule",
}
TASK_STATUS_KEY = {
    "TODO": "en_cours", "IN_PROGRESS": "en_cours", "REVIEW": "en_cours",
    "BLOCKED": "suspendu", "EXPIRED": "suspendu", "DONE": "realise", "CANCELLED": "annule",
}
CLOSED = ("realise", "annule")
SEVERITY_LABELS = {"LOW": "Faible", "MEDIUM": "Moyenne", "HIGH": "Élevée", "CRITICAL": "Critique"}
SEVERITY_ORDER = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
DUE_SOON_DAYS = 7
STALE_DAYS = 14
ZERO_HOURS = Decimal("0")
PORTEUR_ROLE = "Porteur"
PARTICIPANT_ROLE = "Participant"

# Classeur v2 (Portefeuille) : statuts capitalisés, santé et statut des actions calculés.
PORTFOLIO_STATUS = {"en_cours": "En cours", "suspendu": "Suspendu", "realise": "Réalisé", "annule": "Annulé"}
HEALTH_LABELS = {
    "done": "Terminé", "on_track": "Dans les temps", "soon": "Échéance proche", "blocked": "Bloqué / en attente",
    "late": "En retard", "suspended": "Suspendu", "cancelled": "Annulé",
}
ACTION_STATUS_LABELS = {
    "done": "Réalisée", "planned": "Planifiée", "soon": "≤ 7 jours", "late": "En retard", "unplanned": "À planifier",
}
ALERT_STATE_LABELS = {"open": "Ouverte", "resolved": "Levée"}
RESOLVED_RISKS = (dm.Risk.Status.MITIGATED, dm.Risk.Status.CLOSED)
MAX_RESOLVED_ALERTS = 10  # alertes levées conservées par ligne (registre)


class TrackingFilterError(ValueError):
    """Paramètre de filtre invalide (réponse 400)."""


# ---------------------------------------------------------------------------
# Périmètre
# ---------------------------------------------------------------------------
def board_scope(user) -> dict:
    """
    ``full`` : espaces où l'utilisateur voit tous les projets (``project.view``).
    ``assigned`` : espaces où il ne voit que ses projets et ses tâches.
    Un rôle sans accès aux tâches internes (client) n'a aucun périmètre.
    """
    full = set(rbac_workspace_ids(user, "project.view"))
    assigned = set(rbac_workspace_ids(user, "task.view_assigned")) - full
    return {"full": full, "assigned": assigned}


def all_workspaces_scope() -> dict:
    """Périmètre technique (tâches planifiées) : tous les espaces, sans utilisateur."""
    return {"full": set(dm.Workspace.objects.values_list("id", flat=True)), "assigned": set()}


def scope_label(scope) -> str:
    names = list(dm.Workspace.objects.filter(id__in=scope["full"] | scope["assigned"])
                 .order_by("name").values_list("id", "name"))
    parts = []
    full = [name for pk, name in names if pk in scope["full"]]
    mine = [name for pk, name in names if pk in scope["assigned"]]
    if full:
        parts.append("tous les projets de " + ", ".join(full))
    if mine:
        parts.append("vos projets et tâches de " + ", ".join(mine))
    return " ; ".join(parts) or "aucun"


def _name(user) -> str:
    return (user.get_full_name() or user.get_username()) if user else ""


def _scope_filters(scope, user):
    """Conditions « projets visibles » et « tâches visibles » du périmètre."""
    p_filter = Q(workspace_id__in=scope["full"])
    t_filter = Q(workspace_id__in=scope["full"])
    if scope["assigned"] and user is not None:
        p_filter |= Q(workspace_id__in=scope["assigned"]) & (
            Q(owner=user) | Q(product_manager=user) | Q(members__user=user))
        t_filter |= Q(workspace_id__in=scope["assigned"]) & (
            Q(assignee=user) | Q(assignments__user=user, assignments__is_active=True))
    return p_filter, t_filter


def visible_project(scope, user, pk):
    """Projet non archivé du périmètre de l'utilisateur, sinon ``None``."""
    p_filter, _t_filter = _scope_filters(scope, user)
    return (dm.Project.objects.filter(p_filter, pk=pk, is_archived=False)
            .select_related("workspace", "category", "owner").first())


# ---------------------------------------------------------------------------
# Lignes
# ---------------------------------------------------------------------------
TIMESHEET_DAYS = 30


def time_period(filters=None, today=None) -> tuple[date, date]:
    """Période des saisies de temps reprises en « actions menées » : filtres Du / Au, sinon 30 derniers jours."""
    today = today or timezone.localdate()
    filters = filters or {}
    end = filters.get("to") or today
    start = filters.get("from") or (end - timedelta(days=TIMESHEET_DAYS - 1))
    return start, end


def _hours(value) -> str:
    text = f"{Decimal(value or 0).normalize():f}".replace(".", ",")
    return f"{text} h"


def build_rows(scope, user=None, *, project_id=None, selection=None, today=None, period=None,
               until=None, milestones=False) -> list[dict]:
    """
    Lignes « projet » puis « tâche / activité » visibles dans ``scope``.

    ``period`` (``(début, fin)``, défaut : 30 derniers jours) borne les saisies de temps
    reprises dans les actions menées ; les heures totales (``logged_hours``) couvrent tout.

    Export configuré : ``selection`` restreint aux projets choisis (un projet d'accueil
    apporte ses activités) ; ``until`` donne l'état à cette date (historique, alertes et
    tâches terminées postérieurs écartés, tâche terminée après ``until`` encore à venir) ;
    ``milestones`` ajoute les jalons atteints (actions menées) et à venir.
    """
    today = today or timezone.localdate()
    period = period or time_period(today=today)
    if not scope["full"] and not scope["assigned"]:
        return []
    p_filter, t_filter = _scope_filters(scope, user)

    project_ids = dm.Project.objects.filter(p_filter, is_archived=False).exclude(category__code=CONTAINER_CATEGORY)
    activity_ids = dm.Task.objects.filter(
        t_filter, is_archived=False, parent__isnull=True,
        project__is_archived=False, project__category__code=CONTAINER_CATEGORY)
    if project_id is not None:
        project_ids = project_ids.filter(pk=project_id)
        activity_ids = activity_ids.filter(project_id=project_id)
    if selection is not None:
        project_ids = project_ids.filter(pk__in=selection)
        activity_ids = activity_ids.filter(project_id__in=selection)
    pids = set(project_ids.values_list("id", flat=True))
    tids = set(activity_ids.values_list("id", flat=True))

    # Ordre du portefeuille : par espace, puis par référence (P01, P02… T10 après T9), puis par nom.
    projects = sorted(dm.Project.objects.filter(id__in=pids).select_related("owner", "workspace")
                      .order_by("workspace__name", "name"), key=lambda p: (p.workspace.name, *_ref_order(p.code)))
    activities = sorted(dm.Task.objects.filter(id__in=tids).select_related("assignee", "project", "workspace")
                        .order_by("workspace__name", "id"), key=lambda t: (t.workspace.name, *_ref_order(t.code)))

    companies_p, companies_t = defaultdict(list), defaultdict(list)
    for pk, name in (dm.ProjectLabel.objects.filter(project_id__in=pids, label__kind=dm.Label.Kind.COMPANY)
                     .order_by("label__name").values_list("project_id", "label__name")):
        companies_p[pk].append(name)
    for pk, name in (dm.TaskLabel.objects.filter(task_id__in=tids, label__kind=dm.Label.Kind.COMPANY)
                     .order_by("label__name").values_list("task_id", "label__name")):
        companies_t[pk].append(name)

    people = defaultdict(lambda: {"PORTEUR": [], "PARTICIPANT": [], "INTERLOCUTEUR": []})
    for pid, tid, role, name, uid in (dm.ProjectStakeholder.objects
                                      .filter(Q(project_id__in=pids, task__isnull=True) | Q(task_id__in=tids))
                                      .order_by("id").values_list("project_id", "task_id", "role", "name", "user_id")):
        people[("T", tid) if tid else ("P", pid)][role].append((name, uid))

    members, participants = defaultdict(list), defaultdict(list)
    for member in (dm.ProjectMember.objects.filter(project_id__in=pids)
                   .filter(Q(role__iexact=PORTEUR_ROLE) | Q(role__iexact=PARTICIPANT_ROLE))
                   .select_related("user").order_by("-is_primary", "id")):
        target = members if member.role.lower() == PORTEUR_ROLE.lower() else participants
        target[member.project_id].append(member.user)

    # Commentaire de suivi (colonne « Commentaire » du portefeuille) : la note la plus récente.
    comments = {}
    for pid, tid, text in (dm.ActivityLog.objects.filter(metadata__source=SOURCE, metadata__kind="comment")
                           .filter(Q(project_id__in=pids, task__isnull=True) | Q(task_id__in=tids))
                           .order_by("id").values_list("project_id", "task_id", "description")):
        comments[("T", tid) if tid else ("P", pid)] = text or ""
    assignees = defaultdict(list)
    for link in (dm.TaskAssignment.objects.filter(task_id__in=tids, is_active=True)
                 .select_related("user").order_by("id")):
        assignees[link.task_id].append(link.user)

    known_by = Q(created_at__date__lte=until) if until else Q()
    done, upcoming = defaultdict(list), defaultdict(list)
    for pid, tid, text, title, created, done_on in (
            dm.ActivityLog.objects.filter(known_by, metadata__source=SOURCE, metadata__kind="action_done")
            .filter(Q(project_id__in=pids, task__isnull=True) | Q(task_id__in=tids))
            .order_by("id").values_list("project_id", "task_id", "description", "title", "created_at",
                                        "metadata__done_on")):
        # Date de l'action dans le classeur (import v2) si elle est connue, sinon date d'enregistrement.
        when = done_on if isinstance(done_on, str) and len(done_on) == 10 else created.date().isoformat()
        done[("T", tid) if tid else ("P", pid)].append({"text": text or title, "date": when, "source": "history"})
    task_rows = (dm.Task.objects.filter(is_archived=False)
                 .filter(Q(project_id__in=pids, parent__isnull=True) | Q(parent_id__in=tids))
                 .order_by("due_date", "id")
                 .values_list("id", "project_id", "parent_id", "title", "status", "due_date", "completed_at",
                              "start_date"))
    for pk, pid, parent_id, title, status, due, completed, start in task_rows:
        ref = ("T", parent_id) if parent_id else ("P", pid)
        if status == dm.Task.Status.DONE and until and completed and completed.date() > until:
            status = dm.Task.Status.IN_PROGRESS  # terminée après la date de fin : encore à venir à cette date
        if status == dm.Task.Status.DONE:
            done[ref].append({"text": title, "date": completed.date().isoformat() if completed else None,
                              "source": "task", "id": pk})
        elif status != dm.Task.Status.CANCELLED:
            upcoming[ref].append({"id": pk, "text": title, "due": due.isoformat() if due else None,
                                  "start": start.isoformat() if start else None,
                                  "status": status, "late": bool(due and due < today)})
    if milestones:
        for pk, pid, name, status, due, completed in (
                dm.Milestone.objects.filter(project_id__in=pids, is_archived=False).order_by("due_date", "id")
                .values_list("id", "project_id", "name", "status", "due_date", "completed_at")):
            when = completed or due
            if status == dm.Milestone.Status.DONE and not (until and when > until):
                done[("P", pid)].append({"text": f"Jalon atteint : {name}", "date": when.isoformat(),
                                         "source": "milestone"})
            else:
                label = "Jalon manqué" if status == dm.Milestone.Status.MISSED else "Jalon"
                upcoming[("P", pid)].append({"id": None, "text": f"{label} : {name}", "due": due.isoformat(),
                                             "start": None, "status": status, "late": bool(due < today)})

    # Registre des alertes : ouvertes (risques ouverts / escaladés, décisions en attente) et levées
    # (risques maîtrisés ou clos). À une date de fin (``until``), une alerte levée après reste ouverte.
    alerts, resolved = defaultdict(list), defaultdict(list)
    as_of = until or today
    for (pk, pid, tid, title, severity, category, status, expected, decision_owner, owner_first, owner_last,
         reported, created, resolved_on) in (
            dm.Risk.objects.filter(known_by, is_archived=False)
            .filter(Q(project_id__in=pids) | Q(task_id__in=tids))
            .order_by("id").values_list(
                "id", "project_id", "task_id", "title", "severity", "category", "status", "mitigation_plan",
                "decision_owner", "owner__first_name", "owner__last_name", "reported_on", "created_at",
                "resolved_on")):
        is_resolved = status in RESOLVED_RISKS and not (until and resolved_on and resolved_on > until)
        reported = reported or _day_of(created)
        end_day = resolved_on if is_resolved and resolved_on else as_of
        item = {
            "id": pk, "type": "risk", "kind": category, "kind_label": ALERT_LABELS.get(category, "Alerte"),
            "severity": severity, "severity_label": SEVERITY_LABELS.get(severity, severity), "text": title,
            "expected": expected or "",
            "decision_owner": decision_owner or f"{owner_first or ''} {owner_last or ''}".strip(),
            "reported_on": reported.isoformat() if reported else None,
            "resolved_on": resolved_on.isoformat() if is_resolved and resolved_on else None,
            "state": "resolved" if is_resolved else "open",
            "state_label": ALERT_STATE_LABELS["resolved" if is_resolved else "open"],
            "days_open": max(0, (end_day - reported).days) if reported else None,
        }
        (resolved if is_resolved else alerts)[("T", tid) if tid in tids else ("P", pid)].append(item)
    through = dm.MeetingDecision.projects.through
    for pid, pk, title, tid, description, created in (
            through.objects.filter(meetingdecision__status=dm.MeetingDecision.Status.PENDING,
                                   meetingdecision__is_archived=False)
            .filter(Q(meetingdecision__created_at__date__lte=until) if until else Q())
            .filter(Q(project_id__in=pids) | Q(meetingdecision__task_id__in=tids))
            .order_by("meetingdecision_id")
            .values_list("project_id", "meetingdecision_id", "meetingdecision__title", "meetingdecision__task_id",
                         "meetingdecision__description", "meetingdecision__created_at")):
        reported = _day_of(created)
        alerts[("T", tid) if tid in tids else ("P", pid)].append({
            "id": pk, "type": "decision", "kind": "DECISION", "kind_label": ALERT_LABELS["DECISION"],
            "severity": None, "severity_label": "", "text": title,
            "expected": description if description and key(description) != key(title) else "",
            "decision_owner": "", "reported_on": reported.isoformat(), "resolved_on": None,
            "state": "open", "state_label": ALERT_STATE_LABELS["open"], "days_open": max(0, (as_of - reported).days),
        })

    # Temps saisi dans les timesheets : heures et dernière saisie par projet / activité
    # (sous-tâches comprises). Une saisie récente compte comme une mise à jour.
    logged = defaultdict(lambda: [ZERO_HOURS, None])

    def add_logged(ref, hours, last):
        bucket = logged[ref]
        bucket[0] += hours or ZERO_HOURS
        if last and (bucket[1] is None or last > bucket[1]):
            bucket[1] = last

    entries = dm.TimesheetEntry.objects.order_by()
    for pid, hours, last in (entries.filter(project_id__in=pids).values("project_id")
                             .annotate(h=Sum("hours"), last=Max("updated_at")).values_list("project_id", "h", "last")):
        add_logged(("P", pid), hours, last)
    for tid, hours, last in (entries.filter(task_id__in=tids).values("task_id")
                             .annotate(h=Sum("hours"), last=Max("updated_at")).values_list("task_id", "h", "last")):
        add_logged(("T", tid), hours, last)
    for tid, hours, last in (entries.filter(task__parent_id__in=tids).values("task__parent_id")
                             .annotate(h=Sum("hours"), last=Max("updated_at")).values_list("task__parent_id", "h", "last")):
        add_logged(("T", tid), hours, last)
    # Activités libres du timesheet (libellé sans tâche) sur le projet d'accueil : le
    # projet d'accueil n'a pas de ligne, elles vont à l'activité de même intitulé
    # (« ARTFLOW » saisi en activité = l'activité ARTFLOW du suivi). Sans ce
    # rapprochement, ce temps disparaissait du suivi.
    activity_by_label = {(a.project_id, key(a.title)): a.pk for a in activities}
    containers = {a.project_id for a in activities}

    def free_activity_ref(pid, description):
        tid = activity_by_label.get((pid, key(description or "")))
        return ("T", tid) if tid else None

    for pid, description, hours, last in (
            entries.filter(project_id__in=containers, task__isnull=True).values("project_id", "description")
            .annotate(h=Sum("hours"), last=Max("updated_at")).values_list("project_id", "description", "h", "last")):
        ref = free_activity_ref(pid, description)
        if ref:
            add_logged(ref, hours, last)

    # Dernière modification d'une tâche du projet ou d'une sous-tâche de l'activité :
    # une mise à jour faite depuis le timesheet, la liste des tâches ou la fiche projet
    # compte comme une mise à jour de la ligne (indicateur « sans mise à jour »).
    touched: dict[tuple, datetime] = {}
    live_tasks = dm.Task.objects.order_by().filter(is_archived=False)
    for pid, last in (live_tasks.filter(project_id__in=pids).values("project_id")
                      .annotate(last=Max("updated_at")).values_list("project_id", "last")):
        touched[("P", pid)] = last
    for tid, last in (live_tasks.filter(parent_id__in=tids).values("parent_id")
                      .annotate(last=Max("updated_at")).values_list("parent_id", "last")):
        touched[("T", tid)] = last

    # Saisies de temps de la période → actions menées, regroupées par libellé et personne
    # (« Correction DQE — Loïc D., 2 h (13/11) »). Projet : ses tâches et ses activités
    # hors tâche ; activité du suivi : la tâche, ses sous-tâches et les activités libres
    # de même intitulé sur le projet d'accueil.
    worked: dict[tuple, dict] = {}
    period_entries = (dm.TimesheetEntry.objects.order_by()
                      .filter(entry_date__gte=period[0], entry_date__lte=period[1], hours__gt=0)
                      .filter(Q(project_id__in=pids) | Q(task_id__in=tids) | Q(task__parent_id__in=tids)
                              | Q(project_id__in=containers, task__isnull=True)))
    for pid, tid, parent_id, task_title, description, uid, first, last, hours, last_day in (
            period_entries
            .values("project_id", "task_id", "task__parent_id", "task__title", "description", "user_id",
                    "user__first_name", "user__last_name")
            .annotate(h=Sum("hours"), d=Max("entry_date"))
            .values_list("project_id", "task_id", "task__parent_id", "task__title", "description", "user_id",
                         "user__first_name", "user__last_name", "h", "d")):
        if tid in tids:
            ref = ("T", tid)
        elif parent_id in tids:
            ref = ("T", parent_id)
        elif pid in pids:
            ref = ("P", pid)
        else:
            ref = free_activity_ref(pid, description) if tid is None else None
            if ref is None:
                continue
        label = (task_title or description or "Activité").strip()
        item = worked.setdefault((ref, key(label), uid), {
            "ref": ref, "label": label, "person": f"{first or ''} {last or ''}".strip() or "Collaborateur",
            "hours": ZERO_HOURS, "last": last_day})
        item["hours"] += hours or ZERO_HOURS
        item["last"] = max(item["last"], last_day)
    period_hours: dict[tuple, Decimal] = defaultdict(lambda: ZERO_HOURS)
    for item in worked.values():
        period_hours[item["ref"]] += item["hours"]
    # Ordre chronologique (comme l'historique) : l'écran affiche les plus récentes en dernier.
    for item in sorted(worked.values(), key=lambda i: (i["last"], key(i["label"]), i["person"])):
        done[item["ref"]].append({
            "text": f"{item['label']} — {item['person']}, {_hours(item['hours'])} ({item['last']:%d/%m})",
            "date": item["last"].isoformat(), "source": "timesheet"})

    def people_of(ref, users, members_participating=()):
        owners, seen = [], set()
        for user_obj in users:
            if user_obj and user_obj.pk not in seen:
                seen.add(user_obj.pk)
                owners.append({"name": _name(user_obj), "user_id": user_obj.pk})
        known = {key(o["name"]) for o in owners}
        for name, uid in people[ref]["PORTEUR"]:  # porteurs sans compte DevFlow
            if key(name) not in known:
                known.add(key(name))
                owners.append({"name": name, "user_id": uid})
        # Participants (classeur v2 : un seul porteur, les autres membres en participants).
        others = []
        for user_obj in members_participating:
            if user_obj and key(_name(user_obj)) not in known:
                known.add(key(_name(user_obj)))
                others.append({"name": _name(user_obj), "user_id": user_obj.pk})
        for name, uid in people[ref]["PARTICIPANT"]:
            if key(name) not in known:
                known.add(key(name))
                others.append({"name": name, "user_id": uid})
        return owners, others, [name for name, _uid in people[ref]["INTERLOCUTEUR"]]

    def row(kind, obj, ref, *, title, status_key, start, end, owners, participants, contacts, companies, project):
        done_items, seen = [], set()
        for item in done[ref]:  # une action importée puis créée en tâche n'apparaît qu'une fois
            if key(item["text"]) not in seen:
                seen.add(key(item["text"]))
                done_items.append(item)
        row_alerts = alerts[ref]
        next_items = [action_details(item, start, end, today) for item in upcoming[ref]]
        is_open = status_key not in CLOSED
        late = bool(end and end < today and is_open)
        logged_hours, last_logged = logged[ref] if ref in logged else (ZERO_HOURS, None)
        last_update = max(filter(None, (obj.updated_at, last_logged, touched.get(ref))), default=None)
        open_dues = [i["due_effective"] for i in next_items if i["due_effective"]]
        reference = (obj.code or "").strip()
        data = {
            "id": f"{ref[0]}{obj.pk}", "kind": kind, "pk": obj.pk,
            "ref": reference or f"{ref[0]}-{obj.pk}", "ref_is_code": bool(reference),
            "type_label": "Projet" if kind == "project" else "Tâche",
            "workspace": {"id": obj.workspace_id, "name": obj.workspace.name},
            "project": project, "title": title, "companies": companies,
            "owners": owners, "participants": participants, "contacts": contacts,
            "comment": comments.get(ref, ""),
            "progress": obj.progress_percent or 0,
            "status": obj.status, "status_label": obj.get_status_display(),
            "status_key": status_key, "sheet_status": STATUS_LABELS[status_key],
            "portfolio_status": PORTFOLIO_STATUS[status_key],
            "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
            "late": late, "days_late": (today - end).days if late else 0,
            "days_left": (end - today).days if end and is_open else None,
            "due_soon": bool(end and is_open and today <= end <= today + timedelta(days=DUE_SOON_DAYS)),
            "stale": bool(is_open and last_update and (timezone.now() - last_update).days >= STALE_DAYS),
            "logged_hours": float(logged_hours),
            "period_hours": float(period_hours.get(ref, ZERO_HOURS)),
            "last_logged_at": last_logged.isoformat() if last_logged else None,
            "done": done_items, "next": next_items, "alerts": row_alerts,
            "alerts_resolved": resolved[ref][-MAX_RESOLVED_ALERTS:], "alerts_resolved_count": len(resolved[ref]),
            "main_alert": row_alerts[0]["text"] if row_alerts else "",
            "actions_done": len(done_items), "actions_open": len(next_items),
            "actions_late": sum(1 for i in next_items if i["action_status"] == "late"),
            "actions_soon": sum(1 for i in next_items if i["action_status"] == "soon"),
            "actions_unplanned": sum(1 for i in next_items if i["action_status"] == "unplanned"),
            "next_due": min(open_dues) if open_dues else None,
            "blocked": obj.status == "BLOCKED" or any(a["kind"] in ("BLOCKER", "DEPENDENCY") for a in row_alerts),
            "pending_decisions": sum(1 for a in row_alerts if a["type"] == "decision"),
            "updated_at": obj.updated_at.isoformat() if obj.updated_at else None,
        }
        data["health"] = health_of(data, today)
        data["health_label"] = HEALTH_LABELS[data["health"]]
        data["checks"] = coherence_checks(data)
        data["control"] = data["checks"][0] if data["checks"] else "OK"
        return data

    rows = []
    for project in projects:
        ref = ("P", project.pk)
        owners, others, contacts = people_of(ref, [project.owner, *members[project.pk]], participants[project.pk])
        rows.append(row(
            "project", project, ref, title=project.name,
            status_key=PROJECT_STATUS_KEY.get(project.status, "en_cours"),
            start=project.start_date, end=project.target_date, owners=owners, participants=others,
            contacts=contacts, companies=companies_p[project.pk], project={"id": project.pk, "name": project.name}))
    for task in activities:
        ref = ("T", task.pk)
        owners, others, contacts = people_of(ref, [task.assignee, *assignees[task.pk]])
        rows.append(row(
            "task", task, ref, title=task.title,
            status_key=TASK_STATUS_KEY.get(task.status, "en_cours"),
            start=task.start_date, end=task.due_date, owners=owners, participants=others, contacts=contacts,
            companies=companies_t[task.pk], project={"id": task.project_id, "name": task.project.name}))
    return rows


def _ref_order(code) -> tuple:
    """Clé de tri naturel d'une référence de suivi ; lignes sans référence en dernier (ordre d'origine)."""
    code = (code or "").strip()
    if not code:
        return (1, ())
    return (0, tuple((0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
                     for part in re.findall(r"\d+|\D+", code)))


def action_details(item, row_start, row_end, today) -> dict:
    """
    Action à mener enrichie comme l'onglet « Actions » du classeur : échéance retenue (saisie,
    sinon fin prévue de la ligne), statut (≤ 7 jours, en retard, à planifier…), contrôle.
    """
    due = date.fromisoformat(item["due"]) if item.get("due") else None
    effective = due or row_end
    if effective is None:
        status = "unplanned"
    elif effective < today:
        status = "late"
    elif (effective - today).days <= DUE_SOON_DAYS:
        status = "soon"
    else:
        status = "planned"
    start = date.fromisoformat(item["start"]) if item.get("start") else None
    if start and due and due < start:
        control = "Échéance antérieure au début"
    elif effective is None:
        control = "Échéance à définir"
    else:
        control = "OK"
    return {
        **item,
        "due_effective": effective.isoformat() if effective else None,
        "due_inherited": bool(effective and not due),
        "days_left": (effective - today).days if effective else None,
        "action_status": status, "action_status_label": ACTION_STATUS_LABELS[status],
        "week": f"S{effective.isocalendar()[1]:02d}" if effective else "",
        "control": control,
    }


def health_of(row, today) -> str:
    """Santé d'une ligne, règle de la colonne « Santé » du portefeuille (ordre de priorité inchangé)."""
    status = row["status_key"]
    if status == "realise":
        return "done"
    if status == "annule":
        return "cancelled"
    if status == "suspendu":
        return "suspended"
    if row["actions_late"] or row["late"]:
        return "late"
    if row["alerts"]:
        return "blocked"
    if row["days_left"] is not None and row["days_left"] <= DUE_SOON_DAYS:
        return "soon"
    return "on_track"


def coherence_checks(row) -> list[str]:
    """Contrôles de cohérence du portefeuille (tous ceux qui échouent, dans l'ordre du classeur)."""
    out = []
    status, progress = row["status_key"], row["progress"]
    if progress >= 100 and status != "realise":
        out.append(f"Avancement 100 % mais statut « {row['portfolio_status']} »")
    if status == "realise" and progress < 100:
        out.append("Statut Réalisé mais avancement < 100 %")
    if row["start"] and row["end"] and row["end"] < row["start"]:
        out.append("Date de fin antérieure au début")
    if not row["owners"]:
        out.append("Porteur non renseigné")
    elif len(row["owners"]) > 1:
        out.append("Un seul porteur attendu")
    if row["actions_done"] + row["actions_open"] == 0:
        out.append("Aucune action renseignée")
    if status == "en_cours" and not row["end"]:
        out.append("Date de fin prévue manquante")
    return out


# ---------------------------------------------------------------------------
# Filtres
# ---------------------------------------------------------------------------
FILTER_KEYS = ("section", "workspace", "company", "project", "owner", "status", "health", "from", "to",
               "late", "alert", "progress_min", "progress_max", "q")
ALERT_FILTERS = ("DECISION", "DEPENDENCY", "BLOCKER", "RISK", "ALERT")


def _int(value, name, low=None, high=None):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise TrackingFilterError(f"Paramètre « {name} » invalide.") from None
    if (low is not None and number < low) or (high is not None and number > high):
        raise TrackingFilterError(f"Paramètre « {name} » hors limites.")
    return number


def _day(value, name):
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise TrackingFilterError(f"Paramètre « {name} » invalide (AAAA-MM-JJ attendu).") from None


def parse_filters(params) -> dict:
    """Paramètres d'URL → filtres validés (``TrackingFilterError`` sinon)."""
    raw = {k: str(params.get(k) or "").strip() for k in FILTER_KEYS}
    filters: dict = {}
    if raw["section"]:
        if raw["section"] not in ("projects", "tasks"):
            raise TrackingFilterError("Paramètre « section » invalide.")
        filters["section"] = raw["section"]
    for name in ("workspace", "project"):
        if raw[name]:
            filters[name] = _int(raw[name], name, low=1)
    if raw["company"]:
        filters["company"] = raw["company"]
    if raw["owner"]:
        filters["owner"] = raw["owner"]
    if raw["status"]:
        values = [v for v in raw["status"].split(",") if v]
        if any(v not in STATUS_LABELS for v in values):
            raise TrackingFilterError("Paramètre « status » invalide.")
        filters["status"] = values
    if raw["health"]:
        values = [v for v in raw["health"].split(",") if v]
        if any(v not in HEALTH_LABELS for v in values):
            raise TrackingFilterError("Paramètre « health » invalide.")
        filters["health"] = values
    for name in ("from", "to"):
        if raw[name]:
            filters[name] = _day(raw[name], name)
    if filters.get("from") and filters.get("to") and filters["to"] < filters["from"]:
        raise TrackingFilterError("La période se termine avant de commencer.")
    if raw["late"]:
        if raw["late"] not in ("1", "0"):
            raise TrackingFilterError("Paramètre « late » invalide.")
        filters["late"] = raw["late"] == "1"
    if raw["alert"]:
        if raw["alert"] not in ("1", "0", *ALERT_FILTERS):
            raise TrackingFilterError("Paramètre « alert » invalide.")
        filters["alert"] = raw["alert"]
    for name in ("progress_min", "progress_max"):
        if raw[name]:
            filters[name] = _int(raw[name], name, low=0, high=100)
    if raw["q"]:
        filters["q"] = raw["q"][:120]
    return filters


def _matches(row, f) -> bool:
    if f.get("section") and (row["kind"] == "project") != (f["section"] == "projects"):
        return False
    if f.get("workspace") and row["workspace"]["id"] != f["workspace"]:
        return False
    if f.get("project") and row["project"]["id"] != f["project"]:
        return False
    if f.get("company"):
        wanted = key(f["company"])
        if wanted == "aucune":
            if row["companies"]:
                return False
        elif wanted not in [key(c) for c in row["companies"]]:
            return False
    if f.get("owner"):
        owner = f["owner"]
        if owner.isdigit():
            if int(owner) not in [o["user_id"] for o in row["owners"]]:
                return False
        elif key(owner) not in [key(o["name"]) for o in row["owners"]]:
            return False
    if f.get("status") and row["status_key"] not in f["status"]:
        return False
    if f.get("health") and row["health"] not in f["health"]:
        return False
    if f.get("from") or f.get("to"):
        days = [date.fromisoformat(d) for d in (row["start"], row["end"]) if d]
        if not days:
            return False
        if f.get("from") and max(days) < f["from"]:
            return False
        if f.get("to") and min(days) > f["to"]:
            return False
    if "late" in f and row["late"] != f["late"]:
        return False
    if f.get("alert"):
        if f["alert"] == "1" and not row["alerts"]:
            return False
        if f["alert"] == "0" and row["alerts"]:
            return False
        if f["alert"] in ALERT_FILTERS and f["alert"] not in [a["kind"] for a in row["alerts"]]:
            return False
    if "progress_min" in f and row["progress"] < f["progress_min"]:
        return False
    if "progress_max" in f and row["progress"] > f["progress_max"]:
        return False
    if f.get("q"):
        haystack = key(" ".join([
            row["ref"], row["title"], row["project"]["name"], *row["companies"], *[o["name"] for o in row["owners"]],
            *[p["name"] for p in row["participants"]], *row["contacts"], row["comment"],
            *[i["text"] for i in row["done"]], *[i["text"] for i in row["next"]],
            *[a["text"] for a in row["alerts"]], row["sheet_status"], row["portfolio_status"], row["health_label"]]))
        if any(token not in haystack for token in key(f["q"]).split()):
            return False
    return True


def apply_filters(rows, filters) -> list[dict]:
    return [row for row in rows if _matches(row, filters)] if filters else list(rows)


def describe_filters(filters, rows) -> list[str]:
    """Filtres actifs en clair (bandeau de l'écran et en-tête des exports)."""
    out = []
    if filters.get("section"):
        out.append("Bloc : " + ("projets" if filters["section"] == "projects" else "tâches / activités"))
    if filters.get("workspace"):
        name = next((r["workspace"]["name"] for r in rows if r["workspace"]["id"] == filters["workspace"]), None)
        out.append(f"Espace : {name or filters['workspace']}")
    if filters.get("company"):
        out.append(f"Entreprise : {filters['company']}")
    if filters.get("project"):
        name = next((r["project"]["name"] for r in rows if r["project"]["id"] == filters["project"]), None)
        out.append(f"Projet : {name or filters['project']}")
    if filters.get("owner"):
        owner = filters["owner"]
        if owner.isdigit():
            owner = next((o["name"] for r in rows for o in r["owners"] if o["user_id"] == int(owner)), owner)
        out.append(f"Porteur : {owner}")
    if filters.get("status"):
        out.append("Statut : " + ", ".join(PORTFOLIO_STATUS[s] for s in filters["status"]))
    if filters.get("health"):
        out.append("Santé : " + ", ".join(HEALTH_LABELS[h] for h in filters["health"]))
    if filters.get("from") or filters.get("to"):
        start = filters["from"].strftime("%d/%m/%Y") if filters.get("from") else "…"
        end = filters["to"].strftime("%d/%m/%Y") if filters.get("to") else "…"
        out.append(f"Période : {start} → {end}")
    if "late" in filters:
        out.append("En retard uniquement" if filters["late"] else "Sans retard")
    if filters.get("alert"):
        out.append({"1": "Avec alerte ou décision", "0": "Sans alerte"}.get(
            filters["alert"], "Alerte : " + ALERT_LABELS.get(filters["alert"], filters["alert"])))
    if "progress_min" in filters or "progress_max" in filters:
        out.append(f"Avancement : {filters.get('progress_min', 0)} % → {filters.get('progress_max', 100)} %")
    if filters.get("q"):
        out.append(f"Recherche : « {filters['q']} »")
    return out


def filter_options(rows) -> dict:
    """Valeurs proposées dans les filtres, limitées à ce que l'utilisateur voit."""
    companies = sorted({c for r in rows for c in r["companies"]}, key=key)
    owners = {}
    for r in rows:
        for o in r["owners"]:
            owners.setdefault(str(o["user_id"]) if o["user_id"] else o["name"], o["name"])
    projects = {r["project"]["id"]: r["project"]["name"] for r in rows}
    workspaces = {r["workspace"]["id"]: r["workspace"]["name"] for r in rows}
    return {
        "companies": companies,
        "owners": [{"value": v, "label": label} for v, label in sorted(owners.items(), key=lambda kv: key(kv[1]))],
        "projects": [{"value": pk, "label": name} for pk, name in sorted(projects.items(), key=lambda kv: key(kv[1]))],
        "workspaces": [{"value": pk, "label": name} for pk, name in sorted(workspaces.items(), key=lambda kv: kv[1])],
        "statuses": [{"value": k, "label": PORTFOLIO_STATUS[k]} for k in STATUS_LABELS],
        "health": [{"value": k, "label": label} for k, label in HEALTH_LABELS.items()],
        "alerts": [{"value": k, "label": ALERT_LABELS[k]} for k in ALERT_FILTERS],
    }


# ---------------------------------------------------------------------------
# Indicateurs et graphiques
# ---------------------------------------------------------------------------
PROGRESS_BUCKETS = (("0 %", 0, 0), ("1–25 %", 1, 25), ("26–50 %", 26, 50), ("51–75 %", 51, 75),
                    ("76–99 %", 76, 99), ("100 %", 100, 100))


UPCOMING_LIMIT = 15
HEALTH_ORDER = ("done", "on_track", "soon", "blocked", "late", "suspended", "cancelled")


def _people_load(rows, time=None) -> list[dict]:
    """
    « Charge par collaborateur » du tableau de bord : lignes portées (dont en cours), participations,
    actions ouvertes et en retard des lignes portées, alertes ouvertes ; heures et taux d'occupation
    de la période si ``time`` (``time_summary``) est fourni.
    """
    people: dict[str, dict] = {}

    def entry(person):
        ident = f"u{person['user_id']}" if person.get("user_id") else f"n:{key(person['name'])}"
        return people.setdefault(ident, {
            "key": ident, "name": person["name"], "user_id": person.get("user_id"), "carried": 0,
            "carried_active": 0, "participations": 0, "actions_open": 0, "actions_late": 0, "alerts_open": 0,
            "hours": 0.0, "occupation": None,
        })

    for r in rows:
        for owner in r["owners"]:
            e = entry(owner)
            e["carried"] += 1
            e["carried_active"] += r["status_key"] == "en_cours"
            e["actions_open"] += r["actions_open"]
            e["actions_late"] += r["actions_late"]
            e["alerts_open"] += len(r["alerts"])
        for person in r["participants"]:
            entry(person)["participations"] += 1
    if time:
        for person in time["people"]:
            e = entry(person)
            e["hours"], e["occupation"] = person["hours"], person["occupation"]
    return sorted(people.values(), key=lambda e: (-e["carried"], -e["participations"], -e["hours"], key(e["name"])))


def summarize(rows, today=None, time=None) -> dict:
    today = today or timezone.localdate()
    projects = [r for r in rows if r["kind"] == "project"]
    tasks = [r for r in rows if r["kind"] == "task"]
    live = [r for r in projects if r["status_key"] != "annule"]
    active = [r for r in rows if r["status_key"] == "en_cours"]
    open_tasks = sum(len(r["next"]) for r in rows) + sum(1 for r in tasks if r["status_key"] not in CLOSED)
    late_tasks = sum(1 for r in rows for i in r["next"] if i["late"]) + sum(1 for r in tasks if r["late"])
    kpis = {
        "projects_total": len(projects),
        "projects_active": sum(1 for r in projects if r["status_key"] == "en_cours"),
        "projects_done": sum(1 for r in projects if r["status_key"] == "realise"),
        "projects_suspended": sum(1 for r in projects if r["status_key"] == "suspendu"),
        "projects_late": sum(1 for r in projects if r["late"]),
        "due_soon": sum(1 for r in rows if r["due_soon"]),
        "progress_avg": round(sum(r["progress"] for r in live) / len(live)) if live else 0,
        "projects_blocked": sum(1 for r in projects if r["blocked"]),
        "pending_decisions": sum(r["pending_decisions"] for r in rows),
        "tasks_open": open_tasks,
        "tasks_late": late_tasks,
        "activities_total": len(tasks),
        # Tableau de bord du classeur v2 (projets ET tâches du portefeuille).
        "items_total": len(rows),
        "items_active": sum(1 for r in rows if r["status_key"] == "en_cours"),
        "items_active_zero": sum(1 for r in rows if r["status_key"] == "en_cours" and r["progress"] == 0),
        "items_done": sum(1 for r in rows if r["status_key"] == "realise"),
        "items_suspended": sum(1 for r in rows if r["status_key"] == "suspendu"),
        "items_progress_avg": round(sum(r["progress"] for r in active) / len(active)) if active else 0,
        "health_late": sum(1 for r in rows if r["health"] == "late"),
        "health_blocked": sum(1 for r in rows if r["health"] == "blocked"),
        "actions_done": sum(r["actions_done"] for r in rows),
        "actions_open": sum(r["actions_open"] for r in rows),
        "actions_unplanned": sum(r["actions_unplanned"] for r in rows),
        "actions_late": sum(r["actions_late"] for r in rows),
        "actions_soon": sum(r["actions_soon"] for r in rows),
        "alerts_open": sum(len(r["alerts"]) for r in rows),
        "alerts_resolved": sum(r["alerts_resolved_count"] for r in rows),
        "checks_failed": sum(1 for r in rows if r["checks"]),
        "hours_rows": round(sum(r["period_hours"] for r in rows), 2),
    }

    by_company: Counter = Counter()
    for r in projects:
        for name in r["companies"] or ["Sans entreprise"]:
            by_company[name] += 1
    by_status = Counter(r["status_key"] for r in projects)
    progress = [{"label": label, "value": sum(1 for r in live if low <= r["progress"] <= high)}
                for label, low, high in PROGRESS_BUCKETS]
    deadlines: Counter = Counter()
    for r in rows:
        if r["end"] and r["status_key"] not in CLOSED:
            deadlines["En retard" if r["late"] else r["end"][:7]] += 1
    months = sorted(k for k in deadlines if k != "En retard")
    workload: dict[str, dict] = {}
    for r in rows:
        if r["status_key"] in CLOSED:
            continue
        for owner in r["owners"] or [{"name": "Non attribué"}]:
            entry = workload.setdefault(owner["name"], {"label": owner["name"], "projects": 0, "tasks": 0})
            entry["projects" if r["kind"] == "project" else "tasks"] += 1
    severities: Counter = Counter()
    for r in rows:
        for alert in r["alerts"]:
            severities["DECISION" if alert["type"] == "decision" else alert["severity"]] += 1
    charts = {
        "by_company": [{"label": k, "value": v} for k, v in by_company.most_common()],
        "by_status": [{"key": k, "label": STATUS_LABELS[k], "value": by_status.get(k, 0)} for k in STATUS_LABELS],
        "progress": progress,
        "deadlines": ([{"label": "En retard", "value": deadlines["En retard"]}] if deadlines.get("En retard") else [])
        + [{"label": f"{m[5:]}/{m[:4]}", "value": deadlines[m]} for m in months[:8]],
        "workload": sorted(workload.values(), key=lambda e: -(e["projects"] + e["tasks"]))[:12],
        "alerts": [{"key": k, "label": SEVERITY_LABELS[k], "value": severities.get(k, 0)} for k in SEVERITY_ORDER]
        + [{"key": "DECISION", "label": "Décision attendue", "value": severities.get("DECISION", 0)}],
        "by_health": [{"key": k, "label": HEALTH_LABELS[k], "value": sum(1 for r in rows if r["health"] == k)}
                      for k in HEALTH_ORDER],
    }
    return {"kpis": kpis, "charts": charts, "entities": _entities(rows), "people": _people_load(rows, time),
            "upcoming": _upcoming(rows), "attention": _attention(rows)}


def _entities(rows) -> list[dict]:
    """« Synthèse par entité » : une ligne par entreprise (« Sans entité » sinon), total en dernier."""
    groups: dict[str, list] = defaultdict(list)
    for r in rows:
        for name in r["companies"] or ["Sans entité"]:
            groups[name].append(r)

    def line(label, items):
        return {
            "label": label,
            "projects": sum(1 for r in items if r["kind"] == "project"),
            "tasks": sum(1 for r in items if r["kind"] == "task"),
            "active": sum(1 for r in items if r["status_key"] == "en_cours"),
            "done": sum(1 for r in items if r["status_key"] == "realise"),
            "progress_avg": round(sum(r["progress"] for r in items) / len(items)) if items else 0,
            "actions_open": sum(r["actions_open"] for r in items),
            "actions_late": sum(r["actions_late"] for r in items),
            "alerts_open": sum(len(r["alerts"]) for r in items),
            "hours": round(sum(r["period_hours"] for r in items), 2),
            "late": sum(1 for r in items if r["health"] == "late"),
            "blocked": sum(1 for r in items if r["health"] == "blocked"),
        }

    out = [line(name, items) for name, items in sorted(groups.items(), key=lambda kv: (kv[0] == "Sans entité", key(kv[0])))]
    if out:
        out.append({**line("Total", rows), "total": True})
    return out


def _upcoming(rows, limit=UPCOMING_LIMIT) -> list[dict]:
    """« Prochaines échéances & actions en retard » : actions ouvertes datées, de la plus ancienne échéance."""
    items = [(i["due_effective"], i, r) for r in rows if r["status_key"] not in CLOSED
             for i in r["next"] if i["due_effective"]]
    items.sort(key=lambda t: (t[0], t[2]["ref"], t[1]["text"]))
    return [{
        "due": due, "days_left": i["days_left"], "ref": r["ref"], "row_id": r["id"], "title": r["title"],
        "action": i["text"], "task_id": i["id"], "owner": r["owners"][0]["name"] if r["owners"] else "",
        "status": i["action_status"], "status_label": i["action_status_label"], "inherited": i["due_inherited"],
    } for due, i, r in items[:limit]]


def _attention(rows) -> list[dict]:
    """« Projets / tâches nécessitant une attention » : en retard ou bloqués, alerte principale sinon contrôle."""
    order = {"late": 0, "blocked": 1}
    flagged = sorted((r for r in rows if r["health"] in order), key=lambda r: (order[r["health"]], r["ref"]))
    return [{
        "row_id": r["id"], "ref": r["ref"], "title": r["title"], "companies": r["companies"], "progress": r["progress"],
        "health": r["health"], "health_label": r["health_label"],
        "reason": r["main_alert"] or (r["control"] if r["control"] != "OK" else ""),
    } for r in flagged]


# ---------------------------------------------------------------------------
# Temps saisi : suivi quotidien et analyse (onglets « Suivi quotidien » / « Analyse temps »)
# ---------------------------------------------------------------------------
WEEKDAYS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")
DAILY_DAYS = 31  # grille jour par jour : 31 derniers jours de la période au plus


def weekly_capacity() -> float:
    """Capacité hebdomadaire par collaborateur (base du taux d'occupation), 40 h par défaut."""
    try:
        value = float(getattr(settings, "DEVFLOW_WEEKLY_CAPACITY_HOURS", 40))
    except (TypeError, ValueError):
        value = 40.0
    return value if value > 0 else 40.0


def _week(day) -> tuple[str, str]:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}", f"S{week:02d} {year}"


def time_summary(scope, user, rows, period, today=None) -> dict:
    """
    Saisies de temps de la période, sur le périmètre (espaces « tous les projets » ; ses seules
    saisies dans les espaces « mes projets »). Heures par collaborateur et par semaine, jours ouvrés
    écoulés sans saisie (aujourd'hui exclu), journées incomplètes, brouillons, taux d'occupation, et
    heures hors des lignes du suivi (« hors portefeuille »). Collaborateurs : ceux qui ont saisi du
    temps et les porteurs / participants (comptes DevFlow) des lignes ouvertes.
    """
    today = today or timezone.localdate()
    start, end = period
    capacity_week = weekly_capacity()
    capacity_day = capacity_week / 5
    empty = {"period": {"start": start.isoformat(), "end": end.isoformat()}, "capacity_week": capacity_week,
             "capacity_day": capacity_day, "working_days": 0, "hours_total": 0.0, "hours_outside": 0.0,
             "entries": 0, "drafts": 0, "last_entry": None, "expected": 0, "missing_days": 0, "completion": None,
             "hours_per_day": None, "weeks": [], "people": [], "daily": []}
    if not scope["full"] and not scope["assigned"]:
        return empty
    allowed = Q(workspace_id__in=scope["full"])
    if scope["assigned"] and user is not None:
        allowed |= Q(workspace_id__in=scope["assigned"], user=user)
    entries = dm.TimesheetEntry.objects.order_by().filter(allowed, entry_date__gte=start, entry_date__lte=end,
                                                          hours__gt=0)
    tracked = {r["project"]["id"] for r in rows}
    per_day = defaultdict(lambda: {"hours": 0.0, "entries": 0, "drafts": 0})
    outside = 0.0
    for uid, day, pid, hours, n, drafts in (
            entries.values("user_id", "entry_date", "project_id")
            .annotate(h=Sum("hours"), n=Count("id"),
                      d=Count("id", filter=Q(approval_status=dm.TimesheetEntry.ApprovalStatus.DRAFT)))
            .values_list("user_id", "entry_date", "project_id", "h", "n", "d")):
        bucket = per_day[(uid, day)]
        bucket["hours"] += float(hours or 0)
        bucket["entries"] += n
        bucket["drafts"] += drafts or 0
        if pid not in tracked:
            outside += float(hours or 0)

    user_ids = {uid for uid, _day in per_day}
    if scope["full"]:
        for r in rows:
            if r["status_key"] in CLOSED:
                continue
            user_ids.update(p["user_id"] for p in (*r["owners"], *r["participants"]) if p.get("user_id"))
    elif user is not None:
        user_ids = {user.pk}
    users = {u.pk: u for u in get_user_model().objects.filter(pk__in=user_ids)}

    last_day = min(end, today - timedelta(days=1))
    working = [start + timedelta(days=i) for i in range(max(0, (last_day - start).days + 1))
               if (start + timedelta(days=i)).weekday() < 5]
    weeks, day = {}, start
    while day <= end:
        k, label = _week(day)
        weeks.setdefault(k, label)
        day += timedelta(days=7 - day.weekday())  # lundi suivant
    people = []
    for uid, person in users.items():
        days = {d: b for (u, d), b in per_day.items() if u == uid}
        hours = sum(b["hours"] for b in days.values())
        by_week: dict[str, float] = defaultdict(float)
        for d, b in days.items():
            by_week[_week(d)[0]] += b["hours"]
        missing = sum(1 for d in working if d not in days)
        partial = sum(1 for d in working if d in days and days[d]["hours"] < capacity_day)
        people.append({
            "user_id": uid, "name": _name(person), "hours": round(hours, 2),
            "entries": sum(b["entries"] for b in days.values()), "drafts": sum(b["drafts"] for b in days.values()),
            "days_missing": missing, "days_partial": partial,
            "occupation": round(hours / (len(working) * capacity_day), 3) if working else None,
            "last_entry": max(days).isoformat() if days else None,
            "weeks": {k: round(v, 2) for k, v in by_week.items()},
        })
    people.sort(key=lambda p: (-p["hours"], key(p["name"])))
    daily_start = max(start, end - timedelta(days=DAILY_DAYS - 1))
    daily = []
    for i in range((end - daily_start).days + 1):
        d = daily_start + timedelta(days=i)
        daily.append({
            "date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], "workday": d.weekday() < 5,
            "elapsed": d <= last_day,
            "hours": {str(uid): round(per_day[(uid, d)]["hours"], 2) for uid in users if (uid, d) in per_day},
        })
    hours_total = sum(p["hours"] for p in people)
    expected = len(working) * len(people)
    missing = sum(p["days_missing"] for p in people)
    last_entry = max((p["last_entry"] for p in people if p["last_entry"]), default=None)
    return {
        **empty,
        "working_days": len(working), "hours_total": round(hours_total, 2), "hours_outside": round(outside, 2),
        "entries": sum(p["entries"] for p in people), "drafts": sum(p["drafts"] for p in people),
        "last_entry": last_entry, "expected": expected, "missing_days": missing,
        "completion": round(1 - missing / expected, 3) if expected else None,
        "hours_per_day": round(hours_total / expected, 2) if expected else None,
        "weeks": [{"key": k, "label": label} for k, label in sorted(weeks.items())],
        "people": people, "daily": daily,
    }


# ---------------------------------------------------------------------------
# Synthèse (faits réels, sans IA obligatoire)
# ---------------------------------------------------------------------------
def _titles(rows, limit=4) -> str:
    names = [r["title"] for r in rows[:limit]]
    return ", ".join(names) + (f" et {len(rows) - limit} autre(s)" if len(rows) > limit else "")


def build_brief(rows, today=None) -> dict:
    """Faits de pilotage tirés des lignes visibles : aucun état n'est inventé."""
    today = today or timezone.localdate()
    facts = []

    def fact(kind, text, items):
        facts.append({"kind": kind, "text": text, "rows": [r["id"] for r in items]})

    decisions = [r for r in rows if r["pending_decisions"]]
    if decisions:
        fact("decision", f"{len(decisions)} élément(s) attendent une décision : {_titles(decisions)}.", decisions)
    for r in [r for r in rows if r["blocked"] and r["status_key"] not in CLOSED][:5]:
        cause = next((a["text"] for a in r["alerts"] if a["kind"] in ("BLOCKER", "DEPENDENCY")), "")
        label = "Projet" if r["kind"] == "project" else "Activité"
        fact("blocker", f"{label} {r['title']} bloqué{'' if r['kind'] == 'project' else 'e'}"
             + (f" : {cause}." if cause else "."), [r])
    late = sorted([r for r in rows if r["late"]], key=lambda r: -r["days_late"])
    if late:
        worst = late[0]
        fact("late", f"{len(late)} échéance(s) dépassée(s) : {_titles(late)} "
             f"(retard maximal : {worst['days_late']} j sur {worst['title']}).", late)
    soon = [r for r in rows if r["due_soon"]]
    if soon:
        fact("deadline", f"{len(soon)} échéance(s) dans les {DUE_SOON_DAYS} prochains jours : {_titles(soon)}.", soon)
    risky = [r for r in rows if r["status_key"] not in CLOSED
             and any(a["severity"] in ("HIGH", "CRITICAL") for a in r["alerts"])]
    if risky:
        fact("risk", f"{len(risky)} élément(s) portent une alerte élevée ou critique : {_titles(risky)}.", risky)
    stale = [r for r in rows if r["stale"] and r["kind"] == "project"]
    if stale:
        fact("stale", f"{len(stale)} projet(s) sans mise à jour depuis {STALE_DAYS} jours : {_titles(stale)}.", stale)
    load = Counter()
    for r in rows:
        if r["status_key"] not in CLOSED:
            for owner in r["owners"]:
                load[owner["name"]] += 1
    if load:
        top = ", ".join(f"{name} ({count})" for name, count in load.most_common(3))
        fact("workload", f"Charge la plus élevée (éléments ouverts) : {top}.", [])
    week_end = today + timedelta(days=DUE_SOON_DAYS)
    priorities = sorted(
        [(i["due"], i["text"], r) for r in rows for i in r["next"] if i["due"] and i["due"] <= week_end.isoformat()],
        key=lambda t: t[0])
    if priorities:
        listing = " ; ".join(f"{text} ({r['title']}, {date.fromisoformat(due).strftime('%d/%m')})"
                             for due, text, r in priorities[:5])
        fact("priority", f"Priorités de la semaine : {listing}.", [r for _d, _t, r in priorities[:5]])
    if not facts:
        fact("ok", "Aucun retard, blocage ni décision en attente sur le périmètre affiché.", [])
    return {"generated_at": timezone.now().isoformat(), "facts": facts,
            "text": " ".join(f["text"] for f in facts), "source": "rules"}


def rewrite_brief_with_ai(brief) -> dict:
    """
    Reformulation facultative par l'IA DevFlow. L'IA ne reçoit que les faits
    calculés et ne peut rien y ajouter ; en cas d'échec le texte factuel reste.
    """
    from project.services.ai.base import AIMessage
    from project.services.ai.factory import get_ai_provider

    try:
        provider = get_ai_provider()
        if not provider.is_available():
            return brief
        response = provider.generate([
            AIMessage(role="system", content=(
                "Tu rédiges une note de pilotage pour une direction, en français, en 6 phrases au plus. "
                "Utilise exclusivement les faits fournis. N'ajoute aucun chiffre, nom, état, cause ou "
                "échéance absent de la liste. Pas de recommandation inventée.")),
            AIMessage(role="user", content="\n".join(f"- {f['text']}" for f in brief["facts"])),
        ], temperature=0.1, max_tokens=500)
        text = (response.text or "").strip()
    except Exception:  # fournisseur indisponible : la synthèse factuelle suffit
        return brief
    return {**brief, "text": text, "source": "ai"} if text else brief


# ---------------------------------------------------------------------------
# Export Excel « Direction » : même structure que le classeur historique
# ---------------------------------------------------------------------------
SHEET_NAME = "PROJET"
SECTION_TITLES = {PROJECTS: "SUIVI DES PROJETS - POLE DEVELOPPEMENT", TASKS: "SUIVI DES TACHES - POLE DEVELOPPEMENT"}
COMMON_HEADERS = ["INTERLOCUTEUR", "ACTIONS MENEES", "ACTIONS A VENIR", "ALERTE/DECISION", "Date de début",
                  "Date de fin prévue", "État d’avancement (%)", "STATUT"]
SECTION_HEADERS = {
    PROJECTS: ["ENTREPRISE", "PROJET", "PORTEUR DU PROJET", *COMMON_HEADERS],
    TASKS: ["ENTREPRISE", "TACHE / ACTIVITE", "PORTEUR", *COMMON_HEADERS],
}
COLUMN_WIDTHS = [23.3, 54.5, 24.7, 21.7, 62.7, 59.3, 34.3, 12.5, 14.8, 19.2, 12.0]
GENERATED_MENTION = "Généré automatiquement depuis DevFlow"
EMPTY_MENTION = "Aucun élément pour le périmètre et les filtres appliqués."
MAX_CELL_ITEMS = 60


def _bullets(items) -> str:
    texts = [i["text"] if isinstance(i, dict) else i for i in items]
    lines = [f"— {t}" for t in texts[:MAX_CELL_ITEMS]]
    if len(texts) > MAX_CELL_ITEMS:
        lines.append(f"(+ {len(texts) - MAX_CELL_ITEMS} autres dans DevFlow)")
    return "\n".join(lines)


def sheet_values(row) -> list:
    """Valeurs d'une ligne dans l'ordre des colonnes du classeur."""
    return [
        " / ".join(row["companies"]),
        row["title"],
        "\n".join(o["name"] for o in row["owners"]),
        "\n".join(row["contacts"]),
        _bullets(row["done"]),
        _bullets(row["next"]),
        "\n".join(a["text"] for a in row["alerts"]),
        date.fromisoformat(row["start"]) if row["start"] else None,
        date.fromisoformat(row["end"]) if row["end"] else None,
        row["progress"],
        row["sheet_status"],
    ]


def _row_height(values) -> float:
    lines = 1
    for value, width in zip(values, COLUMN_WIDTHS):
        if isinstance(value, str) and value:
            per_line = max(8, int(width * 1.15))
            lines = max(lines, sum(max(1, math.ceil(len(part) / per_line)) for part in value.split("\n")))
    return float(min(409, max(32, 15 * lines + 6)))


def export_xlsx(rows, *, user, scope_text, filter_lines, period=None, now=None, extra_info=None) -> bytes:
    """
    Classeur de suivi au format utilisé par la Direction : feuille ``PROJET``
    avec le bloc projets puis le bloc tâches, mêmes colonnes et intitulés.
    ``extra_info`` : lignes (libellé, valeur) ajoutées à la feuille « Informations ».
    """
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    now = timezone.localtime(now or timezone.now())
    font = "Aptos Narrow"
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    title_fill = PatternFill("solid", start_color="E97132", end_color="E97132")
    header_fill = PatternFill("solid", start_color="FBE3D6", end_color="FBE3D6")
    status_fill = PatternFill("solid", start_color="F2CEEF", end_color="F2CEEF")
    wrap_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    wrap_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    last_col = "K"

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.sheet_view.zoomScale = 75
    for index, width in enumerate(COLUMN_WIDTHS):
        ws.column_dimensions["ABCDEFGHIJK"[index]].width = width

    filters_text = " · ".join(filter_lines) if filter_lines else "aucun"
    exporter = _name(user) or "DevFlow"
    ws.merge_cells(f"A1:{last_col}1")
    period_text = f"saisies de temps du {period[0]:%d/%m/%Y} au {period[1]:%d/%m/%Y}" if period else ""
    ws["A1"] = (f"{GENERATED_MENTION} — le {now:%d/%m/%Y} à {now:%H:%M} — exporté par {exporter}\n"
                f"Périmètre : {scope_text}\nFiltres : {filters_text}"
                + (f" · Actions menées : {period_text}" if period_text else ""))
    ws["A1"].font = Font(name=font, size=10, italic=True, color="595959")
    ws["A1"].alignment = wrap_left
    ws.row_dimensions[1].height = 56.5

    status_ranges, progress_ranges = [], []
    cursor = 2
    first_header = None
    for section, kind in ((PROJECTS, "project"), (TASKS, "task")):
        section_rows = [r for r in rows if r["kind"] == kind]
        ws.merge_cells(f"A{cursor}:{last_col}{cursor}")
        cell = ws.cell(row=cursor, column=1, value=SECTION_TITLES[section])
        cell.font = Font(name=font, size=18, bold=True)
        cell.fill = title_fill
        cell.alignment = wrap_center
        ws.row_dimensions[cursor].height = 24
        header_row = cursor + 2
        first_header = first_header or header_row
        for col, label in enumerate(SECTION_HEADERS[section], start=1):
            cell = ws.cell(row=header_row, column=col, value=label)
            cell.font = Font(name=font, size=11, bold=True)
            cell.fill = header_fill
            cell.alignment = wrap_center
            cell.border = border
        ws.row_dimensions[header_row].height = 32
        cursor = header_row + 1
        first_data = cursor
        for item in section_rows:
            values = sheet_values(item)
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=cursor, column=col, value=value)
                cell.font = Font(name=font, size=11, bold=col in (1, 8, 9))
                cell.alignment = wrap_center if col >= 8 else wrap_left
                cell.border = border
                if col in (8, 9):
                    cell.number_format = "DD/MM/YYYY"
                elif col == 10:
                    cell.number_format = '0"%"'
                elif col == 11:
                    cell.fill = status_fill
            ws.row_dimensions[cursor].height = _row_height(values)
            cursor += 1
        if section_rows:
            status_ranges.append(f"K{first_data}:K{cursor - 1}")
            progress_ranges.append(f"J{first_data}:J{cursor - 1}")
            if section == PROJECTS:
                ws.auto_filter.ref = f"A{header_row}:{last_col}{cursor - 1}"
        else:
            ws.merge_cells(f"A{cursor}:{last_col}{cursor}")
            cell = ws.cell(row=cursor, column=1, value=EMPTY_MENTION)
            cell.font = Font(name=font, size=11, italic=True, color="595959")
            cell.alignment = wrap_left
            ws.row_dimensions[cursor].height = 24
            cursor += 1
        cursor += 1  # ligne vide entre les blocs

    if status_ranges:
        validation = DataValidation(type="list", formula1='"En cours,réalisé,suspendu,Annulé"', allow_blank=True)
        ws.add_data_validation(validation)
        for ref in status_ranges:
            validation.add(ref)
            for text, fill, color in (("suspendu", "FFEB9C", "9C5700"), ("réalisé", "C6EFCE", "006100"),
                                      ("Annulé", "FFC7CE", "9C0006"), ("En cours", "DDEBF7", "1F4E78")):
                ws.conditional_formatting.add(ref, CellIsRule(
                    operator="equal", formula=[f'"{text}"'],
                    fill=PatternFill("solid", start_color=fill, end_color=fill), font=Font(color=color)))
        for ref in progress_ranges:
            ws.conditional_formatting.add(ref, ColorScaleRule(
                start_type="num", start_value=0, start_color="FF0000", mid_type="num", mid_value=50,
                mid_color="FFFF00", end_type="num", end_value=100, end_color="00FF00"))

    ws.freeze_panes = ws.cell(row=first_header + 1, column=1)  # titres et en-tête figés
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{first_header}:{first_header}"
    ws.oddFooter.left.text = GENERATED_MENTION
    ws.oddFooter.right.text = "Page &P / &N"

    statuses = wb.create_sheet("Statut")
    for index, label in enumerate(("En cours", "suspendu", "réalisé", "Annulé"), start=1):
        statuses.cell(row=index, column=1, value=label)
    info = wb.create_sheet("Informations")
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 110
    for index, (label, value) in enumerate((
            ("Origine", GENERATED_MENTION),
            ("Date de génération", f"{now:%d/%m/%Y %H:%M}"),
            ("Exporté par", exporter),
            ("Périmètre appliqué", scope_text),
            ("Filtres appliqués", "\n".join(filter_lines) if filter_lines else "aucun"),
            ("Actions menées", f"Historique, tâches terminées et {period_text}" if period_text else "Historique et tâches terminées"),
            ("Projets", sum(1 for r in rows if r["kind"] == "project")),
            ("Tâches / activités", sum(1 for r in rows if r["kind"] == "task")),
            *(extra_info or ()),
    ), start=1):
        info.cell(row=index, column=1, value=label).font = Font(name=font, bold=True)
        info.cell(row=index, column=2, value=value).alignment = Alignment(wrap_text=True, vertical="top")

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Export Excel configuré : projets cochés, période, mode (bouton des Projets)
# ---------------------------------------------------------------------------
EXPORT_MODES = {
    "full": "Suivi complet des projets sélectionnés",
    "period": "Activités réalisées pendant la période",
}
# Mise en page : classeur de l'équipe (Portefeuille, Actions, Alertes…) ou feuille « PROJET » historique.
EXPORT_LAYOUTS = {
    "suivi": "Classeur de suivi (tableau de bord, portefeuille, actions, alertes, temps)",
    "direction": "Feuille Direction (format historique « PROJET »)",
}
DEFAULT_LAYOUT = "suivi"
MAX_EXPORT_PROJECTS = 500
MAX_EXPORT_YEARS = 5
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
          "octobre", "novembre", "décembre")
MAX_INFO_CHARS = 30000  # une cellule Excel accepte 32 767 caractères


def _month_end(year, month) -> date:
    return (date(year + month // 12, month % 12 + 1, 1)) - timedelta(days=1)


def _export_period(raw) -> tuple[date, date, str]:
    """Période demandée → (début, fin, libellé). Mois, trimestre, année ou dates libres."""
    if not isinstance(raw, dict):
        raise TrackingFilterError("Choisissez une période.")
    kind = raw.get("kind")
    if kind == "custom":
        start = _day(raw.get("start") or "", "date de début")
        end = _day(raw.get("end") or "", "date de fin")
        if not (2000 <= start.year <= 2100 and 2000 <= end.year <= 2100):
            raise TrackingFilterError("Les dates doivent être comprises entre 2000 et 2100.")
        if end < start:
            raise TrackingFilterError("La période se termine avant de commencer.")
        if end > date(start.year + MAX_EXPORT_YEARS, start.month, 1):
            raise TrackingFilterError(f"La période ne peut pas dépasser {MAX_EXPORT_YEARS} ans.")
        return start, end, f"du {start:%d/%m/%Y} au {end:%d/%m/%Y}"
    if kind not in ("month", "quarter", "year"):
        raise TrackingFilterError("Type de période invalide.")
    year = _int(raw.get("year"), "année", low=2000, high=2100)
    if kind == "year":
        return date(year, 1, 1), date(year, 12, 31), f"année {year}"
    if kind == "quarter":
        quarter = _int(raw.get("quarter"), "trimestre", low=1, high=4)
        return date(year, 3 * quarter - 2, 1), _month_end(year, 3 * quarter), f"T{quarter} {year}"
    month = _int(raw.get("month"), "mois", low=1, high=12)
    return date(year, month, 1), _month_end(year, month), f"{MONTHS[month - 1]} {year}"


def parse_export_request(data) -> dict:
    """Corps JSON du bouton d'export → ``{projects, mode, start, end, label}`` validés."""
    if not isinstance(data, dict):
        raise TrackingFilterError("Requête d'export invalide.")
    raw_ids = data.get("projects")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise TrackingFilterError("Sélectionnez au moins un projet.")
    ids = []
    for value in raw_ids:
        text = str(value).strip() if isinstance(value, (int, str)) and not isinstance(value, bool) else ""
        if not (text.isascii() and text.isdigit() and 0 < len(text) <= 12) or int(text) == 0:
            raise TrackingFilterError("Identifiant de projet invalide.")
        ids.append(int(text))
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_EXPORT_PROJECTS:
        raise TrackingFilterError(
            f"{len(ids)} projets sélectionnés : {MAX_EXPORT_PROJECTS} au maximum par fichier. "
            "Répartissez la sélection sur plusieurs exports.")
    mode = data.get("mode")
    if mode not in EXPORT_MODES:
        raise TrackingFilterError("Mode d'export invalide.")
    layout = data.get("layout") or DEFAULT_LAYOUT
    if layout not in EXPORT_LAYOUTS:
        raise TrackingFilterError("Mise en page d'export invalide.")
    start, end, label = _export_period(data.get("period"))
    return {"projects": ids, "mode": mode, "start": start, "end": end, "label": label, "layout": layout}


def _day_of(value):
    """Date (jour local) d'une valeur date ou date-heure."""
    if isinstance(value, datetime):
        return timezone.localdate(value) if timezone.is_aware(value) else value.date()
    return value


def activity_by_ref(project_ids, activity_ids, period=None) -> dict:
    """
    Activité de chaque ligne du suivi : ``{("P", projet) | ("T", activité): {"last": date, "count": int}}``.

    Une activité = tâche créée ou terminée, temps saisi, jalon atteint, entrée d'historique du suivi
    (mêmes rattachements que les lignes : tâches de 1er niveau d'un projet, activité et ses sous-tâches).
    ``count`` : activités comprises dans ``period`` (``(début, fin)``), 0 sans période.
    """
    project_ids, activity_ids = set(project_ids), set(activity_ids)
    stats: dict = defaultdict(lambda: {"last": None, "count": 0})

    def collect(queryset, ref_field, date_field, kind, is_datetime):
        refs = queryset.order_by().values(ref_field)
        for ref_id, last in refs.annotate(m=Max(date_field)).values_list(ref_field, "m"):
            day = _day_of(last)
            bucket = stats[(kind, ref_id)]
            if day and (bucket["last"] is None or day > bucket["last"]):
                bucket["last"] = day
        if period:
            lookup = f"{date_field}__date__range" if is_datetime else f"{date_field}__range"
            for ref_id, n in (queryset.filter(**{lookup: period}).order_by().values(ref_field)
                              .annotate(n=Count("id")).values_list(ref_field, "n")):
                stats[(kind, ref_id)]["count"] += n

    entries = dm.TimesheetEntry.objects.filter(hours__gt=0)
    tasks = dm.Task.objects.filter(is_archived=False)
    logs = dm.ActivityLog.objects.filter(metadata__source=SOURCE, metadata__kind="action_done")
    if project_ids:
        top = tasks.filter(project_id__in=project_ids, parent__isnull=True)
        collect(entries.filter(project_id__in=project_ids), "project_id", "entry_date", "P", False)
        collect(top, "project_id", "created_at", "P", True)
        collect(top.filter(completed_at__isnull=False), "project_id", "completed_at", "P", True)
        collect(dm.Milestone.objects.filter(project_id__in=project_ids, is_archived=False, status=dm.Milestone.Status.DONE)
                .annotate(reached=Coalesce("completed_at", "due_date")), "project_id", "reached", "P", False)
        collect(logs.filter(project_id__in=project_ids, task__isnull=True), "project_id", "created_at", "P", True)
    if activity_ids:
        own, subs = tasks.filter(id__in=activity_ids), tasks.filter(parent_id__in=activity_ids)
        collect(entries.filter(task_id__in=activity_ids), "task_id", "entry_date", "T", False)
        collect(entries.filter(task__parent_id__in=activity_ids), "task__parent_id", "entry_date", "T", False)
        collect(own, "id", "created_at", "T", True)
        collect(own.filter(completed_at__isnull=False), "id", "completed_at", "T", True)
        collect(subs, "parent_id", "created_at", "T", True)
        collect(subs.filter(completed_at__isnull=False), "parent_id", "completed_at", "T", True)
        collect(logs.filter(task_id__in=activity_ids), "task_id", "created_at", "T", True)
    return dict(stats)


def exportable_projects(scope, user, workspace_id=None, period=None) -> list[dict]:
    """
    Projets que l'utilisateur peut cocher : exactement ceux qui produisent des lignes
    dans le suivi (projets visibles, et projets d'accueil pour leurs activités visibles),
    avec leur dernière activité et, si ``period`` est donnée, le nombre d'activités sur la période.
    """
    if not scope["full"] and not scope["assigned"]:
        return []
    p_filter, t_filter = _scope_filters(scope, user)
    regular = dm.Project.objects.filter(p_filter, is_archived=False).exclude(category__code=CONTAINER_CATEGORY)
    hosted = dm.Task.objects.filter(t_filter, is_archived=False, parent__isnull=True, project__is_archived=False,
                                    project__category__code=CONTAINER_CATEGORY)
    if workspace_id is not None:
        regular, hosted = regular.filter(workspace_id=workspace_id), hosted.filter(workspace_id=workspace_id)
    regular_ids = set(regular.values_list("id", flat=True))
    activities = defaultdict(set)  # projet d'accueil → ses activités visibles
    for tid, pid in hosted.values_list("id", "project_id").distinct():
        activities[pid].add(tid)
    stats = activity_by_ref(regular_ids, {t for tids in activities.values() for t in tids}, period)

    def summary(pk):
        refs = [("T", t) for t in activities[pk]] if pk in activities else [("P", pk)]
        found = [stats[r] for r in refs if r in stats]
        last = max((b["last"] for b in found if b["last"]), default=None)
        return last, sum(b["count"] for b in found)

    projects = dm.Project.objects.filter(id__in=regular_ids | set(activities)).select_related("workspace")
    rows = []
    for p in projects.order_by("workspace__name", "name", "id"):
        last, count = summary(p.pk)
        rows.append({
            "id": p.pk, "name": p.name, "code": p.code or "",
            "workspace": {"id": p.workspace_id, "name": p.workspace.name},
            "status": p.status, "status_label": p.get_status_display(),
            "start_date": p.start_date.isoformat() if p.start_date else None,
            "target_date": p.target_date.isoformat() if p.target_date else None,
            "progress": p.progress_percent or 0,
            "is_activities": p.pk in activities, "activity_count": len(activities.get(p.pk, ())),
            "last_activity": last.isoformat() if last else None,
            "period_activity": count if period else None,
        })
    return rows


def _in_period(item, start, end) -> bool:
    return bool(item.get("date")) and start <= date.fromisoformat(item["date"]) <= end


def export_selection(scope, user, spec, projects, *, today=None, now=None) -> tuple[bytes, int]:
    """
    Classeur « Direction » (structure inchangée) pour les projets cochés.

    * ``full`` : toutes les lignes des projets cochés, quel que soit leur âge ; état à la
      date de fin (ou aujourd'hui si elle est à venir) ; saisies de temps de la période.
    * ``period`` : seules les lignes ayant une action menée pendant la période, et leurs
      actions menées limitées à la période.
    Retourne le fichier et le nombre de lignes exportées.
    """
    today = today or timezone.localdate()
    start, end, mode = spec["start"], spec["end"], spec["mode"]
    as_of = min(end, today)
    rows = build_rows(scope, user, selection=set(spec["projects"]), today=as_of, period=(start, end),
                      until=end, milestones=True)
    if mode == "period":
        # Projets actifs sur la période : action menée (tâche terminée, temps saisi, jalon, historique)
        # ou tâche créée pendant la période ; les actions menées sont limitées à la période.
        refs = {(("P" if r["kind"] == "project" else "T"), r["pk"]) for r in rows}
        stats = activity_by_ref({pk for kind, pk in refs if kind == "P"}, {pk for kind, pk in refs if kind == "T"},
                                (start, end))
        kept = []
        for row in rows:
            done = [i for i in row["done"] if _in_period(i, start, end)]
            ref = ("P" if row["kind"] == "project" else "T", row["pk"])
            if done or stats.get(ref, {}).get("count"):
                kept.append({**row, "done": done})
        rows = kept
    names = [p["name"] for p in projects]
    shown = ", ".join(names[:3]) + (f", … (+ {len(names) - 3})" if len(names) > 3 else "")
    layout = spec.get("layout") or DEFAULT_LAYOUT
    filter_lines = [
        f"Mode : {EXPORT_MODES[mode]}",
        f"Période : {spec['label']} ({start:%d/%m/%Y} → {end:%d/%m/%Y})",
        f"Indicateurs au {as_of:%d/%m/%Y}",
        f"Sélection : {len(names)} projet(s) — {shown}",
    ]
    listing = "\n".join(f"{p['name']} ({p['workspace']['name']})" for p in projects)
    if len(listing) > MAX_INFO_CHARS:
        listing = listing[:MAX_INFO_CHARS].rsplit("\n", 1)[0] + "\n(liste tronquée)"
    extra_info = [
        ("Mode d'export", EXPORT_MODES[mode] + (
            " : toutes les lignes des projets cochés, état à la date de fin."
            if mode == "full" else " : lignes actives sur la période (tâche créée ou terminée, temps saisi, "
                                    "jalon atteint, historique) ; actions menées limitées à la période.")),
        ("Période", f"{spec['label']} — du {start:%d/%m/%Y} au {end:%d/%m/%Y}"),
        ("Indicateurs calculés au", f"{as_of:%d/%m/%Y}"),
        ("Projets sélectionnés", len(names)),
        ("Sélection", listing),
        ("Lignes exportées", len(rows)),
        ("À savoir", "Actions menées datées par leur réalisation (tâches, jalons, saisies de temps) ou par leur "
                     "enregistrement dans DevFlow (historique importé). Avancement, statut, risques et décisions : "
                     "valeurs connues à la date d'export."),
    ]
    if layout == "direction":
        content = export_xlsx(rows, user=user, scope_text=scope_label(scope), filter_lines=filter_lines,
                              period=(start, end), now=now, extra_info=extra_info)
    else:
        from project.services import tracking_workbook as workbook

        time = time_summary(scope, user, rows, (start, end), today=as_of)
        content = workbook.export_workbook(
            rows, user=user, scope_text=scope_label(scope), filter_lines=filter_lines, period=(start, end),
            time=time, entries=workbook.time_entries(scope, user, rows, (start, end)), now=now, today=as_of,
            extra_info=extra_info)
    return content, len(rows)


# ---------------------------------------------------------------------------
# Export PDF (rapports hebdomadaire, mensuel, Direction)
# ---------------------------------------------------------------------------
REPORTS = {
    "direction": {"title": "Rapport Direction", "days": None},
    "weekly": {"title": "Rapport hebdomadaire", "days": 7},
    "monthly": {"title": "Rapport mensuel", "days": 30},
}


def _fr(day) -> str:
    return date.fromisoformat(day).strftime("%d/%m/%Y") if day else "—"


def report_rows(rows, variant, today=None) -> list[dict]:
    """
    Rapport Direction : toutes les lignes. Rapports périodiques : uniquement les
    lignes actives sur la période (action réalisée, échéance, retard ou alerte).
    """
    days = REPORTS[variant]["days"]
    if days is None:
        return list(rows)
    today = today or timezone.localdate()
    since, until = (today - timedelta(days=days)).isoformat(), (today + timedelta(days=days)).isoformat()
    kept = []
    for row in rows:
        recent = [i for i in row["done"] if i["date"] and i["date"] >= since]
        ahead = [i for i in row["next"] if i["late"] or (i["due"] and i["due"] <= until)]
        active = row["status_key"] not in CLOSED
        if recent or ahead or (active and (row["late"] or row["alerts"] or (row["end"] and row["end"] <= until))):
            kept.append({**row, "done": recent, "next": ahead or (row["next"] if active else [])})
    return kept


def export_pdf(rows, *, user, scope_text, filter_lines, variant="direction", now=None) -> bytes:
    from weasyprint import HTML

    now = timezone.localtime(now or timezone.now())
    spec = REPORTS[variant]
    rows = report_rows(rows, variant, now.date())
    kpis = summarize(rows, now.date())["kpis"]
    brief = build_brief(rows, now.date())
    period = ""
    if spec["days"]:
        period = (f"Période : {(now.date() - timedelta(days=spec['days'])):%d/%m/%Y} → "
                  f"{(now.date() + timedelta(days=spec['days'])):%d/%m/%Y}")

    def items(values, limit=8):
        texts = [escape(v["text"]) for v in values[:limit]]
        more = f"<li class='more'>+ {len(values) - limit} autre(s)</li>" if len(values) > limit else ""
        return f"<ul>{''.join(f'<li>{t}</li>' for t in texts)}{more}</ul>" if texts else "—"

    def table(kind, title, column):
        section = [r for r in rows if r["kind"] == kind]
        if not section:
            return f"<h2>{title}</h2><p class='empty'>{EMPTY_MENTION}</p>"
        body = []
        for r in section:
            flags = "".join([
                f"<span class='tag late'>Retard {r['days_late']} j</span>" if r["late"] else "",
                "<span class='tag block'>Bloqué</span>" if r["blocked"] else ""])
            alerts = "".join(f"<li><b>{escape(a['kind_label'])}</b> — {escape(a['text'])}</li>" for a in r["alerts"])
            body.append(
                f"<tr><td>{escape(' / '.join(r['companies'])) or '—'}</td>"
                f"<td><b>{escape(r['title'])}</b>{flags}</td>"
                f"<td>{'<br>'.join(escape(o['name']) for o in r['owners']) or '—'}</td>"
                f"<td>{items(r['done'])}</td><td>{items(r['next'])}</td>"
                f"<td>{f'<ul>{alerts}</ul>' if alerts else '—'}</td>"
                f"<td class='c'>{_fr(r['start'])}<br>{_fr(r['end'])}</td>"
                f"<td class='c'>{r['progress']} %</td><td class='c s-{r['status_key']}'>{escape(r['sheet_status'])}</td></tr>")
        return (f"<h2>{title} ({len(section)})</h2><table><thead><tr><th>Entreprise</th><th>{column}</th>"
                "<th>Porteur</th><th>Actions menées</th><th>Actions à venir</th><th>Alertes / décisions</th>"
                "<th>Début<br>Échéance</th><th>Avanc.</th><th>Statut</th></tr></thead>"
                f"<tbody>{''.join(body)}</tbody></table>")

    cards = "".join(f"<div class='kpi'><b>{value}</b><span>{label}</span></div>" for label, value in (
        ("Projets actifs", kpis["projects_active"]), ("Réalisés", kpis["projects_done"]),
        ("Suspendus", kpis["projects_suspended"]), ("En retard", kpis["projects_late"]),
        ("Échéances proches", kpis["due_soon"]), ("Avancement moyen", f"{kpis['progress_avg']} %"),
        ("Bloqués", kpis["projects_blocked"]), ("Décisions en attente", kpis["pending_decisions"]),
        ("Tâches ouvertes", kpis["tasks_open"]), ("Tâches en retard", kpis["tasks_late"])))
    facts = "".join(f"<li>{escape(f['text'])}</li>" for f in brief["facts"])
    html = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><style>
@page {{ size: A4 landscape; margin: 12mm 10mm 14mm;
  @bottom-left {{ content: "{GENERATED_MENTION}"; font-size: 7.5pt; color: #777; }}
  @bottom-right {{ content: "Page " counter(page) " / " counter(pages); font-size: 7.5pt; color: #777; }} }}
body {{ font-family: Helvetica, Arial, sans-serif; font-size: 8pt; color: #1f2933; }}
h1 {{ font-size: 16pt; margin: 0 0 2pt; }} h2 {{ font-size: 11pt; margin: 12pt 0 4pt; color: #b4530f; }}
.meta {{ color: #555; margin: 0 0 8pt; }}
.kpis {{ display: flex; flex-wrap: wrap; gap: 5pt; margin: 6pt 0; }}
.kpi {{ border: 0.5pt solid #d6d9de; border-radius: 4pt; padding: 4pt 7pt; min-width: 68pt; }}
.kpi b {{ display: block; font-size: 12pt; }} .kpi span {{ color: #555; font-size: 7pt; }}
table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
th {{ background: #fbe3d6; text-align: left; }} th, td {{ border: 0.5pt solid #c9cdd3; padding: 3pt 4pt; vertical-align: top; }}
td.c, th.c {{ text-align: center; }} ul {{ margin: 0; padding-left: 9pt; }} li.more {{ list-style: none; color: #777; }}
tr {{ page-break-inside: avoid; }} thead {{ display: table-header-group; }}
.tag {{ display: inline-block; margin-left: 4pt; padding: 0 3pt; border-radius: 3pt; font-size: 6.5pt; }}
.late {{ background: #ffc7ce; color: #9c0006; }} .block {{ background: #ffeb9c; color: #9c5700; }}
.s-realise {{ background: #c6efce; }} .s-suspendu {{ background: #ffeb9c; }} .s-annule {{ background: #ffc7ce; }}
.empty {{ color: #777; font-style: italic; }}
col.w1 {{ width: 8%; }} col.w2 {{ width: 15%; }}
</style></head><body>
<h1>Suivi Pôle Développement — {spec['title']}</h1>
<p class="meta">{GENERATED_MENTION} le {now:%d/%m/%Y} à {now:%H:%M} par {escape(_name(user) or 'DevFlow')}<br>
Périmètre : {escape(scope_text)} · Filtres : {escape(' · '.join(filter_lines) if filter_lines else 'aucun')}
{('<br>' + period) if period else ''}</p>
<div class="kpis">{cards}</div>
<h2>Points d'attention</h2><ul>{facts}</ul>
{table('project', 'Projets', 'Projet')}
{table('task', 'Tâches / activités', 'Tâche / activité')}
</body></html>"""
    out = io.BytesIO()
    HTML(string=html).write_pdf(target=out)
    return out.getvalue()
