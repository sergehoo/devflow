"""
Collecte de tickets SANS API côté application : formulaire existant (SDK JS),
widget « Signaler un problème » (balise script) et formulaire public hébergé
(``/support/app/<slug>/``). Même cœur de création que l'API, la saisie et l'e-mail
(``ticketing._create``) : numérotation, SLA, routage, notifications, webhooks.

Sécurité (aucun secret dans le navigateur) :
* **clé publique** ``dfp_…`` limitée à la soumission : elle identifie l'application,
  ne donne aucun accès en lecture et peut être renouvelée ;
* **jeton de formulaire** signé (``TimestampSigner``) délivré à l'affichage : âge
  minimum (3 s, anti-robot), maximum (2 h), usage unique (anti-rejeu) ;
* **origine** : formulaire existant et widget uniquement depuis les domaines
  autorisés (contrôle serveur de l'en-tête ``Origin`` — CORS seul ne protège pas) ;
* **anti-abus** : champ piège, débits par IP et par application, quota journalier
  existant, doublons (même déclarant + même objet sous 30 min → référence existante) ;
* **suivi** (formulaires et demandes reçues par e-mail) : référence + code remis une
  seule fois (empreinte SHA-256 stockée) ; seul le fil PUBLIC est consultable et le
  déclarant peut y répondre ; codes erronés limités par IP.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import uuid
from collections import defaultdict
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from project import models as dm
from project.services import ticketing as svc

logger = logging.getLogger("devflow.ticketing")
T = dm.Ticket
MODES = ("api", "form", "widget", "hosted")
BROWSER_MODES = ("form", "widget", "hosted")
SOURCE = {"form": T.Source.FORM, "widget": T.Source.WIDGET, "hosted": T.Source.PORTAL}
MODE_LABELS = {"api": "API REST", "form": "Formulaire existant", "widget": "Widget intégré", "hosted": "Formulaire public hébergé"}
TOKEN_SALT = "devflow.ticketing.public-form"
TOKEN_MIN_AGE, TOKEN_MAX_AGE = 3, 2 * 3600
MAX_FILES = 3
IP_WINDOW, IP_MAX = 600, 5            # soumissions par IP et par application / 10 min
IP_DAY_MAX = 30                       # soumissions par IP, toutes applications / 24 h
TRACK_WINDOW = 600
TRACK_FAILURES, TRACK_IP_FAILURES = 10, 50  # codes erronés par IP / 10 min : sur une référence, au total
TRACK_TICKET_MAX = 120                # consultations valides (et téléchargements) par ticket / 10 min
REPLY_MAX = 10                        # réponses par ticket / 10 min
DUPLICATE_WINDOW = timedelta(minutes=30)


class PublicIntakeError(Exception):
    def __init__(self, message: str, status: int = 400, *, record: str = ""):
        super().__init__(message)
        self.message, self.status, self.record = message, status, record


# ─── Configuration de l'application ─────────────────────────────────────────

def modes(app: dm.ExternalApplication) -> dict:
    current = app.collection_modes or {}
    return {m: bool(current.get(m, m == "api")) for m in MODES}


def new_public_key() -> str:
    return f"dfp_{secrets.token_urlsafe(24)}"


def ensure_public_identity(app: dm.ExternalApplication) -> None:
    """Clé publique et adresse du formulaire attribuées au premier mode navigateur activé."""
    from django.utils.text import slugify

    if not app.public_key:
        app.public_key = new_public_key()
    if not app.public_slug:
        base = (slugify(f"{app.code}-{app.workspace_id}") or "app")[:70]
        slug, n = base, 1
        while dm.ExternalApplication.objects.filter(public_slug=slug).exclude(pk=app.pk).exists():
            n += 1
            slug = f"{base}-{n}"
        app.public_slug = slug


def normalize_origin(value: str) -> str | None:
    """``https://app.exemple.com[:port]`` (schéma + hôte), sinon ``None``."""
    parts = urlsplit((value or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/") or parts.query:
        return None
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname.lower()}{port}"


def origin_allowed(app: dm.ExternalApplication, origin: str) -> bool:
    origin = normalize_origin(origin or "")
    return bool(origin) and origin in {normalize_origin(o) for o in (app.allowed_origins or [])}


def record_error(app: dm.ExternalApplication, mode: str, reason: str) -> None:
    """Dernière erreur du canal (sans donnée personnelle), affichée dans « Modes de collecte »."""
    config = dict(app.config or {})
    errors = dict(config.get("intake_errors") or {})
    errors[mode] = {"at": timezone.now().isoformat(), "reason": reason[:200]}
    config["intake_errors"] = errors
    dm.ExternalApplication.objects.filter(pk=app.pk).update(config=config)


def app_for_key(public_key: str) -> dm.ExternalApplication | None:
    if not public_key or not public_key.startswith("dfp_") or len(public_key) > 48:
        return None
    return dm.ExternalApplication.objects.select_related("workspace").filter(public_key=public_key).first()


# ─── Jeton de formulaire ────────────────────────────────────────────────────

def issue_form_token(app: dm.ExternalApplication, mode: str) -> str:
    return signing.TimestampSigner(salt=TOKEN_SALT).sign(f"{app.pk}:{mode}:{uuid.uuid4().hex}")


def check_form_token(app: dm.ExternalApplication, mode: str, token: str) -> None:
    signer = signing.TimestampSigner(salt=TOKEN_SALT)
    try:
        value, issued = signer.unsign(token or "", max_age=TOKEN_MAX_AGE), None
    except signing.SignatureExpired:
        raise PublicIntakeError("Formulaire expiré : rechargez la page.", 400, record="jeton expiré")
    except signing.BadSignature:
        raise PublicIntakeError("Formulaire invalide : rechargez la page.", 400, record="jeton invalide")
    app_id, token_mode, _ = (value.split(":") + ["", "", ""])[:3]
    if app_id != str(app.pk) or token_mode != mode:
        raise PublicIntakeError("Formulaire invalide : rechargez la page.", 400, record="jeton d'une autre application")
    try:
        issued = signing.b62_decode(token.split(":")[-2])
    except Exception:  # format inattendu : déjà couvert par unsign
        issued = None
    if issued is not None and timezone.now().timestamp() - issued < TOKEN_MIN_AGE:
        raise PublicIntakeError("Envoi trop rapide : relisez votre signalement puis réessayez.", 400, record="envoi trop rapide (robot ?)")
    if not cache.add(f"ticketing:public:token:{hashlib.sha256(token.encode()).hexdigest()}", 1, TOKEN_MAX_AGE + 60):
        raise PublicIntakeError("Ce formulaire a déjà été envoyé.", 409, record="jeton réutilisé")


# ─── Débits ─────────────────────────────────────────────────────────────────

def _hit(key: str, window: int) -> int:
    cache.add(key, 0, window)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        return 1


def _ip_hash(ip: str) -> str:
    return hashlib.sha256(f"devflow-public:{ip}".encode()).hexdigest()[:24]


# ─── Soumission ─────────────────────────────────────────────────────────────

def _clean(value, limit: int) -> str:
    return re.sub(r"[ \t]+\n", "\n", strip_tags(str(value or ""))).strip()[:limit]


def check_mode(app: dm.ExternalApplication, mode: str, origin: str) -> None:
    if mode not in BROWSER_MODES:
        raise PublicIntakeError("Mode de collecte inconnu.", 400)
    if not app.is_active or not modes(app)[mode]:
        raise PublicIntakeError("Ce formulaire n'est pas disponible.", 404, record="mode désactivé")
    if mode == "form" and not origin_allowed(app, origin):
        raise PublicIntakeError("Origine non autorisée pour cette application.", 403, record=f"origine refusée : {normalize_origin(origin) or 'absente'}")


def submit(app: dm.ExternalApplication, mode: str, data, files=(), *, ip: str, origin: str = "") -> dict:
    """
    Crée le ticket (ou renvoie la référence d'un doublon récent). ``data`` : QueryDict / dict.
    Renvoie ``{"reference", "status", "created", "tracking_code"?}`` — le code de suivi n'est
    remis qu'à la création (seule son empreinte est conservée).
    """
    check_mode(app, mode, origin)
    if (data.get("website") or "").strip():  # champ piège invisible pour un humain
        raise PublicIntakeError("Envoi refusé.", 400, record="champ piège rempli")
    if _hit(f"ticketing:public:ip:{app.pk}:{_ip_hash(ip)}", IP_WINDOW) > IP_MAX or \
            _hit(f"ticketing:public:ipday:{_ip_hash(ip)}", 86400) > IP_DAY_MAX:
        raise PublicIntakeError("Trop de signalements envoyés : réessayez plus tard.", 429, record="débit IP dépassé")
    check_form_token(app, mode, data.get("form_token") or "")

    title = _clean(data.get("title"), 200)
    description = _clean(data.get("description"), 10_000)
    if len(title) < 5:
        raise PublicIntakeError("Objet trop court (5 caractères minimum).", 400)
    email = (data.get("email") or "").strip()[:254]
    if email:
        try:
            validate_email(email)
        except DjangoValidationError:
            raise PublicIntakeError("Adresse e-mail invalide.", 400)
    if mode == "hosted" and not email:
        raise PublicIntakeError("Indiquez votre adresse e-mail pour être tenu informé.", 400)
    category = data.get("category") if data.get("category") in T.Category.values else T.Category.BUG
    severity = data.get("impact") if data.get("impact") in T.Severity.values else T.Severity.MINOR
    files = list(files)
    if len(files) > MAX_FILES:
        raise PublicIntakeError(f"{MAX_FILES} fichiers maximum.", 400)
    for upload in files:
        try:
            svc.validate_upload(upload, app.max_attachment_mb)
        except svc.TicketError as exc:
            raise PublicIntakeError(str(exc), 400)

    reporter_key = email.lower() or f"ip:{_ip_hash(ip)}"
    duplicate = T.objects.filter(
        application=app, status__in=T.OPEN_STATUSES, created_at__gte=timezone.now() - DUPLICATE_WINDOW,
        title__iexact=title, reporter_external_id=reporter_key[:120],
    ).order_by("-created_at").first()
    if duplicate:
        return {"reference": duplicate.reference, "status": duplicate.get_status_display(), "created": False}
    if T.objects.filter(application=app, created_at__gte=timezone.now() - timedelta(days=1)).count() >= app.daily_ticket_quota:
        raise PublicIntakeError("Le support ne peut pas recevoir de nouveau signalement aujourd'hui.", 429, record="quota journalier atteint")

    values = {
        "external_id": f"{mode}-{uuid.uuid4().hex[:20]}", "reporter_external_id": reporter_key[:120],
        "reporter_name": _clean(data.get("name"), 150), "reporter_email": email, "title": title, "description": description,
        "category": category, "severity": severity, "url": svc.sanitize_url(data.get("page_url") or ""),
        "app_version": _clean(data.get("app_version"), 40),
        "metadata": svc.bounded_metadata({"channel": mode, "language": _clean(data.get("language"), 20),
                                           "viewport": _clean(data.get("viewport"), 20)}),
    }
    ticket = svc._create(app, values, files=files, source=SOURCE[mode], origin="PUBLIC",
                         actor_label=values["reporter_name"] or MODE_LABELS[mode], attach_external=values["reporter_name"] or "Déclarant")
    code = issue_tracking_code(ticket)
    logger.info("public intake: ticket %s created via %s for app %s", ticket.reference, mode, app.pk)
    return {"reference": ticket.reference, "status": ticket.get_status_display(), "created": True, "tracking_code": code}


# ─── Suivi par le déclarant ─────────────────────────────────────────────────

def issue_tracking_code(ticket, size: int = 9) -> str:
    """Nouveau code de suivi : remis une seule fois, seule son empreinte est conservée."""
    code = secrets.token_urlsafe(size)
    ticket.public_token_hash = hashlib.sha256(code.encode()).hexdigest()
    T.objects.filter(pk=ticket.pk).update(public_token_hash=ticket.public_token_hash)
    return code


def tracking_url() -> str:
    """Page de suivi des demandes reçues par e-mail ; vide sans ``SITE_URL`` (aucune adresse publique devinée)."""
    base = (getattr(settings, "SITE_URL", "") or "").strip().rstrip("/")
    return f"{base}{reverse('support_email_tracking')}" if base.startswith(("https://", "http://")) else ""


def tracking_ticket(reference: str, code: str, *, ip: str, app=None, action: str = "track"):
    """
    Ticket désigné par ``reference`` ET ``code`` : le code n'ouvre que ce ticket, même si un autre
    workspace possède la même référence. ``app`` absent : demandes reçues par e-mail.

    Seuls les ÉCHECS sont comptés par IP (tout un bureau partage souvent la même) ; les
    consultations valides ont un plafond large, par ticket.
    """
    reference, code = (reference or "").strip().upper(), (code or "").strip()
    scope = hashlib.sha256(reference.encode()).hexdigest()[:16]
    failures = ((f"ticketing:public:trackfail:{_ip_hash(ip)}:{scope}", TRACK_FAILURES), (f"ticketing:public:trackfail:{_ip_hash(ip)}", TRACK_IP_FAILURES))
    if any((cache.get(key) or 0) >= limit for key, limit in failures):
        raise PublicIntakeError("Trop de tentatives : réessayez dans quelques minutes.", 429)
    ticket = None
    if reference and code and len(reference) <= 20 and len(code) <= 128 and "\x00" not in reference:
        tickets = T.objects.filter(reference=reference, public_token_hash=hashlib.sha256(code.encode()).hexdigest(),
                                   application__status=dm.ExternalApplication.Status.ACTIVE)
        tickets = tickets.filter(source=T.Source.EMAIL, mailbox__is_active=True) if app is None else \
            tickets.filter(application=app, source__in=SOURCE.values())
        ticket = tickets.select_related("application", "workspace", "team", "mailbox").first()
    if ticket is None:
        for key, _limit in failures:
            _hit(key, TRACK_WINDOW)
        raise PublicIntakeError("Référence ou code de suivi incorrect.", 404)
    if _hit(f"ticketing:public:view:{action}:{ticket.pk}", TRACK_WINDOW) > TRACK_TICKET_MAX:
        raise PublicIntakeError("Trop de consultations de ce ticket : réessayez dans quelques minutes.", 429)
    return ticket


def reply_limit_mb(ticket) -> int:
    limits = [ticket.application.max_attachment_mb, int(getattr(settings, "TICKET_MAX_ATTACHMENT_MB", 20))]
    return min(limits + ([ticket.mailbox.max_attachment_mb] if ticket.mailbox_id else []))


def tracking_attachment(ticket, attachment_id: int) -> dm.TicketAttachment:
    attachment = svc.public_attachments(ticket).filter(pk=attachment_id).first()
    if attachment is None:
        raise PublicIntakeError("Pièce jointe indisponible.", 404)
    return attachment


@transaction.atomic
def add_reply(ticket, body: str, files):
    """Réponse du déclarant depuis la page de suivi (ticket déjà autorisé par ``tracking_ticket``)."""
    ticket = T.objects.select_for_update(of=("self",)).select_related("application", "workspace", "team", "mailbox").filter(
        pk=ticket.pk, public_token_hash=ticket.public_token_hash).first()
    if ticket is None:  # code renouvelé ou effacé entre-temps
        raise PublicIntakeError("Référence ou code de suivi incorrect.", 404)
    if not can_reply(ticket):
        raise PublicIntakeError("Ce ticket est clôturé. Contactez le support pour une nouvelle demande.", 409)
    files = list(files)
    if len(files) > MAX_FILES:
        raise PublicIntakeError(f"{MAX_FILES} fichiers maximum.", 400)
    limit = reply_limit_mb(ticket)
    try:
        for upload in files:
            svc.validate_upload(upload, limit)
        if _hit(f"ticketing:public:reply:{ticket.pk}", TRACK_WINDOW) > REPLY_MAX:
            raise PublicIntakeError("Trop de réponses : réessayez dans quelques minutes.", 429)
        svc.add_comment(ticket, body=body, visibility="PUBLIC", files=files, origin="PUBLIC",
                        external={"id": ticket.reporter_external_id or str(ticket.pk), "name": ticket.reporter_name or "Déclarant"})
    except svc.TicketError as exc:
        raise PublicIntakeError(str(exc), exc.status) from exc
    return ticket


def can_reply(ticket) -> bool:
    return ticket.status not in (T.Status.CLOSED, T.Status.CANCELLED)


def _author(ticket, comment) -> str:
    """« Vous », « Support » ou nom d'une personne en copie ; jamais le nom d'un agent."""
    if comment.author_id:
        return "Vous" if comment.author_id in (ticket.reporter_user_id, ticket.created_by_id) else "Support"
    if not comment.author_external_id:  # note automatique (tâche liée terminée)
        return "Support"
    mine = {ticket.reporter_external_id.lower(), ticket.reporter_email.lower(), str(ticket.pk)}
    return "Vous" if comment.author_external_id.lower() in mine else comment.author_external_name or "Autre participant"


EVENT_LABELS = {"created": "Demande enregistrée", "assigned": "Prise en charge affectée", "status_changed": "Statut modifié",
                "attachment_added": "Pièce jointe ajoutée", "updated": "Demande mise à jour"}


def tracking_details(ticket) -> dict:
    """Fil PUBLIC du ticket : ni note interne, ni agent, ni motif, ni priorité."""
    files = defaultdict(list)
    for att in svc.public_attachments(ticket).order_by("created_at", "pk"):
        files[att.comment_id].append({"id": att.pk, "name": att.original_name, "size": att.size})
    events = []
    for event in ticket.events.filter(is_public=True, action__in=EVENT_LABELS).order_by("created_at", "pk"):
        label = EVENT_LABELS[event.action]
        if event.action == "status_changed":
            label += f" : {dict(T.Status.choices).get((event.new_value or {}).get('status'), 'mis à jour')}"
        events.append({"label": label, "created_at": event.created_at})
    return {
        "reference": ticket.reference, "title": ticket.title, "status": ticket.status, "status_label": ticket.get_status_display(),
        "created_at": ticket.created_at, "updated_at": ticket.updated_at, "files": files[None], "events": events,
        "messages": [{"from": _author(ticket, c), "body": c.body, "created_at": c.created_at, "files": files[c.pk]}
                     for c in ticket.comments.filter(visibility="PUBLIC").order_by("created_at", "pk")],
        "max_attachment_mb": reply_limit_mb(ticket), "can_reply": can_reply(ticket),
    }


# ─── Tableau de bord des canaux ─────────────────────────────────────────────

def channel_status(app: dm.ExternalApplication) -> dict:
    current = modes(app)
    errors = (app.config or {}).get("intake_errors") or {}
    sources = {"api": T.Source.API, **SOURCE}
    out = {}
    for mode in MODES:
        last = T.objects.filter(application=app, source=sources[mode]).order_by("-created_at").first()
        out[mode] = {
            "enabled": current[mode], "label": MODE_LABELS[mode],
            "last_ticket": {"id": last.pk, "reference": last.reference, "created_at": last.created_at.isoformat()} if last else None,
            "count_30d": T.objects.filter(application=app, source=sources[mode], created_at__gte=timezone.now() - timedelta(days=30)).count(),
            "last_error": errors.get(mode),
        }
    mailboxes = list(app.mailboxes.values("id", "address", "is_active", "last_success_at", "last_error"))
    last_mail = T.objects.filter(application=app, source=T.Source.EMAIL).order_by("-created_at").first()
    out["email"] = {
        "enabled": any(m["is_active"] for m in mailboxes), "label": "E-mail", "mailboxes": mailboxes,
        "last_ticket": {"id": last_mail.pk, "reference": last_mail.reference, "created_at": last_mail.created_at.isoformat()} if last_mail else None,
        "last_error": next(({"reason": m["last_error"]} for m in mailboxes if m["last_error"]), None),
    }
    return out
