"""
Ticketing multi-applications — API.

* Intégration (applications externes, ``/api/v1/integrations/tickets/``) :
  authentification par signature HMAC (recommandée) ou identifiants dédiés,
  jamais par session ; Idempotency-Key, quotas, rate limit, validation stricte.
* Interne (DevFlow, session + CSRF) : tickets, applications, routage, SLA,
  livraisons de webhooks, tableau de bord. Scoping workspace + RBAC + droits objet.
"""

from __future__ import annotations

import hmac
import logging
import re
import time
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.db.models import Avg, Count, F, Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.authentication import BaseAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, Throttled, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from project import models as dm
from project.api.pagination import FlexiblePagination
from project.api.permissions import IsWorkspaceMember, WorkspaceScopedViewSetMixin
from project.api.throttles import AIActionRateThrottle
from project.services import ticketing as svc
from project.services import ticketing_routing as routing
from project.services import ticketing_webhooks as hooks
from project.utils.workspaces import user_can_access_workspace

logger = logging.getLogger("devflow.ticketing")
T = dm.Ticket
MAX_SKEW_SECONDS = 300
MAX_FILES = 5


def _err(exc: svc.TicketError) -> Response:
    return Response({"detail": str(exc)}, status=exc.status)


def _name(user) -> str:
    return (user.get_full_name() or user.get_username()) if user else ""


def _same(given: str, expected: str) -> bool:
    """Comparaison à temps constant ; en octets pour qu'une valeur non ASCII soit refusée, jamais une erreur 500."""
    return hmac.compare_digest((given or "").encode("utf-8", "replace"), expected.encode())


def _digits(raw: str) -> bool:
    """Entier positif en chiffres ASCII (``str.isdigit`` seul accepte « ² », que ``int`` refuse)."""
    return bool(raw) and raw.isascii() and raw.isdigit() and len(raw) <= 12


def _fresh(timestamp: str) -> bool:
    """Horodatage Unix dans la fenêtre de tolérance."""
    return _digits(timestamp) and abs(time.time() - int(timestamp)) <= MAX_SKEW_SECONDS


def _int_param(request, name: str) -> int | None:
    """Paramètre d'URL entier facultatif ; 400 (et non 500) s'il est mal formé."""
    raw = request.query_params.get(name, "")
    if not raw:
        return None
    if not _digits(raw):
        raise ValidationError({name: "Identifiant invalide."})
    return int(raw)


# ═══ Limitation des échecs d'authentification ════════════════════════════════
# Par adresse IP cliente (et non par clé : un tiers pourrait sinon bloquer une
# intégration légitime en envoyant de fausses signatures avec sa clé publique).

def client_ip(request) -> str:
    """
    IP du client : l'entrée de ``X-Forwarded-For`` ajoutée par le dernier proxy de
    confiance (``TICKETING_TRUSTED_PROXIES``, 1 = Traefik / Dokploy), jamais la
    première, qu'un client peut écrire lui-même. Sans proxy : ``REMOTE_ADDR``.
    """
    meta = getattr(request, "META", {})
    proxies = int(getattr(settings, "TICKETING_TRUSTED_PROXIES", 1))
    hops = [h.strip() for h in meta.get("HTTP_X_FORWARDED_FOR", "").split(",") if h.strip()]
    if proxies > 0 and hops:
        return hops[-min(proxies, len(hops))][:64]
    return (meta.get("REMOTE_ADDR") or "unknown")[:64]


def _auth_failure_key(request) -> str:
    return f"ticketing:authfail:{client_ip(request)}"


def auth_blocked_for(request) -> int:
    """Secondes avant nouvel essai si l'IP a dépassé le seuil d'échecs, sinon 0."""
    limit = int(getattr(settings, "TICKETING_AUTH_FAILURE_LIMIT", 10))
    window = int(getattr(settings, "TICKETING_AUTH_FAILURE_WINDOW", 900))
    return window if (cache.get(_auth_failure_key(request)) or 0) >= limit else 0


def record_auth_failure(request, reason: str) -> None:
    window = int(getattr(settings, "TICKETING_AUTH_FAILURE_WINDOW", 900))
    key = _auth_failure_key(request)
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:  # clé expirée entre add et incr
        cache.set(key, 1, window)
        count = 1
    if count == int(getattr(settings, "TICKETING_AUTH_FAILURE_LIMIT", 10)):
        logger.warning("integration auth: %s blocked after %s failures (%s)", client_ip(request), count, reason)


# ═══ Authentification des applications ═══════════════════════════════════════

class ApplicationAuthentication(BaseAuthentication):
    """
    Signature HMAC (en-têtes ``X-DevFlow-App``, ``X-DevFlow-Timestamp``,
    ``X-DevFlow-Signature``) ou identifiants dédiés (``Authorization:
    DevFlowApp <key_id>:<secret>``) — serveur à serveur uniquement.
    """

    def authenticate(self, request):
        key_id = request.headers.get("X-DevFlow-App", "")
        secret_given = None
        auth = request.headers.get("Authorization", "")
        if not key_id and auth.startswith("DevFlowApp "):
            key_id, _, secret_given = auth[len("DevFlowApp "):].partition(":")
        if not key_id:
            return None
        wait = auth_blocked_for(request)
        if wait:
            raise Throttled(wait=wait, detail="Trop d'échecs d'authentification : réessayez plus tard.")
        try:
            return self._authenticate(request, key_id, secret_given)
        except AuthenticationFailed as exc:
            record_auth_failure(request, str(exc.detail))
            raise

    def _authenticate(self, request, key_id, secret_given):
        app = dm.ExternalApplication.objects.select_related("workspace").filter(key_id=key_id.strip()).first()
        if app is None:
            logger.warning("integration auth: unknown key %s", key_id[:20])
            raise AuthenticationFailed("Identifiants d'application invalides.")
        try:
            secret = svc.get_secret(app)
        except svc.SecretError:  # clé de chiffrement modifiée : refus propre, alerte dans les journaux
            logger.error("integration auth: unreadable secret for %s (TICKETING_ENCRYPTION_KEY ?)", app.key_id)
            raise AuthenticationFailed("Identifiants d'application invalides.")
        if secret_given is not None:
            if not _same(secret_given.strip(), secret):
                logger.warning("integration auth: bad secret for %s", app.key_id)
                raise AuthenticationFailed("Identifiants d'application invalides.")
        else:
            ts = request.headers.get("X-DevFlow-Timestamp", "")
            sig = request.headers.get("X-DevFlow-Signature", "").removeprefix("sha256=")
            if not _fresh(ts):
                raise AuthenticationFailed("Horodatage absent ou hors fenêtre (5 min).")
            expected = svc.signature(secret, ts, request.method, request.path, request._request.body)
            if not _same(sig, expected):
                logger.warning("integration auth: bad signature for %s", app.key_id)
                raise AuthenticationFailed("Signature invalide.")
            if not cache.add(f"ticketing:sig:{expected}", 1, MAX_SKEW_SECONDS * 2):
                raise AuthenticationFailed("Requête rejouée.")
        if not app.is_active:
            raise AuthenticationFailed("Application suspendue ou archivée.")
        return AnonymousUser(), app

    def authenticate_header(self, request):
        return 'DevFlowApp realm="integrations"'


class HasApplication(permissions.BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, dm.ExternalApplication)


class ApplicationRateThrottle(SimpleRateThrottle):
    """Débit par application (``rate_limit_per_minute``)."""

    scope = "ticketing_app"

    def get_rate(self):
        return "60/min"

    def allow_request(self, request, view):
        app = request.auth
        if isinstance(app, dm.ExternalApplication):
            self.num_requests, self.duration = app.rate_limit_per_minute, 60
        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        app = request.auth
        return f"throttle_ticketing_app_{app.pk}" if isinstance(app, dm.ExternalApplication) else None


EXTERNAL_ID = re.compile(r"^[A-Za-z0-9._:\-]{1,120}$")


class ReporterSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=120, required=False, allow_blank=True)
    name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)


