"""
Ticketing — choix de l'équipe d'après le contenu de la demande.

Ordre, pour un e-mail entrant (``plan``) :

1. règles de l'administrateur (``TicketRoutingRule``), par position croissante :
   application, catégorie, gravité, mots-clés, expéditeur ;
2. classement par IA, si la boîte l'autorise (``ai_routing``) ;
3. sans IA (désactivée, indisponible, quota atteint) : mots du message communs
   avec le nom et la description d'une seule équipe ;
4. sinon file de tri : jamais d'affectation au hasard.

Une seule équipe possible (étapes 2 à 4 sans objet) : le ticket lui revient directement.

Sécurité : l'e-mail est une donnée non fiable. La réponse du modèle est réduite à
une équipe **candidate du workspace**, une catégorie et une gravité connues ;
tout le reste est ignoré. La gravité « critique » (donc la priorité P1) n'est
jamais déduite d'un message : seuls une règle ou un agent peuvent l'imposer.

``plan`` ne contacte jamais le fournisseur IA : elle lève ``NeedsClassification``,
et l'appelant interroge le modèle **hors transaction** avant de la rappeler avec
le ``Verdict`` (aucun verrou n'est tenu pendant l'appel réseau).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass

from django.db.models import Q

from project import models as dm

logger = logging.getLogger("devflow.ticketing.routing")

T = dm.Ticket
R = dm.Ticket.Routing
C, SEV = T.Category, T.Severity

# Gravités qu'un message peut obtenir seul (« critique » : règle ou agent).
AUTO_SEVERITIES = (SEV.MAJOR, SEV.MINOR, SEV.TRIVIAL)


# ─── Texte ───────────────────────────────────────────────────────────────────

def fold(text: str) -> str:
    """Minuscules sans accents, espaces unifiés (les autres alphabets sont conservés)."""
    text = unicodedata.normalize("NFKD", (text or "").replace("’", "'"))
    return re.sub(r"\s+", " ", "".join(c for c in text if not unicodedata.combining(c)).lower()).strip()


def keyword_regex(word: str):
    """Mot ou expression entière (pluriel accepté) ; ``factur*`` accepte toutes les terminaisons."""
    word = fold(word)
    prefix, word = word.endswith("*"), word.rstrip("* ")
    if not word:
        return None
    return re.compile(rf"(?<!\w){re.escape(word)}" + ("" if prefix else r"(?:s|x|es)?(?!\w)"))


def matched_keyword(folded: str, words) -> str:
    """Premier mot-clé présent dans un texte déjà passé par ``fold``."""
    for word in words or []:
        regex = keyword_regex(str(word))
        if regex and regex.search(folded):
            return str(word)
    return ""


def matched_sender(sender: str, patterns) -> str:
    """Premier motif (adresse, domaine ou domaine parent) correspondant à l'expéditeur."""
    sender = (sender or "").strip().lower()
    domain = sender.rsplit("@", 1)[-1]
    for raw in patterns or []:
        p = str(raw).strip().lower().lstrip("@")
        if sender and p and (sender == p or domain == p or domain.endswith("." + p)):
            return p
    return ""


# ─── Résultats ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Verdict:
    """Classement validé du modèle. ``answered`` faux : IA absente ou réponse inexploitable."""

    answered: bool = False
    team_id: int | None = None
    category: str = ""
    severity: str = ""
    confidence: int = 0
    reason: str = ""


@dataclass(frozen=True)
class Decision:
    team: dm.Team | None
    method: str
    reason: str
    confidence: int | None = None
    rule: dm.TicketRoutingRule | None = None
    category: str = ""
    severity: str = ""


class NeedsClassification(Exception):
    """Les règles ne suffisent pas : un classement IA est attendu (à faire hors transaction)."""

    def __init__(self, workspace, subject: str, body: str, teams: list):
        super().__init__("classement IA requis")
        self.workspace, self.subject, self.body, self.teams = workspace, subject, body, teams


class _NeedsQualification(Exception):
    """Une règle portant sur la catégorie ou la gravité est atteinte avant qu'elles soient connues."""


# ─── Règles ──────────────────────────────────────────────────────────────────

