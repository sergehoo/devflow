# accounts/adapters.py

import uuid

from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse


class AccountAdapter(DefaultAccountAdapter):
    def populate_username(self, request, user):
        if not getattr(user, "username", None):
            user.username = f"user_{uuid.uuid4().hex[:24]}"

    # --- E-mails : toujours par Celery (AGENTS.md §6), jamais de SMTP dans la requête ---
    def send_mail(self, template_prefix, email, context):
        from allauth.core import context as allauth_context
        from django.contrib.sites.shortcuts import get_current_site

        request = allauth_context.request
        message = self.render_mail(template_prefix, email, {
            "request": request, "email": email, "current_site": get_current_site(request), **context,
        })
        html = next((body for body, mime in getattr(message, "alternatives", []) if mime == "text/html"), "")
        self._queue(message.subject, message.body, html, email)

    def send_confirmation_mail(self, request, emailconfirmation, signup):
        from allauth.account import app_settings
        from project.services.email_change import same_email

        address = emailconfirmation.email_address
        if signup or same_email(address.email, address.user.email):
            return super().send_confirmation_mail(request, emailconfirmation, signup)
        # Changement d'adresse : texte dédié, sans nom de compte (l'adresse n'est pas encore vérifiée).
        context = {
            "confirm_url": self.get_email_confirmation_url(request, emailconfirmation),
            "email": address.email,
            "expire_days": app_settings.EMAIL_CONFIRMATION_EXPIRE_DAYS,
        }
        self._queue(
            "[DevFlow] Confirmez votre nouvelle adresse e-mail",
            render_to_string("emails/email_change_confirm.txt", context),
            render_to_string("emails/email_change_confirm.html", context),
            address.email,
        )

    @staticmethod
    def _queue(subject, text, html, recipient):
        from project.tasks import send_account_email_task

        send_account_email_task.delay(subject, text, html, recipient)

    def add_message(self, request, level, message_template=None, *args, **kwargs):
        # Compte connecté : l'écran du profil annonce lui-même l'envoi du lien.
        if message_template == "account/messages/email_confirmation_sent.txt" and request.user.is_authenticated:
            return None
        return super().add_message(request, level, message_template, *args, **kwargs)

    # --- Confirmation ---
    def confirm_email(self, request, email_address):
        from project.services.email_change import email_taken, same_email

        user = email_address.user
        # allauth ne compare qu'aux adresses vérifiées : un compte créé entre-temps
        # (invitation, administration) avec cette adresse doit aussi bloquer.
        if not same_email(email_address.email, user.email) and email_taken(email_address.email, user):
            self.add_message(
                request, messages.ERROR, "account/messages/email_confirmation_failed.txt",
                {"email": email_address.email},
            )
            email_address.delete()  # la demande ne peut plus aboutir
            return False
        with transaction.atomic():
            return super().confirm_email(request, email_address)

    def get_email_verification_redirect_url(self, email_address):
        if not self.request.user.is_authenticated:
            return super().get_email_verification_redirect_url(email_address)
        # L'écran React n'affiche pas les messages Django : le résultat passe par l'URL.
        profile = "/app/profile" if settings.DEVFLOW_REACT_DEFAULT else reverse("profile_detail")
        return f"{profile}?email={'confirmed' if email_address.verified else 'failed'}"
