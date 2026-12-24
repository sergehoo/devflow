"""
Collecte sans API : formulaire existant (SDK), widget, formulaire public hébergé.

    DJANGO_SETTINGS_MODULE=ProjectFlow.settings.test python manage.py test project.tests_ticketing_public
"""
import re
from unittest import mock

from django.core import mail as django_mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings

from project import models as dm
from project.services import ticketing as svc
from project.services import ticketing_email as mail
from project.services import ticketing_public as tp
from project.tests_ticketing import PNG, TicketingFixture
from project.tests_ticketing_channels import ChannelFixture, raw_email

ORIGIN = "https://app.client.test"


class PublicIntakeTests(TicketingFixture):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(tp, "TOKEN_MIN_AGE", 0)  # délai anti-robot testé à part
        patcher.start()
        self.addCleanup(patcher.stop)

    def configure(self, user=None, **payload):
        payload = payload or {"modes": {"form": True, "widget": True, "hosted": True}, "allowed_origins": [ORIGIN, "https://app.client.test/"]}
        return self.api(user or self.owner).patch(f"/api/v1/ticket-applications/{self.app.pk}/collection/", payload,
                                                  content_type="application/json")

    def enabled(self):
        data = self.configure().json()
        self.app.refresh_from_db()
        return data

    def token(self, mode="hosted", origin=""):
        headers = {"HTTP_ORIGIN": origin} if origin else {}
        return self.client.get(f"/api/v1/public/apps/{self.app.public_key}/", {"mode": mode}, **headers)

    def submit(self, mode="hosted", origin="", ip="198.51.100.20", **fields):
        data = {"mode": mode, "form_token": self.token(mode, origin).json().get("form_token", ""), "title": "Écran de paiement figé",
                "description": "Le bouton reste grisé.", "email": "client@acme.test", "name": "Client Acme", **fields}
        headers = {"REMOTE_ADDR": ip, **({"HTTP_ORIGIN": origin} if origin else {})}
        return self.client.post(f"/api/v1/public/apps/{self.app.public_key}/tickets/", data, **headers)

    def test_configuration_is_admin_only_and_validated(self):
        self.assertEqual(self.configure(user=self.pm).status_code, 403)  # pas ticket.admin
        self.assertEqual(self.configure(user=self.bob).status_code, 404)  # autre workspace
        bad = self.configure(allowed_origins=["javascript:alert(1)"])
        self.assertEqual(bad.status_code, 400)
        data = self.enabled()
        self.assertTrue(data["public_key"].startswith("dfp_"))
        self.assertEqual(data["allowed_origins"], [ORIGIN])
        self.assertEqual(data["hosted_path"], f"/support/app/{self.app.public_slug}/")
        self.assertNotIn(self.secret, str(data))  # le secret HMAC n'est jamais renvoyé
        test = self.api(self.owner).post(f"/api/v1/ticket-applications/{self.app.pk}/collection/test/", {"mode": "form"},
                                         content_type="application/json").json()
        self.assertTrue(test["ok"], test)
        old = data["public_key"]
        rotated = self.api(self.owner).post(f"/api/v1/ticket-applications/{self.app.pk}/collection/rotate-key/").json()
        self.assertNotEqual(rotated["public_key"], old)
        self.assertEqual(self.client.get(f"/api/v1/public/apps/{old}/", {"mode": "hosted"}).status_code, 404)

    def test_hosted_form_page_and_submission(self):
        self.assertEqual(self.client.get("/support/app/inconnue/").status_code, 404)
        self.enabled()
        page = self.client.get(f"/support/app/{self.app.public_slug}/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("frame-ancestors 'self'", page["Content-Security-Policy"])
        self.assertContains(page, "Signaler un problème")
        self.assertNotContains(page, self.secret)
        embed = self.client.get(f"/support/app/{self.app.public_slug}/", {"embed": "1", "origin": ORIGIN})
        self.assertIn(f"frame-ancestors {ORIGIN}", embed["Content-Security-Policy"])

        res = self.submit()
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        ticket = dm.Ticket.objects.get(reference=body["reference"], workspace=self.ws)
        self.assertEqual((ticket.application, ticket.source, ticket.reporter_email), (self.app, "PORTAL", "client@acme.test"))
        self.assertTrue(body["tracking_code"])
        self.assertNotIn(body["tracking_code"], ticket.public_token_hash)
        self.assertTrue(ticket.events.filter(action="created", origin="PUBLIC").exists())

        no_mail = self.submit(email="", title="Autre problème constaté")
        self.assertEqual(no_mail.status_code, 400)  # e-mail obligatoire sur le formulaire public

    def test_token_honeypot_replay_and_speed(self):
        self.enabled()
        token = self.token().json()["form_token"]
        url = f"/api/v1/public/apps/{self.app.public_key}/tickets/"
        base = {"mode": "hosted", "title": "Lenteur générale", "email": "a@b.test"}
        self.assertEqual(self.client.post(url, {**base, "form_token": "forge"}).status_code, 400)
        self.assertEqual(self.client.post(url, {**base, "form_token": token, "website": "http://spam"}).status_code, 400)
        self.assertEqual(self.client.post(url, {**base, "form_token": token}).status_code, 201)
        self.assertEqual(self.client.post(url, {**base, "form_token": token, "title": "Autre"}).status_code, 409)  # jeton à usage unique
        with mock.patch.object(tp, "TOKEN_MIN_AGE", 60):
            fast = self.client.post(url, {**base, "form_token": self.token().json()["form_token"], "title": "Trop vite"})
        self.assertEqual(fast.status_code, 400)
        errors = self.api(self.owner).get(f"/api/v1/ticket-applications/{self.app.pk}/collection/").json()["channels"]["hosted"]
        self.assertIn("trop rapide", errors["last_error"]["reason"])

    def test_existing_form_requires_an_allowed_origin(self):
        self.enabled()
        ok = self.token("form", ORIGIN)
        self.assertEqual(ok["Access-Control-Allow-Origin"], ORIGIN)
        denied = self.token("form", "https://evil.test")
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", denied)
        forged = self.client.post(f"/api/v1/public/apps/{self.app.public_key}/tickets/",
                                  {"mode": "form", "form_token": ok.json()["form_token"], "title": "Sans origine"})
        self.assertEqual(forged.status_code, 403)  # sans en-tête Origin autorisé : refus côté serveur
        res = self.submit("form", ORIGIN, email="")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(dm.Ticket.objects.get(reference=res.json()["reference"], workspace=self.ws).source, "FORM")

    def test_duplicates_and_abusive_submissions(self):
        self.enabled()
        first = self.submit().json()
        again = self.submit()
        self.assertEqual((again.status_code, again.json()["reference"], again.json()["created"]), (200, first["reference"], False))
        self.assertNotIn("tracking_code", again.json())
        for n in range(3):
            self.submit(title=f"Problème numéro {n}")
        self.assertEqual(self.submit(title="Encore un problème").status_code, 429)  # 5 envois / 10 min par IP
        self.assertEqual(self.submit(title="Autre client", ip="198.51.100.99").status_code, 201)

    def test_attachments_are_validated(self):
        self.enabled()
        png = SimpleUploadedFile("capture.png", PNG, content_type="image/png")
        self.assertEqual(self.submit(attachments=[png]).status_code, 201)
        exe = SimpleUploadedFile("outil.exe", b"MZ\x90\x00binaire", content_type="application/octet-stream")
        self.assertEqual(self.submit(title="Pièce jointe refusée", attachments=[exe]).status_code, 400)

    def test_tracking_needs_the_code_and_shows_public_thread_only(self):
        self.enabled()
        created = self.submit().json()
        ticket = dm.Ticket.objects.get(reference=created["reference"], workspace=self.ws)
        svc.add_comment(ticket, body="Correctif en cours.", user=self.pm, visibility="PUBLIC")
        svc.add_comment(ticket, body="Note interne confidentielle", user=self.pm, visibility="INTERNAL")
        url = f"/api/v1/public/apps/{self.app.public_key}/track/"
        self.assertEqual(self.client.post(url, {"reference": created["reference"], "code": "mauvais"}).status_code, 404)
        data = self.client.post(url, {"reference": created["reference"].lower(), "code": created["tracking_code"]}).json()
        self.assertEqual(data["reference"], created["reference"])
        self.assertIn("Correctif en cours.", str(data["messages"]))
        self.assertNotIn("confidentielle", str(data))
        self.assertNotIn("client@acme.test", str(data))
        other, _ = self.make_app(self.other_ws, "beta-form")
        other.collection_modes, other.public_key = {"hosted": True}, tp.new_public_key()
        other.save()
        cross = self.client.post(f"/api/v1/public/apps/{other.public_key}/track/",
                                 {"reference": created["reference"], "code": created["tracking_code"]})
        self.assertEqual(cross.status_code, 404)  # référence d'un autre workspace

    def test_tracking_reply_and_download_with_the_code(self):
        self.enabled()
        created = self.submit().json()
        ticket = dm.Ticket.objects.get(reference=created["reference"], workspace=self.ws)
        base = f"/api/v1/public/apps/{self.app.public_key}/"
        data = {"reference": ticket.reference, "code": "incorrect", "body": "Voici la capture."}
        self.assertEqual(self.client.post(base + "reply/", data).status_code, 404)
        self.assertFalse(ticket.comments.exists())
        data["code"] = created["tracking_code"]
        res = self.client.post(base + "reply/", {**data, "attachments": [SimpleUploadedFile("capture.png", PNG, content_type="image/png")]})
        self.assertEqual(res.status_code, 201, res.content)
        message = res.json()["messages"][0]
        self.assertEqual((message["from"], message["body"], message["files"][0]["name"]), ("Vous", "Voici la capture.", "capture.png"))
        got = self.client.post(base + "download/", {**data, "attachment": message["files"][0]["id"]})
        self.assertEqual((got.status_code, b"".join(got.streaming_content)), (200, PNG))
        self.assertTrue(got["Content-Disposition"].startswith("attachment"))
        unsafe = [SimpleUploadedFile("facture.exe", b"texte", content_type="text/plain")]
        self.assertEqual(self.client.post(base + "reply/", {**data, "body": "Autre", "attachments": unsafe}).status_code, 400)
        dm.Ticket.objects.filter(pk=ticket.pk).update(status="CLOSED")
        self.assertEqual(self.client.post(base + "reply/", {**data, "body": "Encore"}).status_code, 409)
        self.assertEqual(ticket.comments.count(), 1)
        dm.ExternalApplication.objects.filter(pk=self.app.pk).update(status="SUSPENDED")
        self.assertEqual(self.client.post(base + "track/", data).status_code, 404)

    def test_disabled_modes_and_unknown_keys(self):
        self.assertEqual(self.client.get("/api/v1/public/apps/dfp_inconnue/", {"mode": "hosted"}).status_code, 404)
        self.configure(modes={"hosted": True, "widget": False})
        self.app.refresh_from_db()
        self.assertEqual(self.client.get(f"/support/app/{self.app.public_slug}/", {"embed": "1"}).status_code, 404)
        self.assertEqual(self.token("widget").status_code, 404)
        self.app.status = "SUSPENDED"
        self.app.save()
        self.assertEqual(self.client.get(f"/support/app/{self.app.public_slug}/").status_code, 404)


@override_settings(SITE_URL="https://devflow.example")
class EmailTrackingTests(ChannelFixture):
    """Page ``/support/suivi/`` : demandes reçues par e-mail, sans compte."""

    URL = "/support/suivi/"

    def setUp(self):
        super().setUp()
        cache.clear()

    def ticket_and_code(self, mailbox=None, **message):
        ticket = self.receive(raw_email(**message), mailbox).ticket
        ack = dm.TicketEmailMessage.objects.get(ticket=ticket, kind="ACK")
        return ticket, re.search(r"Code de suivi : (\S+)", ack.body_text)[1]

    def view(self, ticket, code, ip="198.51.100.7", **data):
        return self.client.post(self.URL, {"reference": ticket.reference, "code": code, **data}, REMOTE_ADDR=ip)

    def test_acknowledgement_gives_access_and_the_code_is_not_kept(self):
        ticket, code = self.ticket_and_code()
        ack = dm.TicketEmailMessage.objects.get(ticket=ticket, kind="ACK")
        self.assertIn("https://devflow.example/support/suivi/", ack.body_text)
        self.assertNotIn(code, ticket.public_token_hash)
        mail.send(ack.pk)
        self.assertIn(code, django_mail.outbox[-1].body)
        ack.refresh_from_db()
        self.assertEqual((ack.status, code in ack.body_text, "[masqué]" in ack.body_text), ("SENT", False, True))
        self.assertContains(self.view(ticket, code), ticket.title)
        quoted = self.receive(raw_email(subject="Nouvelle demande", body=f"Bonjour,\nCode de suivi : {code}\nMerci")).ticket
        self.assertNotIn(code, quoted.description)

    def test_no_link_nor_code_without_a_public_address(self):
        with override_settings(SITE_URL=""):
            ticket = self.receive(raw_email()).ticket
        body = dm.TicketEmailMessage.objects.get(ticket=ticket, kind="ACK").body_text
        self.assertNotIn("suivi", body.lower())
        self.assertEqual(ticket.public_token_hash, "")
        self.assertEqual(self.view(ticket, "").status_code, 404)  # sans code, aucun accès

    def test_a_code_opens_only_its_own_ticket(self):
        first, first_code = self.ticket_and_code(subject="Demande A")
        second, second_code = self.ticket_and_code(subject="Demande B", sender="autre@acme.test")
        crossed = self.view(second, first_code)
        self.assertEqual(crossed.status_code, 404)
        self.assertNotContains(crossed, "Demande", status_code=404)
        self.assertNotContains(crossed, first_code, status_code=404)
        self.assertEqual(self.view(first, second_code).status_code, 404)
        foreign, foreign_code = self.ticket_and_code(self.other_mailbox, subject="Demande Beta", to="support@beta.test")
        self.assertEqual(foreign.reference, first.reference)  # même référence dans deux workspaces
        self.assertNotEqual(foreign.workspace_id, first.workspace_id)
        self.assertContains(self.view(first, first_code), "Demande A")
        beta = self.view(foreign, foreign_code)
        self.assertContains(beta, "Demande Beta")
        self.assertNotContains(beta, "Demande A")

    def test_page_shows_only_the_public_thread(self):
        ticket, code = self.ticket_and_code(files=[("vue.png", PNG, "image", "png")])
        svc.assign(ticket, actor=self.owner, team_id=self.support.pk, assignee_id=self.agent1.pk)
        svc.add_comment(ticket, body="Pouvez-vous réessayer ?", user=self.agent1)
        svc.add_comment(ticket, body="Client difficile", visibility="INTERNAL", user=self.agent1,
                        files=[SimpleUploadedFile("interne.png", PNG, content_type="image/png")])
        svc.escalate(ticket, actor=self.owner, reason="Contrat sensible")
        task = svc.create_task(ticket, actor=self.owner)
        dm.Task.objects.filter(pk=task.pk).update(title="Migration confidentielle", status="DONE")
        task.refresh_from_db()
        svc.sync_from_task(task)
        page = self.view(ticket, code)
        text = page.content.decode()
        self.assertContains(page, "Pouvez-vous réessayer ?")
        self.assertContains(page, "vue.png")
        self.assertContains(page, "Statut modifié : Résolu")
        self.assertIn("<small>Support · ", text)
        self.assertNotIn("<small>Vous · ", text)  # la note automatique n'est pas attribuée au déclarant
        for hidden in ("Client difficile", "interne.png", "Contrat sensible", "confidentielle", self.agent1.username, "Escalade"):
            self.assertNotIn(hidden, text)
        self.assertEqual((page["Cache-Control"], page["Referrer-Policy"], page["X-Content-Type-Options"]),
                         ("private, no-store", "same-origin", "nosniff"))
        self.assertIn("frame-ancestors 'none'", page["Content-Security-Policy"])
        self.assertNotIn("script", page["Content-Security-Policy"])

    def test_attachments_are_downloaded_never_displayed(self):
        ticket, code = self.ticket_and_code(files=[("vue.png", PNG, "image", "png")])
        other, _code = self.ticket_and_code(subject="Autre", files=[("autre.png", PNG, "image", "png")])
        note = svc.add_comment(ticket, body="Interne", visibility="INTERNAL", user=self.owner,
                               files=[SimpleUploadedFile("interne.png", PNG, content_type="image/png")])
        res = self.view(ticket, code, action="download", attachment=ticket.attachments.get(original_name="vue.png").pk)
        self.assertEqual((res.status_code, b"".join(res.streaming_content)), (200, PNG))
        self.assertTrue(res["Content-Disposition"].startswith("attachment"))
        self.assertEqual((res["Content-Type"], res["Content-Security-Policy"], res["X-Content-Type-Options"]),
                         ("application/octet-stream", "sandbox", "nosniff"))
        for pk in (note.attachments.get().pk, other.attachments.get().pk, 999999):
            self.assertEqual(self.view(ticket, code, action="download", attachment=pk).status_code, 404)
        self.assertEqual(self.view(ticket, code, action="download", attachment="²").status_code, 400)

    def test_reply_reopens_the_ticket_and_warns_the_agent_without_sending_mail(self):
        ticket, code = self.ticket_and_code()
        svc.assign(ticket, actor=self.owner, team_id=self.support.pk, assignee_id=self.agent1.pk)
        svc.transition(ticket, "IN_PROGRESS", actor=self.agent1)
        svc.transition(ticket, "RESOLVED", actor=self.agent1)
        sent = dm.TicketEmailMessage.objects.filter(direction="OUT").count()
        res = self.view(ticket, code, action="reply", body="Toujours <b>bloqué</b>",
                        attachments=[SimpleUploadedFile("capture.png", PNG, content_type="image/png")])
        self.assertContains(res, "Votre réponse a été envoyée au support.")
        self.assertContains(res, "Toujours &lt;b&gt;bloqué&lt;/b&gt;")
        self.assertContains(res, "<small>Vous · ")
        ticket.refresh_from_db()
        comment = ticket.comments.get(body__startswith="Toujours")
        self.assertEqual((ticket.status, comment.visibility, comment.author, comment.attachments.get().original_name),
                         ("IN_PROGRESS", "PUBLIC", None, "capture.png"))
        self.assertTrue(dm.Notification.objects.filter(recipient=self.agent1, title__contains="Réponse du déclarant").exists())
        self.assertEqual(dm.TicketEmailMessage.objects.filter(direction="OUT").count(), sent)
        kept = self.view(ticket, code, action="reply", body="Texte à garder",
                         attachments=[SimpleUploadedFile("page.html", b"<p>", content_type="text/plain")])
        self.assertContains(kept, "Extension de fichier non autorisée.", status_code=400)
        self.assertContains(kept, "Texte à garder</textarea>", status_code=400)
        dm.Ticket.objects.filter(pk=ticket.pk).update(status="CLOSED")
        self.assertEqual(self.view(ticket, code, action="reply", body="Encore").status_code, 409)

    def test_only_wrong_codes_are_limited_per_address(self):
        ticket, code = self.ticket_and_code()
        neighbour, neighbour_code = self.ticket_and_code(subject="Voisin", sender="voisin@acme.test")
        for _ in range(30):  # tout un bureau derrière la même adresse IP
            self.assertEqual(self.view(ticket, code).status_code, 200)
        for _ in range(tp.TRACK_FAILURES):
            self.assertEqual(self.view(ticket, "faux").status_code, 404)
        self.assertEqual(self.view(ticket, "faux").status_code, 429)
        self.assertEqual(self.view(neighbour, neighbour_code).status_code, 200)  # l'erreur d'un collègue ne bloque pas les autres
        self.assertEqual(self.view(ticket, code, ip="203.0.113.9").status_code, 200)
        with mock.patch.object(tp, "TRACK_IP_FAILURES", 12):  # balayage de références
            for n in range(2):
                self.client.post(self.URL, {"reference": f"TCK-9{n:04d}", "code": "x"}, REMOTE_ADDR="198.51.100.7")
            self.assertEqual(self.view(neighbour, neighbour_code).status_code, 429)
        with mock.patch.object(tp, "TRACK_TICKET_MAX", 1):
            self.assertEqual(self.view(ticket, code, ip="203.0.113.9").status_code, 429)

    def test_replies_are_limited_per_ticket(self):
        ticket, code = self.ticket_and_code()
        for n in range(tp.REPLY_MAX):
            self.assertEqual(self.view(ticket, code, action="reply", body=f"Précision {n}").status_code, 200)
        self.assertEqual(self.view(ticket, code, action="reply", body="Une de trop", ip="203.0.113.9").status_code, 429)
        self.assertFalse(ticket.comments.filter(body="Une de trop").exists())

    def test_form_is_protected_and_closed_channels_give_nothing(self):
        ticket, code = self.ticket_and_code()
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(self.URL, {"reference": ticket.reference, "code": code}).status_code, 403)
        self.assertEqual(self.client.post(self.URL, {"reference": "TCK\x00", "code": "x" * 500}).status_code, 404)
        self.assertEqual(self.client.get(self.URL, {"reference": ticket.reference, "code": code}).content.count(ticket.title.encode()), 0)
        dm.TicketMailbox.objects.filter(pk=self.mailbox.pk).update(is_active=False)
        self.assertEqual(self.view(ticket, code).status_code, 404)
        dm.TicketMailbox.objects.filter(pk=self.mailbox.pk).update(is_active=True)
        dm.Ticket.objects.filter(pk=ticket.pk).update(public_token_hash="")  # purge des données personnelles
        self.assertEqual(self.view(ticket, code).status_code, 404)
