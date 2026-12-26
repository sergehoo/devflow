"""
Changement d'adresse e-mail : effectif seulement après confirmation par lien.

    DJANGO_SETTINGS_MODULE=ProjectFlow.settings.test python manage.py test project.tests_email_change
"""

import re
from unittest import mock

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from project import models as dm
from project.services.email_change import EMAIL_UNAVAILABLE
from project.tasks import send_account_email_task

User = get_user_model()
STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
API = "/api/v1/auth/email/"
FORM = "/api/v1/forms/profile/"
OLD, NEW, PASSWORD = "awa@x.test", "awa.nouvelle@x.test", "Mdp-2026-solide!"


@override_settings(STORAGES=STORAGES, DEVFLOW_REACT_DEFAULT=True)
class EmailChangeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("awa", OLD, PASSWORD, first_name="Awa", last_name="Koné")
        cls.bob = User.objects.create_user("bob", "Bob@x.test", PASSWORD, first_name="Bob", last_name="Secret")
        EmailAddress.objects.create(user=cls.user, email=OLD, verified=True, primary=True)
        EmailAddress.objects.create(user=cls.bob, email="bob@x.test", verified=True, primary=True)
        ws = dm.Workspace.objects.create(name="Alpha", owner=cls.user)
        dm.UserProfile.objects.update_or_create(user=cls.user, defaults={"workspace": ws})
        dm.TeamMembership.objects.create(user=cls.user, workspace=ws)

    def setUp(self):
        cache.clear()  # quotas allauth
        patcher = mock.patch("project.tasks.send_account_email_task.delay")
        self.delay = patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(self.user)

    def ask(self, email, client=None):
        return (client or self.client).post(API, {"email": email}, content_type="application/json")

    def current(self, user=None):
        return User.objects.get(pk=(user or self.user).pk).email

    def link(self, index=-1):
        """Chemin de confirmation contenu dans un e-mail planifié."""
        return re.search(r"/accounts/confirm-email/[^\s\"]+", self.delay.call_args_list[index].args[1]).group()

    def profile_payload(self, **extra):
        fields = self.client.get(FORM).json()["fields"]
        data = {f["name"]: f["value"] for f in fields if f["type"] != "file" and f["value"] not in (None, False)}
        return {"performance_score": "0", "velocity_contribution": "0", **data, **extra}

    # --- Demande ---
    def test_request_is_pending_and_old_address_stays_active(self):
        res = self.ask("  Awa.Nouvelle@x.test ")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["me"]["email"], res.json()["me"]["pending_email"]), (OLD, NEW))
        self.assertIn(NEW, res.json()["message"])
        self.assertEqual(self.current(), OLD)
        self.assertEqual(self.client.get("/api/v1/auth/me/").json()["pending_email"], NEW)
        self.assertFalse(EmailAddress.objects.get(user=self.user, email=NEW).verified)
        # Planifié par Celery vers la nouvelle adresse seulement, rien d'envoyé dans la requête.
        self.delay.assert_called_once()
        self.assertEqual(self.delay.call_args.args[3], NEW)
        self.assertEqual(mail.outbox, [])
        # L'ancienne adresse ouvre toujours une session ; la nouvelle pas encore.
        login = lambda email: Client().post("/api/v1/auth/login/", {"login": email, "password": PASSWORD}, content_type="application/json").status_code
        with mock.patch("rest_framework.authentication.SessionAuthentication.enforce_csrf"):
            self.assertEqual((login(OLD), login(NEW)), (200, 403))
        self.assertEqual(self.current(), OLD)

    def test_email_content_and_task(self):
        self.ask(NEW)
        subject, text, html, to = self.delay.call_args.args
        self.assertIn(self.link(), html)
        self.assertNotIn(OLD, text + html)  # destinataire pas encore vérifié : aucune donnée du compte
        self.assertNotIn("Koné", text + html)
        self.assertEqual(send_account_email_task.apply(args=[subject, text, html, to]).get(), {"ok": True})
        self.assertEqual((mail.outbox[0].to, mail.outbox[0].subject), ([NEW], subject))

    def test_profile_forms_no_longer_replace_the_address(self):
        res = self.client.post(FORM, self.profile_payload(email=NEW))
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn(NEW, res.json()["messages"][-1])
        self.assertEqual((self.current(), self.delay.call_count), (OLD, 1))
        EmailAddress.objects.filter(email=NEW).delete()
        res = self.client.post("/profile/update/", self.profile_payload(email="autre@x.test", first_name="Awa", last_name="Diop"))
        self.assertEqual(res.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual((self.user.email, self.user.last_name), (OLD, "Diop"))
        for url in ("/profile/?classic=1", "/profile/update/?classic=1"):
            page = self.client.get(url)
            self.assertContains(page, "Confirmation en attente")
            self.assertContains(page, "autre@x.test")

    def test_unchanged_or_missing_address_requests_nothing(self):
        for extra in ({}, {"email": OLD}, {"email": OLD.upper()}):
            self.assertEqual(self.client.post(FORM, self.profile_payload(**extra)).status_code, 200)
        self.assertEqual(self.ask(OLD).status_code, 400)
        self.assertEqual(self.ask("pas-une-adresse").status_code, 400)
        self.assertEqual(self.ask("").status_code, 400)
        self.assertEqual((self.current(), EmailAddress.objects.filter(user=self.user).count()), (OLD, 1))
        self.delay.assert_not_called()

    def test_requires_a_session(self):
        self.assertIn(self.ask(NEW, Client()).status_code, (401, 403))

    # --- Confirmation ---
    def test_confirmation_replaces_the_address(self):
        self.ask(NEW)
        res = self.client.get(self.link())
        self.assertRedirects(res, "/app/profile?email=confirmed", fetch_redirect_response=False)
        me = self.client.get("/api/v1/auth/me/").json()  # session conservée
        self.assertEqual((me["email"], me["pending_email"]), (NEW, None))
        self.assertEqual(list(EmailAddress.objects.filter(user=self.user).values_list("email", "verified", "primary")), [(NEW, True, True)])
        self.assertEqual(Client().get(self.link()).status_code, 200)  # lien à usage unique : page « expiré »
        self.assertEqual(self.current(), NEW)

    def test_confirmation_from_a_browser_without_session(self):
        self.ask(NEW)
        res = Client().get(self.link())
        self.assertRedirects(res, "/accounts/login/", fetch_redirect_response=False)
        self.assertEqual(self.current(), NEW)

    def test_new_request_or_cancel_disables_the_previous_link(self):
        self.ask("faute@x.test")
        self.ask(NEW)
        Client().get(self.link(0))
        self.assertEqual(self.current(), OLD)
        res = self.client.delete(API)
        self.assertEqual((res.status_code, res.json()["me"]["pending_email"]), (200, None))
        Client().get(self.link(1))
        self.assertEqual(self.current(), OLD)
        self.assertEqual(list(EmailAddress.objects.filter(user=self.user).values_list("email", flat=True)), [OLD])

    def test_resend_keeps_the_link_valid_and_is_rate_limited(self):
        self.ask(NEW)
        res = self.ask(NEW)
        self.assertEqual((res.status_code, res.json()["outcome"], self.delay.call_count), (200, "throttled", 1))
        cache.clear()
        self.assertEqual((self.ask(NEW).json()["outcome"], self.delay.call_count), ("sent", 2))
        self.client.get(self.link(0))
        self.assertEqual(self.current(), NEW)

    def test_requests_are_limited_per_user(self):
        codes = [self.ask(f"cible{i}@x.test").status_code for i in range(11)]
        self.assertEqual((codes[:10], codes[10], self.delay.call_count), ([200] * 10, 400, 10))

    # --- Adresse déjà prise ---
    def test_taken_address_is_refused_without_naming_the_owner(self):
        self.bob.emailaddress_set.all().delete()  # connue seulement par User.email, avec majuscule
        for res in (self.ask("bob@X.test"), self.client.post(FORM, self.profile_payload(email="bob@x.test"))):
            self.assertEqual((res.status_code, res.json()), (400, {"email": [EMAIL_UNAVAILABLE]}))
        EmailAddress.objects.create(user=self.bob, email="bob.second@x.test", verified=True)
        self.assertEqual(self.ask("bob.second@x.test").status_code, 400)
        self.assertEqual((self.current(), self.client.get("/api/v1/auth/me/").json()["pending_email"]), (OLD, None))
        self.delay.assert_not_called()

    def test_address_taken_between_request_and_confirmation(self):
        self.ask(NEW)
        User.objects.create_user("invite", NEW.upper(), PASSWORD)  # compte créé entre-temps, sans EmailAddress
        res = self.client.get(self.link())
        self.assertRedirects(res, "/app/profile?email=failed", fetch_redirect_response=False)
        me = self.client.get("/api/v1/auth/me/").json()  # demande abandonnée, l'ancienne adresse reste
        self.assertEqual((me["email"], me["pending_email"]), (OLD, None))
        self.assertTrue(EmailAddress.objects.get(user=self.user, email=OLD).primary)

    def test_pending_request_does_not_block_the_real_owner(self):
        self.ask(NEW)
        other = Client()
        other.force_login(self.bob)
        self.assertEqual(self.ask(NEW, other).status_code, 200)
        cache.clear()
        self.ask(NEW, other)
        other.get(self.link())
        self.assertEqual((self.current(self.bob), self.current()), (NEW, OLD))
        self.client.get(self.link(0))  # la demande concurrente arrive trop tard
        self.assertEqual((self.current(self.bob), self.current()), (NEW, OLD))

    # --- Comptes sans adresse vérifiée (créés par l'administration) ou déjà désynchronisés ---
    def test_account_without_verified_address_keeps_its_current_one(self):
        EmailAddress.objects.filter(user=self.user).update(verified=False, primary=False)
        self.assertIsNone(self.client.get("/api/v1/auth/me/").json()["pending_email"])
        self.ask(NEW)
        self.assertEqual(self.current(), OLD)
        for action in ("action_primary", "action_remove"):  # ancienne page allauth neutralisée
            for email in (NEW, OLD):
                self.assertEqual(self.client.post("/accounts/email/", {action: "", "email": email}).status_code, 302)
        self.assertEqual(self.current(), OLD)
        self.client.get(self.link())
        self.assertEqual(self.current(), NEW)

    def test_own_verified_address_is_effective_immediately(self):
        User.objects.filter(pk=self.user.pk).update(email="jamais.confirmee@x.test")  # ancien défaut
        res = self.ask(OLD)
        self.assertEqual((res.json()["outcome"], res.json()["me"]["email"], res.json()["me"]["pending_email"]), ("changed", OLD, None))
        self.delay.assert_not_called()

    # --- File Celery ---
    def test_broker_failure_is_reported_and_can_be_retried(self):
        self.delay.side_effect = OSError("broker")
        res = self.ask(NEW)
        self.assertEqual(res.status_code, 400)
        self.assertIn("n'a pas pu être envoyé", res.json()["email"][0])
        self.assertEqual((self.current(), mail.outbox), (OLD, []))
        self.delay.side_effect = None
        cache.clear()
        self.assertEqual(self.ask(NEW).json()["outcome"], "sent")

    def test_other_account_emails_also_go_through_celery(self):
        res = Client().post("/accounts/password/reset/", {"email": OLD})
        self.assertEqual(res.status_code, 302)
        self.assertEqual((self.delay.call_args.args[3], mail.outbox), (OLD, []))
        res = Client().post("/accounts/signup/", {"email": "neuf@x.test", "password1": PASSWORD, "password2": PASSWORD,
                                                  "first_name": "N", "last_name": "F"})
        self.assertEqual(res.status_code, 302, res.content[:300])
        self.assertEqual((self.delay.call_args.args[3], mail.outbox), ("neuf@x.test", []))
        Client().get(self.link())
        self.assertTrue(EmailAddress.objects.get(email="neuf@x.test").verified)
