"""
Points d'entrée PUBLICS du ticketing (aucune session, aucun secret) :

* ``GET  /api/v1/public/apps/<clé>/?mode=form|widget|hosted`` → libellés + jeton de formulaire ;
* ``POST /api/v1/public/apps/<clé>/tickets/`` → signalement (multipart) ;
* ``POST /api/v1/public/apps/<clé>/track/`` → suivi (référence + code de suivi) ;
* ``POST /api/v1/public/apps/<clé>/reply/`` et ``…/download/`` → réponse et pièce jointe du fil public ;
* ``GET|POST /support/suivi/`` → suivi d'une demande reçue par e-mail (référence + code de l'accusé) ;
* ``GET  /support/app/<slug>/`` → formulaire public hébergé (``?embed=1`` : widget).

CORS : en-têtes renvoyés uniquement aux origines autorisées de l'application, et
contrôle serveur de l'origine pour le mode « formulaire existant » (le navigateur
n'est pas la seule barrière). Requêtes « simples » côté SDK : pas de pré-vol.
"""

from __future__ import annotations

import secrets

from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from project import models as dm
from project.api.views_ticketing import _digits, client_ip
from project.services import ticketing_public as tp

T = dm.Ticket
SELF = "'self'"


def _json(request, app, payload, status=200):
    response = JsonResponse(payload, status=status)
    origin = request.headers.get("Origin", "")
    if app is not None and tp.origin_allowed(app, origin):
        response["Access-Control-Allow-Origin"] = tp.normalize_origin(origin)
    response["Vary"] = "Origin"
    response["Cache-Control"] = "no-store"
    return response


def _error(request, app, mode, exc: tp.PublicIntakeError):
    if app is not None and exc.record:
        tp.record_error(app, mode if mode in tp.MODES else "form", exc.record)
    return _json(request, app, {"detail": exc.message}, status=exc.status)


def _options():
    return {
        "categories": [{"value": v, "label": label} for v, label in T.Category.choices],
        "impacts": [{"value": v, "label": label} for v, label in T.Severity.choices],
    }


@csrf_exempt
@require_http_methods(["GET"])
def public_app(request, key):
    app = tp.app_for_key(key)
    mode = request.GET.get("mode", "form")
    if app is None:
        return _json(request, None, {"detail": "Application inconnue."}, status=404)
    try:
        tp.check_mode(app, mode, request.headers.get("Origin", ""))
    except tp.PublicIntakeError as exc:
        return _error(request, app, mode, exc)
    return _json(request, app, {
        "application": app.name, "mode": mode, "form_token": tp.issue_form_token(app, mode),
        "max_files": tp.MAX_FILES, "max_attachment_mb": app.max_attachment_mb, "email_required": mode == "hosted", **_options(),
    })


@csrf_exempt
@require_http_methods(["POST"])
def public_submit(request, key):
    app = tp.app_for_key(key)
    mode = request.POST.get("mode", "")
    if app is None:
        return _json(request, None, {"detail": "Application inconnue."}, status=404)
    try:
        result = tp.submit(app, mode, request.POST, request.FILES.getlist("attachments"),
                           ip=client_ip(request), origin=request.headers.get("Origin", ""))
    except tp.PublicIntakeError as exc:
        return _error(request, app, mode, exc)
    return _json(request, app, result, status=201 if result["created"] else 200)


def _download(ticket, raw_id):
    """Pièce jointe du fil public : toujours enregistrée, jamais affichée par le navigateur."""
    if not _digits(raw_id):
        raise tp.PublicIntakeError("Identifiant de pièce jointe invalide.")
    attachment = tp.tracking_attachment(ticket, int(raw_id))
    try:
        stream = attachment.file.open("rb")
    except OSError as exc:
        raise tp.PublicIntakeError("Pièce jointe indisponible.", 404) from exc
    response = FileResponse(stream, as_attachment=True, filename=attachment.original_name, content_type="application/octet-stream")
    response["Content-Security-Policy"] = "sandbox"
    return response


def _private(response):
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "same-origin"  # « no-referrer » → « Origin: null » : formulaire refusé par la protection CSRF
    response["X-Content-Type-Options"] = "nosniff"
    return response