def find_rule(*, workspace_id: int, application_id: int, text: str, sender: str, category: str | None,
              severity: str | None) -> tuple[dm.TicketRoutingRule, str] | None:
    """
    Première règle applicable et sa justification. ``category`` / ``severity`` à
    ``None`` : pas encore qualifié — ``_NeedsQualification`` si une règle en dépend.
    """
    rules = dm.TicketRoutingRule.objects.filter(workspace_id=workspace_id, is_active=True, team__is_archived=False).filter(
        Q(application__isnull=True) | Q(application_id=application_id)).select_related("team").order_by("position", "id")
    folded = fold(text)
    for rule in rules:
        why = []
        if rule.keywords:
            word = matched_keyword(folded, rule.keywords)
            if not word:
                continue
            why.append(f"mot-clé « {word} »")
        if rule.senders:
            pattern = matched_sender(sender, rule.senders)
            if not pattern:
                continue
            why.append(f"expéditeur « {pattern} »")
        if (rule.category and category is None) or (rule.severity and severity is None):
            raise _NeedsQualification
        if (rule.category and rule.category != category) or (rule.severity and rule.severity != severity):
            continue
        if rule.category:
            why.append(f"catégorie {C(rule.category).label.lower()}")
        if rule.severity:
            why.append(f"gravité {SEV(rule.severity).label.lower()}")
        return rule, f"Règle « {rule.name} »" + (f" : {', '.join(why)}" if why else "")
    return None


# ─── Heuristiques locales (aucun envoi à l'extérieur) ────────────────────────

CATEGORY_WORDS = (
    (C.ACCESS, ("mot de passe", "connexion impossible", "me connecter", "se connecter", "login", "droit d'acces", "acces refuse",
                "demande d'acces", "authentification", "identifiant", "probleme de connexion", "compte bloque", "creation de compte", "password")),
    (C.INCIDENT, ("indisponible", "panne", "ne repond plus", "hors service", "inaccessible", "coupure", "interruption de service",
                  "tous les utilisateurs")),
    (C.BUG, ("erreur", "bug", "anomalie", "dysfonctionnement", "plantage", "plante", "crash", "ne fonctionne pas", "ne fonctionne plus", "ne marche pas", "ne marche plus")),
    (C.FEATURE, ("serait bien", "souhaiterai*", "nouvelle fonctionnalite", "amelioration", "evolution", "pourriez-vous ajouter")),
    (C.QUESTION, ("comment", "est-il possible", "question", "savoir si", "ou trouver", "how to")),
)
MAJOR_WORDS = ("urgent", "urgence", "bloquant", "bloque", "bloquee", "indisponible", "panne", "hors service", "tous les utilisateurs",
               "plusieurs utilisateurs", "ne fonctionne plus", "ne marche plus", "perte de donnees")

# Mots trop courants dans les noms d'équipe ou les messages pour désigner un service.
GENERIC = set("""
equipe service services team pole direction departement cellule groupe support projet projets responsable gestion demande demandes
probleme problemes question questions besoin utilisateur utilisateurs application applications entreprise interne externe general
avec dans pour sans sous vers chez plus tous tout toute toutes nous vous leur leurs elle elles sont etre avoir cette cela ainsi
bonjour merci cordialement message mail email madame monsieur aide suivi traitement traiter
""".split())


def qualify(folded: str) -> tuple[str, str]:
    """(catégorie ou "", gravité) d'après des mots entiers ; jamais « critique »."""
    category = next((c for c, words in CATEGORY_WORDS if matched_keyword(folded, words)), "")
    return category, SEV.MAJOR if matched_keyword(folded, MAJOR_WORDS) else SEV.MINOR


def _words(text: str) -> dict[str, str]:
    """Mots significatifs, au singulier → forme lue."""
    return {w.rstrip("sx"): w for w in re.findall(r"[^\W\d_]{4,}", fold(text)) if w not in GENERIC and w.rstrip("sx") not in GENERIC}


def team_scope(team: dm.Team) -> str:
    """Description de l'équipe en texte brut (elle est saisie en texte riche)."""
    from project.templatetags.devflow_extras import plain_text

    return plain_text(team.description)


def guess_team(text: str, teams: list) -> tuple[dm.Team, list[str]] | None:
    """
    Équipe dont le nom (2 points par mot) ou la description (1 point) recoupe le
    message, à partir de 2 points et sans ex æquo ; ``None`` sinon.
    """
    seen = _words(text)
    scored = []
    for team in teams:
        name, described = _words(team.name), _words(team_scope(team))
        hits = [w for w in {**described, **name} if w in seen]
        score = sum(2 if w in name else 1 for w in hits)
        if score:
            scored.append((score, team, sorted(seen[w] for w in hits)))
    scored.sort(key=lambda x: -x[0])
    if not scored or scored[0][0] < 2 or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None
    return scored[0][1], scored[0][2]