class IntegrationTicketSerializer(serializers.Serializer):
    external_id = serializers.RegexField(EXTERNAL_ID, error_messages={"invalid": "Identifiant externe invalide (lettres, chiffres, . _ : -)."})
    title = serializers.CharField(min_length=3, max_length=200)
    description = serializers.CharField(max_length=20_000, required=False, allow_blank=True)
    category = serializers.ChoiceField(choices=T.Category.choices, required=False)
    severity = serializers.ChoiceField(choices=T.Severity.choices, required=False)
    reporter = ReporterSerializer(required=False)
    environment = serializers.CharField(max_length=40, required=False, allow_blank=True)
    app_version = serializers.CharField(max_length=40, required=False, allow_blank=True)
    url = serializers.URLField(max_length=500, required=False, allow_blank=True)
    metadata = serializers.DictField(required=False)

    def to_internal_value(self, data):
        if hasattr(data, "getlist"):  # multipart : champs JSON sérialisés en texte
            import json

            plain = {k: data.get(k) for k in data.keys() if k != "attachments"}
            for key in ("reporter", "metadata"):
                if isinstance(plain.get(key), str) and plain[key]:
                    try:
                        plain[key] = json.loads(plain[key])
                    except ValueError:
                        raise ValidationError({key: "JSON invalide."})
            data = plain
        return super().to_internal_value(data)


class IntegrationCommentSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=10_000)
    author = ReporterSerializer(required=False)


def _files(request):
    files = request.FILES.getlist("attachments")
    if len(files) > MAX_FILES:
        raise ValidationError({"attachments": f"{MAX_FILES} fichiers maximum par requête."})
    return files


class IntegrationBase(APIView):
    authentication_classes = [ApplicationAuthentication]
    permission_classes = [HasApplication]
    throttle_classes = [ApplicationRateThrottle]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def ticket(self, request, external_id):
        ticket = dm.Ticket.objects.filter(application=request.auth, external_id=external_id).first()
        if ticket is None:
            raise Http404
        return ticket


