"""
Changement de l'adresse e-mail d'un compte, appuyé sur allauth (``EmailAddress``).

La nouvelle adresse est enregistrée non vérifiée ; ``User.email`` ne change qu'à
l'ouverture du lien envoyé à cette adresse (``ACCOUNT_CHANGE_EMAIL`` : allauth la
rend alors principale et retire l'ancienne). D'ici là, connexion et notifications
restent sur l'ancienne adresse.
"""

from __future__ import annotations

import logging

from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction

logger = logging.getLogger(__name__)

SENT = "sent"  # lien envoyé, confirmation en attente
THROTTLED = "throttled"  # en attente, mais un lien vient déjà d'être envoyé (délai allauth)
CHANGED = "changed"  # adresse déjà vérifiée par ce compte : effective immédiatement

EMAIL_UNAVAILABLE = "Cette adresse e-mail n'est pas disponible. Choisissez-en une autre."


class EmailChangeError(Exception):
    """Demande refusée ; le message est destiné à l'utilisateur."""


def same_email(a, b) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def pending_address(user):
    """Adresse en attente de confirmation (``EmailAddress``), ou ``None``."""
    from allauth.account.models import EmailAddress

    return (
        EmailAddress.objects.filter(user=user, verified=False)
        .exclude(email__iexact=user.email or "")  # adresse actuelle jamais vérifiée : pas un changement
        .order_by("-pk").first()
    )


def pending_email(user) -> str | None:
    address = pending_address(user)
    return address.email if address else None


def email_taken(email: str, user) -> bool:
    """
    Adresse utilisée par un autre compte (casse ignorée). Une simple demande en attente
    ailleurs ne compte pas : elle permettrait de bloquer l'adresse d'autrui.
    """
    from allauth.account.models import EmailAddress

    return (
        get_user_model().objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
        or EmailAddress.objects.filter(email__iexact=email, verified=True).exclude(user=user).exists()
    )


def clean_new_email(user, email: str) -> str:
    """Adresse normalisée, ou ``ValidationError`` (invalide, ou utilisée par un autre compte)."""
    from allauth.account.adapter import get_adapter

    email = forms.EmailField(max_length=254).clean(email).lower()
    email = get_adapter().clean_email(email)
    if email_taken(email, user):
        raise forms.ValidationError(EMAIL_UNAVAILABLE)
    return email


def request_email_change(request, email: str) -> str:
    """
    Met ``email`` (issue de ``clean_new_email``) en attente et envoie le lien ;
    redemander l'adresse déjà en attente renvoie un lien. Une seule demande à la fois.
    """
    from allauth.account.internal.flows.email_verification import send_verification_email_to_address
    from allauth.account.models import EmailAddress
    from allauth.core import ratelimit

    user = request.user
    if same_email(email, user.email):
        raise EmailChangeError("Cette adresse est déjà celle de votre compte.")
    if not ratelimit.consume(request, action="manage_email", user=user):
        raise EmailChangeError("Trop de demandes. Réessayez dans une minute.")

    with transaction.atomic():
        others = EmailAddress.objects.filter(user=user, verified=False).exclude(email=email)
        address, _ = EmailAddress.objects.get_or_create(user=user, email=email)
        if address.verified:
            others.delete()
            address.user = user
            address.set_as_primary()
            return CHANGED
        others.exclude(email__iexact=user.email or "").delete()
    try:
        sent = send_verification_email_to_address(request, address)
    except Exception as exc:
        logger.exception("Lien de changement d'e-mail non planifié (utilisateur %s)", user.pk)
        raise EmailChangeError(
            "L'e-mail de confirmation n'a pas pu être envoyé. Demandez un nouveau lien dans quelques minutes."
        ) from exc
    return SENT if sent else THROTTLED


def cancel_email_change(user) -> None:
    """Abandonne la demande en cours : le lien déjà envoyé ne fonctionne plus."""
    address = pending_address(user)
    if address:
        address.delete()


def outcome_message(outcome: str, email: str) -> str:
    from allauth.account import app_settings

    if outcome == CHANGED:
        return f"Votre adresse e-mail est maintenant {email}."
    if outcome == THROTTLED:
        return f"Un e-mail vient déjà d'être envoyé à {email}. Attendez 3 minutes avant d'en demander un autre."
    return (
        f"Un lien de confirmation a été envoyé à {email}. Il est valable "
        f"{app_settings.EMAIL_CONFIRMATION_EXPIRE_DAYS} jours ; d'ici là, votre adresse actuelle reste active."
    )