# ─── Décision ────────────────────────────────────────────────────────────────

def candidate_teams(app: dm.ExternalApplication) -> list:
    """Équipes proposables : celles de l'application si elle en déclare, sinon toutes celles du workspace."""
    active = dm.Team.objects.filter(workspace_id=app.workspace_id, is_archived=False, is_active=True).order_by("name")
    return list(active.filter(supported_applications=app) or active)[:60]


def _triage(mailbox, why: str, **qualification) -> Decision:
    team = mailbox.triage_team or mailbox.application.default_team
    if team is not None and team.is_archived:
        team = None
    return Decision(team=team, method=R.TRIAGE, reason=why, **qualification)


def plan(mailbox: dm.TicketMailbox, *, subject: str, body: str, sender: str, verdict: Verdict | None = None) -> Decision:
    """Équipe, catégorie et gravité d'un nouvel e-mail (cf. en-tête du module). Lecture seule."""
    app = mailbox.application
    text = f"{subject}\n{body}"
    context = {"workspace_id": mailbox.workspace_id, "application_id": app.pk, "text": text, "sender": sender}
    category, severity = qualify(fold(text))
    fallback = mailbox.default_category if mailbox.default_category in C.values else C.QUESTION

    def by_rule(found):
        rule, why = found
        return Decision(team=rule.team, method=R.RULE, reason=why, rule=rule, category=category or fallback, severity=severity)

    if verdict is None:
        try:
            found = find_rule(**context, category=None, severity=None)
        except _NeedsQualification:
            found = None
        if found:
            return by_rule(found)
        teams = candidate_teams(app)
        if len(teams) == 1 and mailbox.triage_team_id in (None, teams[0].pk):  # rien à choisir : ni IA, ni tri
            return Decision(team=teams[0], method=R.DEFAULT, reason=f"Seule équipe possible : {teams[0].name}.",
                            category=category or fallback, severity=severity)
        if mailbox.ai_routing and teams:
            raise NeedsClassification(mailbox.workspace, subject, body, teams)
        verdict = Verdict()

    category = verdict.category or category
    severity = verdict.severity or severity
    found = find_rule(**context, category=category or fallback, severity=severity)
    if found:
        return by_rule(found)
    qualification = {"category": category or fallback, "severity": severity}
    teams = candidate_teams(app)  # relues : l'appel IA a pu durer
    if verdict.answered:
        team = next((t for t in teams if t.pk == verdict.team_id), None)
        if team and verdict.confidence >= mailbox.ai_min_confidence:
            return Decision(team=team, method=R.AI, reason=verdict.reason or "Classement d'après le contenu.",
                            confidence=verdict.confidence, **qualification)
        hint = f"suggestion « {team.name} » à {verdict.confidence} %, sous le seuil de {mailbox.ai_min_confidence} %" if team else \
            "aucune équipe ne correspond clairement"
        return _triage(mailbox, f"IA peu sûre : {hint}.", confidence=verdict.confidence if team else None, **qualification)
    guess = guess_team(text, teams)
    if guess:
        team, words = guess
        return Decision(team=team, method=R.KEYWORDS, reason=f"Mots en commun avec l'équipe : {', '.join(words[:5])}.", **qualification)
    return _triage(mailbox, "Aucune règle ne correspond et le contenu ne désigne pas une équipe.", **qualification)


def classify(need: NeedsClassification) -> Verdict:
    """Appel au fournisseur IA (hors transaction). Ne lève jamais : ``Verdict()`` ⇒ heuristique puis file de tri."""
    from project.services.ai.services.ticket_assist import classify_email

    try:
        return classify_email(need.workspace, need.subject, need.body, need.teams)
    except Exception:  # classement facultatif : le ticket doit être créé dans tous les cas
        logger.warning("ticket routing: AI classification failed", exc_info=True)
        return Verdict()


def ai_provider_names() -> list[str]:
    """Fournisseurs susceptibles de recevoir le contenu (affichés à l'administrateur) ; vide sans IA."""
    from project.services.ai.factory import get_ai_provider

    try:
        provider = get_ai_provider()
        if not provider.is_available():
            return []
        return [p.name for p in getattr(provider, "providers", None) or [provider]]
    except Exception:
        return []


__all__ = ["Decision", "NeedsClassification", "Verdict", "ai_provider_names", "classify", "find_rule", "fold", "guess_team",
           "matched_keyword", "matched_sender", "plan", "qualify", "team_scope"]