class IntegrationTicketListCreateView(IntegrationBase):
    """``GET`` (tickets de l'application, paginés) / ``POST`` (création idempotente)."""

    def get(self, request):
        qs = dm.Ticket.objects.filter(application=request.auth).order_by("-created_at")
        if request.query_params.get("reporter_id"):
            qs = qs.filter(reporter_external_id=request.query_params["reporter_id"])
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        paginator = FlexiblePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([svc.public_ticket(t) for t in page])

    def post(self, request):
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) > 120:
            return Response({"detail": "Idempotency-Key trop longue (120 caractères maximum)."}, status=400)
        serializer = IntegrationTicketSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            ticket, created = svc.create_from_integration(request.auth, serializer.validated_data, _files(request), key)
        except svc.TicketError as exc:
            return _err(exc)
        logger.info("integration ticket %s %s by %s", ticket.reference, "created" if created else "replayed", request.auth.key_id)
        body = {**svc.public_ticket(ticket), "duplicate": not created}
        return Response(body, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class IntegrationTicketDetailView(IntegrationBase):
    def get(self, request, external_id):
        return Response(svc.public_ticket(self.ticket(request, external_id), history=True))


class IntegrationTicketCommentView(IntegrationBase):
    def post(self, request, external_id):
        ticket = self.ticket(request, external_id)
        if ticket.status in (T.Status.CLOSED, T.Status.CANCELLED):
            return Response({"detail": "Ticket clôturé : créez un nouveau ticket."}, status=409)
        data = request.data
        if hasattr(data, "getlist"):
            import json

            try:
                author = json.loads(data["author"]) if data.get("author") else {}
            except ValueError:
                raise ValidationError({"author": "JSON invalide."})
            data = {"body": data.get("body", ""), "author": author}
        serializer = IntegrationCommentSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        try:
            comment = svc.add_comment(ticket, body=serializer.validated_data["body"], visibility="PUBLIC",
                                      external=serializer.validated_data.get("author") or {}, files=_files(request))
        except svc.TicketError as exc:
            return _err(exc)
        return Response(svc.public_comment(comment), status=status.HTTP_201_CREATED)


# ═══ API interne ══════════════════════════════════════════════════════════════

def _require_admin(user, workspace_id):
    if not svc.can_admin(user, workspace_id):
        raise PermissionDenied("Réservé aux administrateurs du support (ticket.admin).")


class _SameWorkspaceMixin:
    """Valide que les relations pointent vers le workspace de l'objet."""

    same_workspace_fields: tuple[str, ...] = ()

    def validate(self, attrs):
        ws = attrs.get("workspace") or getattr(self.instance, "workspace", None)
        if ws is None:
            raise ValidationError({"workspace": "Workspace requis."})
        for field in self.same_workspace_fields:
            value = attrs.get(field)
            values = value if isinstance(value, (list, tuple)) else [value]
            for obj in values:
                if obj is not None and getattr(obj, "workspace_id", ws.pk) != ws.pk:
                    raise ValidationError({field: "Doit appartenir au même workspace."})
        return attrs


class ExternalApplicationSerializer(_SameWorkspaceMixin, serializers.ModelSerializer):
    same_workspace_fields = ("project", "teams", "default_team", "sla_policy")
    open_tickets = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = dm.ExternalApplication
        fields = ["id", "workspace", "name", "code", "description", "project", "environment", "status", "teams", "default_team",
                  "sla_policy", "key_id", "secret_last4", "secret_rotated_at", "webhook_url", "webhook_events",
                  "rate_limit_per_minute", "daily_ticket_quota", "max_attachment_mb", "retention_days", "config",
                  "created_at", "open_tickets"]
        read_only_fields = ["key_id", "secret_last4", "secret_rotated_at", "created_at"]

    def validate_webhook_url(self, value):
        if value:
            try:
                hooks.check_destination(value)
            except hooks.UnsafeDestination as exc:
                raise ValidationError(str(exc))
        return value

    def validate_webhook_events(self, value):
        unknown = set(value or []) - set(hooks.EVENTS)
        if unknown:
            raise ValidationError(f"Événements inconnus : {', '.join(sorted(unknown))}.")
        return value

    def validate_rate_limit_per_minute(self, value):
        if not 1 <= value <= 600:
            raise ValidationError("Entre 1 et 600 requêtes par minute.")
        return value

    def validate_max_attachment_mb(self, value):
        if not 1 <= value <= 50:
            raise ValidationError("Entre 1 et 50 Mo.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        ws = attrs.get("workspace") or self.instance.workspace
        code = attrs.get("code")
        if code and dm.ExternalApplication.objects.filter(workspace=ws, code=code).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise ValidationError({"code": "Ce code est déjà utilisé dans le workspace."})
        return attrs


class ExternalApplicationViewSet(WorkspaceScopedViewSetMixin, viewsets.ModelViewSet):
    queryset = dm.ExternalApplication.objects.select_related("workspace", "project", "default_team").prefetch_related("teams")
    serializer_class = ExternalApplicationSerializer
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceMember]

    def get_queryset(self):
        from project.services.rbac import rbac_workspace_ids

        qs = super().get_queryset().annotate(open_tickets=Count("tickets", filter=Q(tickets__status__in=T.OPEN_STATUSES)))
        if not self.request.user.is_superuser:
            qs = qs.filter(workspace_id__in=rbac_workspace_ids(self.request.user, "ticket.view"))
        workspace_id = _int_param(self.request, "workspace")
        if workspace_id is not None:
            qs = qs.filter(workspace_id=workspace_id)
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ws = serializer.validated_data["workspace"]
        if not user_can_access_workspace(request.user, ws):
            raise PermissionDenied("Workspace inaccessible.")
        _require_admin(request.user, ws.pk)
        key_id, secret = svc.new_credentials()
        app = dm.ExternalApplication(key_id=key_id, created_by=request.user)
        svc.set_secret(app, secret)
        teams = serializer.validated_data.pop("teams", [])
        for k, v in serializer.validated_data.items():
            setattr(app, k, v)
        app.save()
        app.teams.set(teams)
        data = self.get_serializer(app).data
        return Response({**data, "secret": secret}, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        _require_admin(self.request.user, serializer.instance.workspace_id)
        if "workspace" in serializer.validated_data and serializer.validated_data["workspace"] != serializer.instance.workspace:
            raise ValidationError({"workspace": "Le workspace d'une application ne peut pas changer."})
        serializer.save()

    def perform_destroy(self, instance):
        _require_admin(self.request.user, instance.workspace_id)
        if instance.tickets.exists():
            raise ValidationError({"detail": "Des tickets sont rattachés : archivez l'application plutôt que de la supprimer."})
        instance.delete()

    @action(detail=True, methods=["post"], url_path="rotate-secret")
    def rotate_secret(self, request, pk=None):
        app = self.get_object()
        _require_admin(request.user, app.workspace_id)
        secret = svc.rotate_secret(app)
        return Response({"key_id": app.key_id, "secret": secret, "secret_last4": app.secret_last4})

    # ── Modes de collecte (API, formulaire existant, widget, formulaire public, e-mail) ──
    def _collection_payload(self, app):
        from project.services import ticketing_public as tp

        return {
            "modes": tp.modes(app), "public_key": app.public_key or "", "public_slug": app.public_slug or "",
            "allowed_origins": app.allowed_origins or [], "key_id": app.key_id, "channels": tp.channel_status(app),
            "hosted_path": f"/support/app/{app.public_slug}/" if app.public_slug else "",
        }

    @action(detail=True, methods=["get", "patch"])
    def collection(self, request, pk=None):
        from project.services import ticketing_public as tp

        app = self.get_object()
        _require_admin(request.user, app.workspace_id)
        if request.method == "PATCH":
            data = request.data
            if "modes" in data:
                given = data.get("modes") or {}
                if not isinstance(given, dict) or set(given) - set(tp.MODES):
                    raise ValidationError({"modes": "Modes attendus : api, form, widget, hosted."})
                app.collection_modes = {**tp.modes(app), **{k: bool(v) for k, v in given.items()}}
            if "allowed_origins" in data:
                raw = data.get("allowed_origins") or []
                if not isinstance(raw, list) or len(raw) > 20:
                    raise ValidationError({"allowed_origins": "Liste de 20 origines maximum."})
                cleaned = [tp.normalize_origin(str(o)) for o in raw if str(o).strip()]
                if None in cleaned:
                    raise ValidationError({"allowed_origins": "Origine invalide : schéma et domaine seulement (ex. https://app.exemple.com)."})
                app.allowed_origins = sorted(set(cleaned))
            if data.get("public_slug"):
                from django.utils.text import slugify

                slug = slugify(str(data["public_slug"]))[:80]
                if len(slug) < 3 or dm.ExternalApplication.objects.filter(public_slug=slug).exclude(pk=app.pk).exists():
                    raise ValidationError({"public_slug": "Adresse déjà utilisée ou trop courte."})
                app.public_slug = slug
            if any(tp.modes(app)[m] for m in tp.BROWSER_MODES):
                tp.ensure_public_identity(app)
            app.save(update_fields=["collection_modes", "allowed_origins", "public_slug", "public_key", "updated_at"])
            logger.info("collection modes updated for app %s by user %s", app.pk, request.user.pk)
        return Response(self._collection_payload(app))

    @action(detail=True, methods=["post"], url_path="collection/rotate-key")
    def rotate_public_key(self, request, pk=None):
        from project.services import ticketing_public as tp

        app = self.get_object()
        _require_admin(request.user, app.workspace_id)
        app.public_key = tp.new_public_key()
        app.save(update_fields=["public_key", "updated_at"])
        return Response(self._collection_payload(app))

    @action(detail=True, methods=["post"], url_path="collection/test")
    def test_collection(self, request, pk=None):
        """Contrôle de configuration d'un mode, sans créer de ticket."""
        from project.services import ticketing_public as tp

        app = self.get_object()
        _require_admin(request.user, app.workspace_id)
        mode = str(request.data.get("mode") or "")
        if mode not in tp.MODES:
            raise ValidationError({"mode": "Mode inconnu."})
        on = tp.modes(app)[mode]
        checks = [{"label": "Mode activé", "ok": on}, {"label": "Application active", "ok": app.is_active}]
        if mode == "api":
            checks.append({"label": "Identifiants HMAC configurés", "ok": bool(app.key_id and app.secret_encrypted)})
        else:
            checks.append({"label": "Clé publique attribuée", "ok": bool(app.public_key)})
            if mode in ("form", "widget"):
                checks.append({"label": "Domaines autorisés renseignés", "ok": bool(app.allowed_origins)})
            if mode in ("widget", "hosted"):
                checks.append({"label": "Adresse publique attribuée", "ok": bool(app.public_slug)})
            try:
                token = tp.issue_form_token(app, mode)
                signing_ok = token.count(":") >= 4
            except Exception:  # clé de signature indisponible
                signing_ok = False
            checks.append({"label": "Jeton de formulaire signé", "ok": signing_ok})
        return Response({"mode": mode, "ok": all(c["ok"] for c in checks), "checks": checks})

    @action(detail=True, methods=["get"])
    def deliveries(self, request, pk=None):
        app = self.get_object()
        rows = app.webhook_deliveries.select_related("ticket")[:50]
        return Response([{
            "id": d.pk, "event": d.event, "event_id": str(d.event_id), "status": d.status, "status_label": d.get_status_display(),
            "attempt": d.attempt, "response_status": d.response_status, "error": d.error, "ticket": d.ticket.reference if d.ticket_id else "",
            "next_attempt_at": d.next_attempt_at, "delivered_at": d.delivered_at, "created_at": d.created_at,
        } for d in rows])

    @action(detail=True, methods=["post"], url_path=r"deliveries/(?P<delivery_id>\d+)/retry")
    def retry_delivery(self, request, pk=None, delivery_id=None):
        app = self.get_object()
        _require_admin(request.user, app.workspace_id)
        delivery = app.webhook_deliveries.filter(pk=delivery_id).first()
        if delivery is None:
            raise Http404
        hooks.retry_now(delivery)
        return Response({"status": delivery.status})


DOMAIN_RE = re.compile(r"^@?[a-z0-9.-]+\.[a-z]{2,}$|^[^@\s]+@[a-z0-9.-]+\.[a-z]{2,}$")


def clean_sender_patterns(value) -> list[str]:
    """Adresses ou domaines (« client.com », « a@client.com »), normalisés."""
    if not isinstance(value, list) or len(value) > 200:
        raise ValidationError("Liste de domaines ou d'adresses (200 maximum).")
    out = set()
    for raw in value:
        item = str(raw).strip().lower()
        if item and not DOMAIN_RE.match(item):
            raise ValidationError(f"Entrée invalide : {item[:60]}")
        if item:
            out.add(item)
    return sorted(out)


class RoutingRuleSerializer(_SameWorkspaceMixin, serializers.ModelSerializer):
    same_workspace_fields = ("application", "team")

    class Meta:
        model = dm.TicketRoutingRule
        fields = ["id", "workspace", "name", "application", "category", "severity", "keywords", "senders", "team", "auto_assign",
                  "priority_override", "position", "is_active"]

    def validate_keywords(self, value):
        if not isinstance(value, list) or len(value) > 50:
            raise ValidationError("Liste de 50 mots-clés maximum.")
        out = []
        for raw in value:
            word = svc_one_line(str(raw).replace("\x00", ""))[:80]
            if not word:
                continue
            if len(routing.fold(word).rstrip("* ")) < 2:
                raise ValidationError(f"Mot-clé trop court : {word}")
            out.append(word)
        return list(dict.fromkeys(out))

    def validate_senders(self, value):
        return clean_sender_patterns(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("application") and attrs["application"].workspace_id != (attrs.get("workspace") or self.instance.workspace).pk:
            raise ValidationError({"application": "Doit appartenir au même workspace."})
        for field, choices in (("category", T.Category), ("severity", T.Severity), ("priority_override", T.Priority)):
            if attrs.get(field) and attrs[field] not in choices.values:
                raise ValidationError({field: "Valeur invalide."})
        return attrs


class SLAPolicySerializer(_SameWorkspaceMixin, serializers.ModelSerializer):
    same_workspace_fields = ("escalation_team",)

    class Meta:
        model = dm.TicketSLAPolicy
        fields = ["id", "workspace", "name", "is_default", "targets", "business_hours_only", "business_start", "business_end",
                  "business_days", "timezone", "warn_before_percent", "escalation_team", "auto_escalate"]

    def validate_targets(self, value):
        if not isinstance(value, dict):
            raise ValidationError("Objet attendu : {\"P1\": {\"first_response\": 30, \"resolution\": 240}, …}.")
        for prio, target in value.items():
            if prio not in T.Priority.values or not isinstance(target, dict):
                raise ValidationError(f"Priorité invalide : {prio}.")
            for key in ("first_response", "resolution"):
                if not isinstance(target.get(key), int) or not 1 <= target[key] <= 525_600:
                    raise ValidationError(f"{prio}.{key} : nombre de minutes entre 1 et 525 600.")
        return value

    def validate_business_days(self, value):
        if not isinstance(value, list) or not value or any(d not in range(7) for d in value):
            raise ValidationError("Liste de jours 0 (lundi) à 6 (dimanche).")
        return sorted(set(value))

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except Exception:
            raise ValidationError("Fuseau horaire inconnu.")
        return value

    def validate_warn_before_percent(self, value):
        if not 10 <= value <= 99:
            raise ValidationError("Entre 10 et 99 %.")
        return value


class _AdminConfigViewSet(WorkspaceScopedViewSetMixin, viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceMember]

    def get_queryset(self):
        from project.services.rbac import rbac_workspace_ids

        qs = super().get_queryset()
        if not self.request.user.is_superuser:
            qs = qs.filter(workspace_id__in=rbac_workspace_ids(self.request.user, "ticket.view"))
        workspace_id = _int_param(self.request, "workspace")
        if workspace_id is not None:
            qs = qs.filter(workspace_id=workspace_id)
        return qs

    def _check(self, workspace):
        if not user_can_access_workspace(self.request.user, workspace):
            raise PermissionDenied("Workspace inaccessible.")
        _require_admin(self.request.user, workspace.pk)

    def perform_create(self, serializer):
        self._check(serializer.validated_data["workspace"])
        self._save(serializer)

    def perform_update(self, serializer):
        self._check(serializer.instance.workspace)
        if serializer.validated_data.get("workspace", serializer.instance.workspace) != serializer.instance.workspace:
            raise ValidationError({"workspace": "Non modifiable."})
        self._save(serializer)

    def perform_destroy(self, instance):
        self._check(instance.workspace)
        instance.delete()

    def _save(self, serializer):
        serializer.save()


class TicketRoutingRuleViewSet(_AdminConfigViewSet):
    queryset = dm.TicketRoutingRule.objects.select_related("application", "team")
    serializer_class = RoutingRuleSerializer


class TicketSLAPolicyViewSet(_AdminConfigViewSet):
    queryset = dm.TicketSLAPolicy.objects.select_related("escalation_team")
    serializer_class = SLAPolicySerializer

    def _save(self, serializer):
        policy = serializer.save()
        if policy.is_default:  # une seule politique par défaut par workspace
            dm.TicketSLAPolicy.objects.filter(workspace=policy.workspace, is_default=True).exclude(pk=policy.pk).update(is_default=False)


# ─── Tickets (interne) ───────────────────────────────────────────────────────

def _ref(obj, label="name"):
    return {"id": obj.pk, "name": getattr(obj, label)} if obj else None


def ticket_row(t: dm.Ticket) -> dict:
    return {
        "id": t.pk, "reference": t.reference, "title": t.title, "status": t.status, "status_label": t.get_status_display(),
        "priority": t.priority, "priority_label": t.get_priority_display(), "severity": t.severity,
        "severity_label": t.get_severity_display(), "category": t.category, "category_label": t.get_category_display(),
        "application": _ref(t.application), "team": _ref(t.team), "workspace": t.workspace_id,
        "assignee": {"id": t.assignee_id, "name": _name(t.assignee)} if t.assignee_id else None,
        "project": _ref(t.project), "task_id": t.task_id, "reporter_name": t.reporter_name,
        "created_at": t.created_at, "updated_at": t.updated_at, "first_response_due": t.first_response_due,
        "resolution_due": t.resolution_due, "first_response_breached": t.first_response_breached,
        "resolution_breached": t.resolution_breached, "escalation_level": t.escalation_level,
        "sla_paused": t.sla_paused_at is not None, "source": t.source, "source_label": t.get_source_display(),
    }


# Raison d'une affectation (règle, classement IA) : réservée à l'équipe support.
INTERNAL_EVENT_KEYS = {"reason", "method", "confidence"}


def _event_values(values, internal: bool):
    if internal or not isinstance(values, dict):
        return values
    return {k: v for k, v in values.items() if k not in INTERNAL_EVENT_KEYS}


def _routing(t: dm.Ticket) -> dict | None:
    if not t.routing_method:
        return None
    return {"method": t.routing_method, "label": t.get_routing_method_display(), "reason": t.routing_reason,
            "confidence": t.routing_confidence}


def ticket_detail(t: dm.Ticket, user) -> dict:
    manage = svc.can_manage(user, t)
    work = svc.can_work(user, t)
    # Un simple déclarant (``created_by`` sans droit ticket) ne reçoit que le fil public :
    # ni notes internes, ni pièces jointes internes, ni journal complet, ni conversation e-mail.
    internal = svc.can_see_internal(user, t)
    comments = t.comments.select_related("author")
    attachments = t.attachments.select_related("uploaded_by")
    events = t.events.select_related("actor")
    if not internal:
        comments = comments.filter(visibility="PUBLIC")
        attachments = svc.public_attachments(t).select_related("uploaded_by")
        events = events.filter(is_public=True)
    return {
        **ticket_row(t),
        "description": t.description, "environment": t.environment, "app_version": t.app_version, "url": t.url,
        "metadata": t.metadata, "external_id": t.external_id, "reporter_email": t.reporter_email,
        "reporter_external_id": t.reporter_external_id, "task": _ref(t.task, "title"),
        "qualified_at": t.qualified_at, "assigned_at": t.assigned_at, "first_response_at": t.first_response_at,
        "resolved_at": t.resolved_at, "closed_at": t.closed_at, "reopened_count": t.reopened_count,
        "sla": svc.sla_state(t),
        "comments": [{
            "id": c.pk, "body": c.body, "visibility": c.visibility, "created_at": c.created_at,
            "author": _name(c.author) if c.author_id else (c.author_external_name or t.reporter_name or t.application.name),
            "external": c.author_id is None,
        } for c in comments],
        "attachments": [{
            "id": a.pk, "name": a.original_name, "mime_type": a.mime_type, "size": a.size, "visibility": a.visibility,
            "created_at": a.created_at, "uploaded_by": _name(a.uploaded_by) if a.uploaded_by_id else a.uploaded_by_external,
            "download_url": f"/api/v1/tickets/{t.pk}/attachments/{a.pk}/",
        } for a in attachments],
        "events": [{
            "id": e.pk, "action": e.action, "actor": _name(e.actor) if e.actor_id else e.actor_label, "origin": e.origin,
            "old": e.old_value, "new": _event_values(e.new_value, internal), "public": e.is_public, "created_at": e.created_at,
        } for e in events],
        "allowed_transitions": [{"value": s, "label": T.Status(s).label} for s in svc.allowed_transitions(t, user)],
        "rights": {"manage": manage, "assign": svc.can_assign(user, t), "work": work, "internal": internal,
                   "reply": work or manage or svc.is_reporter(user, t)},
        "routing": _routing(t) if internal else None,
        "reporter_user": {"id": t.reporter_user_id, "name": _name(t.reporter_user)} if internal and t.reporter_user_id else None,
        "created_by": {"id": t.created_by_id, "name": _name(t.created_by)} if t.created_by_id else None,
        "mailbox": {"id": t.mailbox_id, "name": t.mailbox.name, "address": t.mailbox.address} if t.mailbox_id else None,
        "email_reply": bool(t.mailbox_id and t.reporter_email and t.mailbox.is_active),
        "emails": [{
            "id": m.pk, "direction": m.direction, "kind": m.kind, "kind_label": m.get_kind_display(), "status": m.status,
            "status_label": m.get_status_display(), "from": m.from_address, "to": m.to_addresses, "subject": m.subject,
            "reason": m.reason, "comment_id": m.comment_id, "attempt": m.attempt, "created_at": m.created_at,
        } for m in (t.email_messages.order_by("created_at")[:200] if internal else ())],
    }


def _workspace_id(request) -> int:
    """Workspace demandé (``?workspace=``) ou courant, toujours parmi ceux de l'utilisateur (404 sinon)."""
    from project.utils.workspaces import get_user_workspace_ids

    ids = set(get_user_workspace_ids(request.user))
    raw = request.query_params.get("workspace", "")
    if raw:
        if not _digits(raw) or int(raw) not in ids:
            raise Http404
        return int(raw)
    profile = getattr(request.user, "profile", None)
    ws_id = getattr(profile, "workspace_id", None)
    if ws_id not in ids:
        raise Http404
    return ws_id


class ManualTicketSerializer(serializers.Serializer):
    application = serializers.PrimaryKeyRelatedField(queryset=dm.ExternalApplication.objects.none())
    title = serializers.CharField(min_length=3, max_length=200)
    description = serializers.CharField(max_length=20_000, required=False, allow_blank=True)
    category = serializers.ChoiceField(choices=T.Category.choices, required=False)
    severity = serializers.ChoiceField(choices=T.Severity.choices, required=False)
    priority = serializers.ChoiceField(choices=T.Priority.choices, required=False, allow_blank=True)
    project = serializers.PrimaryKeyRelatedField(queryset=dm.Project.objects.none(), required=False, allow_null=True)
    team = serializers.PrimaryKeyRelatedField(queryset=dm.Team.objects.none(), required=False, allow_null=True)
    assignee = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    reporter_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    reporter_email = serializers.EmailField(required=False, allow_blank=True)

    def __init__(self, *args, **kwargs):
        """Choix limités aux workspaces de l'utilisateur (aucune énumération inter-tenant)."""
        from project.utils.workspaces import get_user_workspace_ids

        super().__init__(*args, **kwargs)
        ws_ids = list(get_user_workspace_ids(self.context["request"].user))
        self.fields["application"].queryset = dm.ExternalApplication.objects.filter(workspace_id__in=ws_ids).select_related("workspace")
        self.fields["project"].queryset = dm.Project.objects.filter(workspace_id__in=ws_ids)
        self.fields["team"].queryset = dm.Team.objects.filter(workspace_id__in=ws_ids)

    def validate_title(self, value):
        value = svc_one_line(value)
        if len(value) < 3:
            raise ValidationError("Titre trop court (3 caractères minimum).")
        return value


def svc_one_line(value: str) -> str:
    return re.sub(r"[\r\n\t]+", " ", value or "").strip()


ORDERINGS = {"created": "-created_at", "updated": "-updated_at", "due": F("resolution_due").asc(nulls_last=True),
             "priority": "priority", "reference": "-number"}


class TicketViewSet(WorkspaceScopedViewSetMixin, viewsets.ReadOnlyModelViewSet):
    """Tickets visibles par l'utilisateur (RBAC + équipes + affectations)."""

    queryset = dm.Ticket.objects.select_related("application", "team", "assignee", "project", "task", "workspace", "sla_policy",
                                                "created_by", "mailbox", "reporter_user")
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceMember]
    pagination_class = FlexiblePagination
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = svc.visible_tickets(self.request.user, super().get_queryset())
        p = self.request.query_params
        workspace_id = _int_param(self.request, "workspace")
        if workspace_id is not None:
            qs = qs.filter(workspace_id=workspace_id)
        for param, field in (("status", "status"), ("priority", "priority"), ("severity", "severity"), ("category", "category")):
            if p.get(param):
                qs = qs.filter(**{f"{field}__in": p[param].split(",")})
        for param in ("application", "team", "project"):
            if _digits(p.get(param, "")):
                qs = qs.filter(**{f"{param}_id": int(p[param])})
        assignee = p.get("assignee", "")
        if assignee == "me":
            qs = qs.filter(assignee=self.request.user)
        elif assignee == "none":
            qs = qs.filter(assignee__isnull=True)
        elif assignee == "triage":  # file de tri : équipe à confirmer
            qs = qs.filter(routing_method=T.Routing.TRIAGE, status__in=T.OPEN_STATUSES)
        elif _digits(assignee):
            qs = qs.filter(assignee_id=int(assignee))
        if p.get("open") == "1":
            qs = qs.filter(status__in=T.OPEN_STATUSES)
        if p.get("breached") == "1":
            qs = qs.filter(Q(first_response_breached=True) | Q(resolution_breached=True), status__in=T.OPEN_STATUSES)
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(Q(title__icontains=q) | Q(reference__icontains=q) | Q(description__icontains=q)
                           | Q(reporter_name__icontains=q) | Q(external_id__icontains=q))
        return qs.order_by(ORDERINGS.get(p.get("ordering", ""), "-created_at"), "-id")

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response([ticket_row(t) for t in page])

    def create(self, request, *args, **kwargs):
        """Création manuelle (session) : même service métier que l'API d'intégration et l'e-mail."""
        serializer = ManualTicketSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        app = serializer.validated_data["application"]
        if not user_can_access_workspace(request.user, app.workspace):
            raise Http404
        files = request.FILES.getlist("attachments")
        if len(files) > MAX_FILES:
            return Response({"detail": f"{MAX_FILES} fichiers maximum."}, status=400)
        try:
            ticket = svc.create_manual(request.user, serializer.validated_data, files)
        except svc.TicketError as exc:
            return _err(exc)
        logger.info("manual ticket %s created by user %s", ticket.reference, request.user.pk)
        ticket = self.queryset.get(pk=ticket.pk)
        return Response(ticket_detail(ticket, request.user), status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], url_path="create-options")
    def create_options(self, request):
        """Listes du formulaire de création (applications actives, projets, équipes) et droits."""
        from django.conf import settings

        ws_id = _workspace_id(request)
        if not (request.user.is_superuser or svc._rbac(request.user, "ticket.create", ws_id)):
            raise PermissionDenied("Vous n'avez pas le droit de créer un ticket dans ce workspace.")
        apps = dm.ExternalApplication.objects.filter(workspace_id=ws_id, status=dm.ExternalApplication.Status.ACTIVE).order_by("name")
        return Response({
            "workspace": ws_id,
            "applications": [{"id": a.pk, "name": a.name, "project": a.project_id, "default_team": a.default_team_id} for a in apps],
            "projects": list(dm.Project.objects.filter(workspace_id=ws_id, is_archived=False).order_by("name").values("id", "name")[:500]),
            "teams": list(dm.Team.objects.filter(workspace_id=ws_id, is_archived=False).order_by("name").values("id", "name")),
            "can_assign": request.user.is_superuser or svc._rbac(request.user, "ticket.assign", ws_id),
            "can_set_priority": request.user.is_superuser or svc._rbac(request.user, "ticket.manage", ws_id),
            "max_files": MAX_FILES, "max_attachment_mb": int(getattr(settings, "TICKET_MAX_ATTACHMENT_MB", 20)),
        })

    @action(detail=False, methods=["get"])
    def agents(self, request):
        """Agents affectables d'une équipe (membres actifs avec droit ticket), pour la création."""
        from project.utils.workspaces import get_user_workspace_ids

        team_id = _int_param(request, "team")
        team = dm.Team.objects.filter(pk=team_id, workspace_id__in=get_user_workspace_ids(request.user)).first() if team_id else None
        if team is None:
            raise Http404
        if not (request.user.is_superuser or svc._rbac(request.user, "ticket.assign", team.workspace_id)):
            raise PermissionDenied("Vous n'avez pas le droit d'affecter un ticket.")
        members = dm.TeamMembership.objects.filter(team=team).select_related("user")
        return Response([{"id": m.user_id, "name": _name(m.user)} for m in members if svc.is_eligible_agent(m.user, team)])

    @action(detail=False, methods=["get"])
    def export(self, request):
        """Export Excel : mêmes droits, même workspace et mêmes filtres que la liste (``get_queryset``)."""
        from project.services import ticket_export as tex
        from project.services import xlsx_export as xl
        from project.utils.workspaces import get_user_workspace_ids

        qs = self.filter_queryset(self.get_queryset())
        if qs.count() > tex.MAX_ROWS:
            return Response({"detail": f"Export limité à {tex.MAX_ROWS} tickets : affinez les filtres."}, status=400)
        ws_ids = get_user_workspace_ids(request.user)
        p = request.query_params
        lines = []
        labels = {"status": dict(T.Status.choices), "priority": dict(T.Priority.choices),
                  "severity": dict(T.Severity.choices), "category": dict(T.Category.choices)}
        for param, title in (("status", "Statut"), ("priority", "Priorité"), ("severity", "Gravité"), ("category", "Catégorie")):
            if p.get(param):
                lines.append(f"{title} : {', '.join(labels[param].get(v, v) for v in p[param].split(','))}")
        for param, model, title in (("application", dm.ExternalApplication, "Application"), ("team", dm.Team, "Équipe"),
                                    ("project", dm.Project, "Projet")):
            if _digits(p.get(param, "")):
                obj = model.objects.filter(pk=int(p[param]), workspace_id__in=ws_ids).first()
                lines.append(f"{title} : {obj.name if obj else p[param]}")
        assignee = p.get("assignee", "")
        if assignee:
            lines.append("Responsable : " + {"me": "moi", "none": "non assigné", "triage": "à trier"}.get(assignee, assignee))
        if p.get("open") == "1":
            lines.append("Tickets ouverts uniquement")
        if p.get("breached") == "1":
            lines.append("SLA dépassé")
        if p.get("q", "").strip():
            lines.append(f"Recherche : {p['q'].strip()}")
        workspace_id = _int_param(request, "workspace")
        names = sorted(dm.Workspace.objects.filter(pk__in=ws_ids if workspace_id is None else [workspace_id])
                       .filter(pk__in=ws_ids).values_list("name", flat=True))
        content = tex.tickets_workbook(
            qs.select_related("application", "team", "assignee", "project"), exporter=request.user,
            workspace_label=", ".join(names), filter_lines=lines,
        )
        return xl.response(content, xl.filename("Tickets", timezone.localdate().isoformat()))

    def retrieve(self, request, *args, **kwargs):
        return Response(ticket_detail(self.get_object(), request.user))

    def _do(self, fn):
        ticket = self.get_object()
        try:
            fn(ticket)
        except svc.TicketError as exc:
            return _err(exc)
        ticket.refresh_from_db()
        return Response(ticket_detail(ticket, self.request.user))

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        return self._do(lambda t: svc.transition(t, request.data.get("status", ""), actor=request.user,
                                                 note=str(request.data.get("note") or "")[:2000]))

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        return self._do(lambda t: svc.assign(t, actor=request.user, team_id=request.data.get("team") or None,
                                             assignee_id=request.data.get("assignee") or None))

    @action(detail=True, methods=["post"])
    def qualify(self, request, pk=None):
        return self._do(lambda t: svc.update_fields(t, actor=request.user, data=request.data))

    @action(detail=True, methods=["post"])
    def escalate(self, request, pk=None):
        return self._do(lambda t: svc.escalate(t, actor=request.user, reason=str(request.data.get("reason") or "")[:300]))

    @action(detail=True, methods=["post"])
    def comment(self, request, pk=None):
        files = request.FILES.getlist("attachments")
        if len(files) > MAX_FILES:
            return Response({"detail": f"{MAX_FILES} fichiers maximum."}, status=400)
        return self._do(lambda t: svc.add_comment(t, body=request.data.get("body", ""), user=request.user,
                                                  visibility=request.data.get("visibility", "PUBLIC"), files=files))

    # ── Assistance IA : suggestions seulement, appliquées par l'agent via qualify / comment ──
    def _assisted(self):
        ticket = self.get_object()  # 404 hors périmètre (workspace, équipes, affectations)
        if not svc.can_work(self.request.user, ticket):
            raise PermissionDenied("Assistance réservée aux agents qui traitent ce ticket.")
        return ticket

    @action(detail=True, methods=["post"], url_path="ai/triage", throttle_classes=[AIActionRateThrottle])
    def ai_triage(self, request, pk=None):
        from project.services.ai.services import ticket_assist as assist

        return Response(assist.triage(self._assisted()))

    @action(detail=True, methods=["post"], url_path="ai/summary", throttle_classes=[AIActionRateThrottle])
    def ai_summary(self, request, pk=None):
        from project.services.ai.services import ticket_assist as assist

        ticket = self._assisted()
        return Response(assist.summary(ticket, internal=svc.can_see_internal(request.user, ticket)))

    @action(detail=True, methods=["post"], url_path="ai/reply", throttle_classes=[AIActionRateThrottle])
    def ai_reply(self, request, pk=None):
        from project.services.ai.services import ticket_assist as assist

        return Response(assist.reply(self._assisted()))

    @action(detail=True, methods=["get"])
    def duplicates(self, request, pk=None):
        from project.services.ai.services import ticket_assist as assist

        ticket = self._assisted()
        return Response({"results": assist.duplicates(ticket, svc.visible_tickets(request.user, dm.Ticket.objects.all()))})

    @action(detail=True, methods=["post"], url_path="create-task")
    def create_task(self, request, pk=None):
        return self._do(lambda t: svc.create_task(t, actor=request.user, project_id=request.data.get("project") or None))

    @action(detail=True, methods=["get"])
    def assignable(self, request, pk=None):
        ticket = self.get_object()
        teams = dm.Team.objects.filter(workspace_id=ticket.workspace_id, is_archived=False).order_by("name")
        team_id = _int_param(request, "team") or ticket.team_id
        team = teams.filter(pk=team_id).first() if team_id else None
        agents = []
        if team:
            members = dm.TeamMembership.objects.filter(team=team).select_related("user")
            agents = [{"id": m.user_id, "name": _name(m.user)} for m in members if svc.is_eligible_agent(m.user, team)]
        return Response({"teams": [{"id": x.pk, "name": x.name} for x in teams], "team": team.pk if team else None, "agents": agents})

    @action(detail=True, methods=["get"], url_path=r"attachments/(?P<attachment_id>\d+)")
    def attachment(self, request, pk=None, attachment_id=None):
        ticket = self.get_object()
        att = ticket.attachments.filter(pk=attachment_id).first()
        if att is None or not svc.can_download(request.user, att):
            raise Http404
        response = FileResponse(att.file.open("rb"), as_attachment=not att.mime_type.startswith("image/"),
                                filename=att.original_name, content_type=att.mime_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "sandbox"
        return response

    @action(detail=False, methods=["get"])
    def dashboard(self, request):
        qs = self.get_queryset().order_by()
        now = timezone.now()
        open_qs = qs.filter(status__in=T.OPEN_STATUSES)
        resolved_30 = qs.filter(resolved_at__gte=now - timedelta(days=30))
        resolved_count = resolved_30.count()
        responded = qs.filter(first_response_at__isnull=False, created_at__gte=now - timedelta(days=30))
        avg_first = responded.aggregate(v=Avg(F("first_response_at") - F("created_at")))["v"]
        return Response({
            "open": open_qs.count(), "unassigned": open_qs.filter(assignee__isnull=True).count(),
            "triage": open_qs.filter(routing_method=T.Routing.TRIAGE).count(), "mine": open_qs.filter(assignee=request.user).count(),
            "breached": open_qs.filter(Q(first_response_breached=True) | Q(resolution_breached=True)).count(),
            "due_24h": open_qs.filter(resolution_breached=False, resolution_due__lte=now + timedelta(hours=24)).count(),
            "created_7d": qs.filter(created_at__gte=now - timedelta(days=7)).count(),
            "resolved_7d": qs.filter(resolved_at__gte=now - timedelta(days=7)).count(),
            "sla_compliance": round(resolved_30.filter(resolution_breached=False).count() * 100 / resolved_count) if resolved_count else None,
            "avg_first_response_minutes": round(avg_first.total_seconds() / 60) if avg_first else None,
            "by_status": {r["status"]: r["n"] for r in qs.values("status").annotate(n=Count("id"))},
            "by_priority": {r["priority"]: r["n"] for r in open_qs.values("priority").annotate(n=Count("id"))},
            "by_application": [{"id": r["application_id"], "name": r["application__name"], "open": r["n"]}
                               for r in open_qs.values("application_id", "application__name").annotate(n=Count("id")).order_by("-n")[:6]],
            "at_risk": [ticket_row(t) for t in open_qs.filter(resolution_due__isnull=False).select_related(
                "application", "team", "assignee", "project").order_by("resolution_due")[:6]],
        })


# ═══ Canal e-mail : boîtes de support (administration) ═════════════════════

HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}$")
TENANT_RE = re.compile(r"^[A-Za-z0-9.-]{3,100}$")
MICROSOFT_HOSTS = ("office365.com", "outlook.com", "outlook.office.com")


class TicketMailboxSerializer(_SameWorkspaceMixin, serializers.ModelSerializer):
    """Configuration d'une boîte. Les mots de passe sont en écriture seule (jamais renvoyés)."""

    same_workspace_fields = ("application", "project", "triage_team")
    oauth_client_secret = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    has_oauth_client_secret = serializers.SerializerMethodField()
    ai_providers = serializers.SerializerMethodField()
    imap_password = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500, trim_whitespace=False)
    smtp_password = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500, trim_whitespace=False)
    has_imap_password = serializers.SerializerMethodField()
    has_smtp_password = serializers.SerializerMethodField()
    webhook_url = serializers.SerializerMethodField()
    stats = serializers.SerializerMethodField()

    class Meta:
        model = dm.TicketMailbox
        fields = ["id", "workspace", "application", "project", "name", "address", "from_name", "is_active", "inbound",
                  "auth_method", "oauth_tenant", "oauth_client_id", "oauth_client_secret", "has_oauth_client_secret",
                  "import_since", "triage_team", "ai_routing", "ai_min_confidence", "ai_providers",
                  "imap_host", "imap_port", "imap_security", "imap_username", "imap_folder", "imap_password", "has_imap_password",
                  "smtp_host", "smtp_port", "smtp_security", "smtp_username", "smtp_password", "has_smtp_password",
                  "auto_acknowledge", "notify_status", "default_category", "allowed_domains", "blocked_senders", "max_attachment_mb",
                  "inbound_key", "webhook_url", "last_sync_at", "last_success_at", "last_error", "last_error_at",
                  "consecutive_failures", "stats", "created_at"]
        read_only_fields = ["inbound_key", "last_sync_at", "last_success_at", "last_error", "last_error_at",
                            "consecutive_failures", "created_at"]

    def get_has_imap_password(self, obj):
        return bool(obj.imap_password_encrypted)

    def get_has_smtp_password(self, obj):
        return bool(obj.smtp_password_encrypted)

    def get_has_oauth_client_secret(self, obj):
        return bool(obj.oauth_client_secret_encrypted)

    def get_ai_providers(self, obj):
        """Fournisseurs qui recevraient le contenu masqué des e-mails (vide : aucun configuré)."""
        if "ai_providers" not in self.context:
            self.context["ai_providers"] = routing.ai_provider_names()
        return self.context["ai_providers"]

    def validate_oauth_tenant(self, value):
        value = (value or "").strip()
        if value and not TENANT_RE.match(value):
            raise ValidationError("ID de l'annuaire invalide (identifiant ou domaine du locataire).")
        return value

    def validate_oauth_client_id(self, value):
        value = (value or "").strip()
        if value and not re.fullmatch(r"[0-9a-fA-F-]{36}", value):
            raise ValidationError("ID d'application (client) invalide.")
        return value

    def validate_ai_min_confidence(self, value):
        if not 50 <= value <= 100:
            raise ValidationError("Entre 50 et 100 %.")
        return value

    def get_webhook_url(self, obj):
        request = self.context.get("request")
        path = f"/api/v1/integrations/mail/{obj.inbound_key}/"
        return request.build_absolute_uri(path) if request else path

    def get_stats(self, obj):
        since = timezone.now() - timedelta(days=7)
        rows = obj.messages.filter(direction="IN", created_at__gte=since).values("status").annotate(n=Count("id"))
        return {r["status"]: r["n"] for r in rows}

    def _host(self, value, label):
        value = (value or "").strip()
        if value and not HOST_RE.match(value):
            raise ValidationError(f"{label} : nom d'hôte invalide (sans protocole ni chemin).")
        return value

    def validate_imap_host(self, value):
        return self._host(value, "Serveur IMAP")

    def validate_smtp_host(self, value):
        return self._host(value, "Serveur SMTP")

    def validate_imap_port(self, value):
        if not 1 <= value <= 65535:
            raise ValidationError("Port invalide.")
        return value

    validate_smtp_port = validate_imap_port

    def validate_imap_folder(self, value):
        value = (value or "INBOX").strip()
        if not re.fullmatch(r"[\w .\-/\[\]]{1,120}", value):
            raise ValidationError("Nom de dossier invalide.")
        return value

    def validate_from_name(self, value):
        return svc_one_line(value)[:120]

    def validate_default_category(self, value):
        if value not in T.Category.values:
            raise ValidationError("Catégorie invalide.")
        return value

    def validate_max_attachment_mb(self, value):
        if not 1 <= value <= 50:
            raise ValidationError("Entre 1 et 50 Mo.")
        return value

    def validate_allowed_domains(self, value):
        return clean_sender_patterns(value)

    def validate_blocked_senders(self, value):
        return clean_sender_patterns(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        ws = attrs.get("workspace") or self.instance.workspace
        address = (attrs.get("address") or getattr(self.instance, "address", "")).lower()
        attrs["address"] = address
        if dm.TicketMailbox.objects.filter(workspace=ws, address__iexact=address).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise ValidationError({"address": "Cette adresse est déjà configurée dans le workspace."})
        get = lambda k: attrs.get(k, getattr(self.instance, k, ""))  # noqa: E731
        oauth = get("auth_method") == dm.TicketMailbox.Auth.OAUTH2
        if oauth:
            missing = [label for key, label in (("oauth_tenant", "ID de l'annuaire"), ("oauth_client_id", "ID de l'application")) if not get(key)]
            if not (attrs.get("oauth_client_secret") or getattr(self.instance, "oauth_client_secret_encrypted", "")):
                missing.append("secret client")
            if missing:
                raise ValidationError({"oauth_tenant": f"Requis pour Microsoft 365 : {', '.join(missing)}."})
        if get("inbound") == dm.TicketMailbox.Inbound.IMAP:
            if oauth and not get("imap_username"):
                attrs["imap_username"] = address
            missing = [label for key, label in (("imap_host", "serveur IMAP"), ("imap_username", "identifiant IMAP"))
                       if not (attrs.get(key) or get(key))]
            if not oauth and not (attrs.get("imap_password") or getattr(self.instance, "imap_password_encrypted", "")):
                missing.append("mot de passe IMAP")
            if missing:
                raise ValidationError({"imap_host": f"Requis pour la relève IMAP : {', '.join(missing)}."})
            if not oauth and routing.matched_sender(get("imap_host"), MICROSOFT_HOSTS):
                raise ValidationError({"auth_method": "Microsoft 365 refuse les mots de passe en IMAP : choisissez « Microsoft 365 (OAuth2) »."})
        if not oauth and get("smtp_host") and not (attrs.get("smtp_password") or getattr(self.instance, "smtp_password_encrypted", "")) and get("smtp_username"):
            raise ValidationError({"smtp_password": "Mot de passe SMTP requis."})
        return attrs


class TicketMailboxViewSet(WorkspaceScopedViewSetMixin, viewsets.ModelViewSet):
    """Boîtes de support : réservé à ``ticket.admin`` (configuration sensible)."""

    queryset = dm.TicketMailbox.objects.select_related("workspace", "application", "project")
    serializer_class = TicketMailboxSerializer
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceMember]
    SECRETS = ("imap_password", "smtp_password", "oauth_client_secret")

    def get_queryset(self):
        from project.services.rbac import rbac_workspace_ids

        qs = super().get_queryset()
        if not self.request.user.is_superuser:
            qs = qs.filter(workspace_id__in=rbac_workspace_ids(self.request.user, "ticket.admin"))
        workspace_id = _int_param(self.request, "workspace")
        if workspace_id is not None:
            qs = qs.filter(workspace_id=workspace_id)
        return qs

    def _apply_secrets(self, mailbox, data):
        from project.services import ticketing_email as mail

        for name in self.SECRETS:
            if data.get(name):
                mail.set_secret(mailbox, name, data[name])

    def create(self, request, *args, **kwargs):
        from project.services import ticketing_email as mail

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ws = serializer.validated_data["workspace"]
        if not user_can_access_workspace(request.user, ws):
            raise PermissionDenied("Workspace inaccessible.")
        _require_admin(request.user, ws.pk)
        data = dict(serializer.validated_data)
        mailbox = dm.TicketMailbox(inbound_key=mail.new_inbound_key(), created_by=request.user)
        self._apply_secrets(mailbox, data)
        for key in self.SECRETS:
            data.pop(key, None)
        # Par défaut, les messages déjà présents ne créent ni ticket ni accusé de réception (``null`` : tout importer).
        data.setdefault("import_since", timezone.now())
        for k, v in data.items():
            setattr(mailbox, k, v)
        mailbox.save()
        secret = mail.rotate_webhook_secret(mailbox)
        body = self.get_serializer(mailbox).data
        if mailbox.inbound == dm.TicketMailbox.Inbound.WEBHOOK:
            body["webhook_secret"] = secret  # affiché une seule fois
        logger.info("ticket mailbox %s created by user %s", mailbox.pk, request.user.pk)
        return Response(body, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        _require_admin(self.request.user, serializer.instance.workspace_id)
        if "workspace" in serializer.validated_data and serializer.validated_data["workspace"] != serializer.instance.workspace:
            raise ValidationError({"workspace": "Le workspace d'une boîte ne peut pas changer."})
        data = serializer.validated_data
        self._apply_secrets(serializer.instance, data)
        changed_access = any(data.get(key) for key in self.SECRETS) or any(
            k in data and data[k] != getattr(serializer.instance, k)
            for k in ("auth_method", "oauth_tenant", "oauth_client_id", "imap_security", "is_active"))
        for key in self.SECRETS:
            data.pop(key, None)
        changed_server = any(k in data and data[k] != getattr(serializer.instance, k)
                             for k in ("imap_host", "imap_port", "imap_username", "imap_folder"))
        mailbox = serializer.save()
        if changed_server:  # nouveau serveur ou dossier : la relève repart de zéro (déduplication par Message-ID)
            dm.TicketMailbox.objects.filter(pk=mailbox.pk).update(last_uid=0, uid_validity=0, next_poll_at=None,
                                                                   consecutive_failures=0, alert_sent_at=None)
        elif changed_access:  # identifiants corrigés : relève au prochain passage, sans attendre la fin du délai d'échec
            dm.TicketMailbox.objects.filter(pk=mailbox.pk).update(next_poll_at=None)

    def perform_destroy(self, instance):
        _require_admin(self.request.user, instance.workspace_id)
        if instance.tickets.exists():
            raise ValidationError({"detail": "Des tickets utilisent cette boîte : désactivez-la plutôt que de la supprimer."})
        instance.delete()

    def _admin_object(self):
        mailbox = self.get_object()
        _require_admin(self.request.user, mailbox.workspace_id)
        return mailbox

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        """Test de connexion IMAP / SMTP (sans envoi). Débit limité."""
        from project.services import ticketing_email as mail

        mailbox = self._admin_object()
        if not cache.add(f"ticketing:mailbox:{mailbox.pk}:test", 1, 10):
            return Response({"detail": "Patientez quelques secondes avant un nouveau test."}, status=429)
        return Response(mail.test_connection(mailbox))

    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        """Relève immédiate (planifiée en arrière-plan)."""
        from project.services import ticketing_email as mail

        mailbox = self._admin_object()
        if mailbox.inbound != dm.TicketMailbox.Inbound.IMAP:
            return Response({"detail": "Relève disponible uniquement pour les boîtes IMAP."}, status=400)
        dm.TicketMailbox.objects.filter(pk=mailbox.pk).update(next_poll_at=None)
        mail._schedule("poll_ticket_mailbox_task", mailbox.pk)
        return Response({"status": "scheduled"})

    @action(detail=True, methods=["post"], url_path="rotate-webhook-secret")
    def rotate_webhook_secret(self, request, pk=None):
        from project.services import ticketing_email as mail

        mailbox = self._admin_object()
        return Response({"webhook_secret": mail.rotate_webhook_secret(mailbox), "webhook_url": self.get_serializer(mailbox).data["webhook_url"]})

    @action(detail=True, methods=["get"])
    def messages(self, request, pk=None):
        """Historique des messages traités (filtre ``status``, ``direction``)."""
        mailbox = self._admin_object()
        qs = mailbox.messages.select_related("ticket", "ticket__team").order_by("-created_at")
        if request.query_params.get("status"):
            qs = qs.filter(status__in=request.query_params["status"].split(","))
        if request.query_params.get("direction") in ("IN", "OUT"):
            qs = qs.filter(direction=request.query_params["direction"])
        paginator = FlexiblePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([{
            "id": m.pk, "direction": m.direction, "kind": m.kind, "kind_label": m.get_kind_display(), "status": m.status,
            "status_label": m.get_status_display(), "from": m.from_address, "from_name": m.from_name, "to": m.to_addresses,
            "subject": m.subject, "reason": m.reason, "size": m.size, "attempt": m.attempt, "created_at": m.created_at,
            "processed_at": m.processed_at,
            "ticket": {"id": m.ticket_id, "reference": m.ticket.reference, "team": m.ticket.team.name if m.ticket.team_id else "",
                       "routing": _routing(m.ticket)} if m.ticket_id else None,
            "can_reprocess": m.status in ("REJECTED", "IGNORED", "FAILED", "DEAD") and (m.direction == "OUT" or bool(m.raw)),
        } for m in page])

    @action(detail=True, methods=["post"], url_path=r"messages/(?P<message_id>\d+)/reprocess")
    def reprocess(self, request, pk=None, message_id=None):
        from project.services import ticketing_email as mail

        mailbox = self._admin_object()
        row = mailbox.messages.filter(pk=message_id).first()
        if row is None:
            raise Http404
        if row.status in ("PROCESSED", "SENT", "RECEIVED", "PENDING"):
            return Response({"detail": "Ce message n'est pas en erreur."}, status=409)
        try:
            mail.reprocess(row)
        except svc.TicketError as exc:
            return _err(exc)
        return Response({"status": row.status})


# ═══ Canal e-mail : webhook entrant du fournisseur ═════════════════════════

def inbound_mail_webhook(request, inbound_key):
    """
    Réception d'un e-mail brut (RFC 822) poussé par le fournisseur. Signature
    obligatoire : ``X-DevFlow-Timestamp`` + ``X-DevFlow-Signature: sha256=<hex>``
    = HMAC-SHA256(secret de la boîte, « timestamp. » + corps brut), fenêtre 5 min,
    rejeu refusé. Corps : message brut, ou champ ``email`` / ``body-mime`` (formulaire).
    """
    from django.http import JsonResponse

    from project.services import ticketing_email as mail

    if request.method != "POST":
        return JsonResponse({"detail": "Méthode non autorisée."}, status=405)
    wait = auth_blocked_for(request)
    if wait:
        response = JsonResponse({"detail": "Trop d'échecs d'authentification : réessayez plus tard."}, status=429)
        response["Retry-After"] = str(wait)
        return response
    mailbox = dm.TicketMailbox.objects.select_related("workspace", "application").filter(
        inbound_key=inbound_key, inbound=dm.TicketMailbox.Inbound.WEBHOOK, is_active=True).first()
    if mailbox is None:
        record_auth_failure(request, "unknown inbound key")
        return JsonResponse({"detail": "Introuvable."}, status=404)
    window = f"ticketing:mailhook:{mailbox.pk}:{int(time.time() // 60)}"
    cache.add(window, 0, 120)
    try:
        hits = cache.incr(window)
    except ValueError:
        hits = 1
    if hits > 120:
        return JsonResponse({"detail": "Trop de requêtes."}, status=429)
    body = request.body  # lu avant tout accès à POST : la signature porte sur le corps brut
    if len(body) > mail.max_raw_bytes() + 1024 * 1024:
        return JsonResponse({"detail": "Message trop volumineux."}, status=413)
    ts = request.headers.get("X-DevFlow-Timestamp", "")
    sig = request.headers.get("X-DevFlow-Signature", "").removeprefix("sha256=")
    try:
        secret = mail.get_secret(mailbox, "webhook_secret")
    except svc.SecretError:  # clé de chiffrement modifiée : refus propre, alerte dans les journaux
        logger.error("inbound mail webhook: unreadable secret for mailbox %s (TICKETING_ENCRYPTION_KEY ?)", mailbox.pk)
        secret = ""
    if not _fresh(ts):
        record_auth_failure(request, "stale timestamp")
        return JsonResponse({"detail": "Horodatage absent ou hors fenêtre."}, status=401)
    if not secret or not _same(sig, hooks.sign(secret, ts, body)):
        logger.warning("inbound mail webhook: bad signature for mailbox %s", mailbox.pk)
        record_auth_failure(request, "bad mail signature")
        return JsonResponse({"detail": "Signature invalide."}, status=401)
    if not cache.add(f"ticketing:mailhook:sig:{sig}", 1, MAX_SKEW_SECONDS * 2):
        record_auth_failure(request, "replayed mail signature")
        return JsonResponse({"detail": "Requête rejouée."}, status=401)
    raw = body
    content_type = request.content_type or ""
    if content_type.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
        upload = request.FILES.get("email") or request.FILES.get("body-mime")
        text = request.POST.get("email") or request.POST.get("body-mime")
        raw = upload.read() if upload else (text or "").encode("utf-8", errors="replace")
    if not raw.strip():
        return JsonResponse({"detail": "Message vide."}, status=400)
    row, created = mail.ingest(mailbox, raw)
    return JsonResponse({"status": "accepted", "duplicate": not created, "id": row.pk}, status=202)