@csrf_exempt
@require_http_methods(["POST"])
def public_track(request, key, action="track"):
    """Suivi d'un signalement (``action`` : ``track``, ``reply`` ou ``download``) ; le code tient lieu d'autorisation."""
    app = tp.app_for_key(key)
    if app is None or not app.is_active or not any(tp.modes(app)[m] for m in tp.BROWSER_MODES):
        return _json(request, None, {"detail": "Application inconnue."}, status=404)
    ip = client_ip(request)
    try:
        ticket = tp.tracking_ticket(request.POST.get("reference", ""), request.POST.get("code", ""), ip=ip, app=app, action=action)
        if action == "download":
            return _private(_download(ticket, request.POST.get("attachment", "")))
        if action == "reply":
            ticket = tp.add_reply(ticket, request.POST.get("body", ""), request.FILES.getlist("attachments"))
    except tp.PublicIntakeError as exc:
        return _json(request, app, {"detail": exc.message}, status=exc.status)
    return _json(request, app, tp.tracking_details(ticket), status=201 if action == "reply" else 200)


@require_http_methods(["GET", "POST"])
def support_email_tracking(request):
    """Suivi public d'une demande reçue par e-mail (référence + code de l'accusé de réception)."""
    ticket, error, status, sent = None, "", 200, False
    reference, code = request.POST.get("reference", ""), request.POST.get("code", "")
    action = request.POST.get("action", "")
    action = action if action in ("reply", "download") else "track"
    if request.method == "POST":
        ip = client_ip(request)
        try:
            ticket = tp.tracking_ticket(reference, code, ip=ip, action=action)
            if action == "download":
                return _private(_download(ticket, request.POST.get("attachment", "")))
            if action == "reply":
                ticket = tp.add_reply(ticket, request.POST.get("body", ""), request.FILES.getlist("attachments"))
                sent = True
        except tp.PublicIntakeError as exc:
            error, status = exc.message, exc.status
            if action == "reply" and status == 404:  # code retiré entre-temps : plus aucun accès
                ticket = None
    nonce = secrets.token_urlsafe(16)
    response = render(request, "support/tracking.html", {
        "nonce": nonce, "result": tp.tracking_details(ticket) if ticket else None, "error": error, "sent": sent,
        "reference": reference[:20], "code": code if ticket else "", "max_files": tp.MAX_FILES,
        "draft": request.POST.get("body", "")[:10_000] if error and action == "reply" else "",
    }, status=status)
    response["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
    return _private(response)


@xframe_options_exempt
@require_http_methods(["GET"])
def support_public_form(request, slug):
    """Formulaire public hébergé ; ``?embed=1`` = contenu du widget (intégrable par les domaines autorisés)."""
    app = dm.ExternalApplication.objects.filter(public_slug=slug).first()
    embed = request.GET.get("embed") == "1"
    mode = "widget" if embed else "hosted"
    if app is None or not app.is_active or not tp.modes(app)[mode] or not app.public_key:
        raise Http404("Formulaire indisponible.")
    parent = tp.normalize_origin(request.GET.get("origin", "")) if embed else None
    nonce = secrets.token_urlsafe(16)
    display_name = (request.GET.get("name") or "").strip()[:80] if embed else ""
    response = render(request, "support/public_form.html", {
        "app": app, "app_name": display_name or app.name, "mode": mode, "embed": embed, "nonce": nonce,
        "public_key": app.public_key, "form_token": tp.issue_form_token(app, mode),
        "parent_origin": parent if parent and tp.origin_allowed(app, parent) else "",
        "page_url": (request.GET.get("page") or "")[:500] if embed else "", **_options(),
        "max_files": tp.MAX_FILES, "max_mb": app.max_attachment_mb,
    })
    ancestors = " ".join(tp.normalize_origin(o) for o in (app.allowed_origins or []) if tp.normalize_origin(o)) if embed else ""
    response["Content-Security-Policy"] = (
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src 'self' data: blob:; "
        f"connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors {ancestors or SELF}"
    )
    response["Referrer-Policy"] = "no-referrer"
    response["X-Content-Type-Options"] = "nosniff"
    return response
