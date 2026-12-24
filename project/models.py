from decimal import Decimal

from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from project.utils.codes import unique_slug, next_sequential_code


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeleteModel(models.Model):
    is_archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True

    def archive(self):
        self.is_archived = True
        self.archived_at = timezone.now()
        self.save(update_fields=["is_archived", "archived_at", "updated_at"])


class Workspace(TimeStampedModel, SoftDeleteModel):
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    description = models.TextField(blank=True)
    logo = models.ImageField(upload_to="devflow/workspaces/logos/", null=True, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_workspaces",
    )
    is_active = models.BooleanField(default=True)
    timezone = models.CharField(max_length=64, default="Africa/Abidjan")
    quarter_label = models.CharField(max_length=30, blank=True, help_text="Ex: Q2 2026")

    # ─── Papier en-tête (utilisé pour les PDF facture, devis, etc.) ───
    legal_name = models.CharField(max_length=200, blank=True,
                                  help_text="Raison sociale complète (ex: SARL DATARIUM)")
    tagline = models.CharField(max_length=120, blank=True,
                               help_text="Slogan affiché en pied de page (ex: DIGITAL & TECHNOLOGIES)")
    legal_rccm = models.CharField(max_length=60, blank=True,
                                  help_text="Numéro RCCM")
    legal_cc = models.CharField(max_length=60, blank=True,
                                help_text="Numéro Compte Contribuable")
    legal_tax_id = models.CharField(max_length=60, blank=True,
                                    help_text="Identifiant fiscal / TVA")
    address_line1 = models.CharField(max_length=200, blank=True)
    address_line2 = models.CharField(max_length=200, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=120, blank=True)
    country = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    website = models.URLField(blank=True)
    email = models.EmailField(blank=True)
    bank_details = models.TextField(blank=True,
                                    help_text="IBAN / RIB / coordonnées bancaires affichées sur la facture")
    invoice_footer_text = models.TextField(blank=True,
                                           help_text="Mentions légales additionnelles (TVA non applicable, etc.)")
    accent_color = models.CharField(max_length=20, default="#F4722B",
                                    help_text="Couleur de la barre orange du papier en-tête")

    class Meta:
        ordering = ["name"]
        verbose_name = "Workspace"
        verbose_name_plural = "Workspaces"

    def __str__(self):
        return self.name

    @property
    def logo_url(self):
        if self.logo:
            return self.logo.url
        return None

    @property
    def initials(self):
        return (self.name[:2] if self.name else "WS").upper()

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            index = 1
            while Workspace.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                index += 1
                slug = f"{base_slug}-{index}"
            self.slug = slug
        super().save(*args, **kwargs)


class Team(TimeStampedModel, SoftDeleteModel):
    class TeamType(models.TextChoices):
        BACKEND = "BACKEND", "Backend"
        FRONTEND = "FRONTEND", "Frontend"
        DEVOPS = "DEVOPS", "DevOps"
        QA = "QA", "QA / Test"
        DATA = "DATA", "Data"
        MOBILE = "MOBILE", "Mobile"
        SECURITY = "SECURITY", "Sécurité"
        PRODUCT = "PRODUCT", "Produit"
        DESIGN = "DESIGN", "Design"
        OTHER = "OTHER", "Autre"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="teams")
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    team_type = models.CharField(max_length=20, choices=TeamType.choices, default=TeamType.OTHER)
    lead = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="led_teams",
    )
    color = models.CharField(max_length=20, default="#7C6FF7")
    velocity_target = models.PositiveIntegerField(default=0)
    velocity_current = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [("workspace", "name")]
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} · {self.workspace.name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class TeamMembership(TimeStampedModel):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrateur"
        CTO = "CTO", "CTO"
        PM = "PM", "Project Manager"
        PRODUCT_OWNER = "PO", "Product Owner"
        SCRUM_MASTER = "SM", "Scrum Master"
        TECH_LEAD = "TECH_LEAD", "Tech Lead"
        DEVELOPER = "DEVELOPER", "Développeur"
        QA = "QA", "QA"
        DEVOPS = "DEVOPS", "DevOps"
        DESIGNER = "DESIGNER", "Designer"
        ANALYST = "ANALYST", "Analyste"
        VIEWER = "VIEWER", "Observateur"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Actif"
        ON_LEAVE = "ON_LEAVE", "En congé"
        REMOTE = "REMOTE", "Télétravail"
        INACTIVE = "INACTIVE", "Inactif"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="memberships")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="memberships", null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devflow_memberships")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.DEVELOPER)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    job_title = models.CharField(max_length=120, blank=True)
    capacity_points = models.PositiveIntegerField(default=0)
    current_load_percent = models.PositiveSmallIntegerField(default=0)
    avatar_color = models.CharField(max_length=32, blank=True)
    joined_at = models.DateField(default=timezone.now)

    class Meta:
        ordering = ["-status", "user__last_name", "user__first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user", "team"],
                name="uniq_membership_with_team",
                condition=Q(team__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="uniq_membership_no_team",
                condition=Q(team__isnull=True),
            ),
        ]

    def __str__(self):
        return f"{self.user.get_full_name()} · {self.workspace}"

    def save(self, *args, **kwargs):
        # Couleur d'avatar par défaut basée sur l'ID utilisateur (palette stable)
        if not self.avatar_color and self.user_id:
            palette = [
                "#7C6FF7", "#FF4E00", "#0EA5C9", "#22C55E", "#F59E0B",
                "#EF4444", "#8B5CF6", "#EC4899", "#14B8A6", "#F97316",
            ]
            self.avatar_color = palette[self.user_id % len(palette)]
        super().save(*args, **kwargs)


def compute_risk_score(project):
    score = 0
    today = timezone.now().date()

    # ── retard
    if project.target_date:
        delay = (today - project.target_date).days
        if delay > 0:
            score += min(delay * 2, 40)  # max 40 pts

    # ── progression vs temps
    if project.start_date and project.target_date:
        total_days = (project.target_date - project.start_date).days or 1
        elapsed_days = (today - project.start_date).days
        expected_progress = max(0, min(100, (elapsed_days / total_days) * 100))

        gap = expected_progress - (project.progress_percent or 0)
        if gap > 0:
            score += min(gap, 30)

    # ── progression faible
    if project.progress_percent < 20:
        score += 10

    # ── clamp final
    return min(score, 100)


class UserProfile(TimeStampedModel):
    class Seniority(models.TextChoices):
        INTERN = "INTERN", "Stagiaire"
        JUNIOR = "JUNIOR", "Junior"
        MID = "MID", "Intermédiaire"
        SENIOR = "SENIOR", "Senior"
        LEAD = "LEAD", "Lead"
        EXPERT = "EXPERT", "Expert"

    class ContractType(models.TextChoices):
        FULL_TIME = "FULL_TIME", "Temps plein"
        PART_TIME = "PART_TIME", "Temps partiel"
        FREELANCE = "FREELANCE", "Freelance"
        INTERN = "INTERN", "Stage"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="user_profiles",
    )

    # ───────────── Infos générales ─────────────
    job_title = models.CharField(max_length=120, blank=True)
    seniority = models.CharField(
        max_length=20,
        choices=Seniority.choices,
        default=Seniority.JUNIOR,
    )
    contract_type = models.CharField(
        max_length=20,
        choices=ContractType.choices,
        default=ContractType.FULL_TIME,
    )

    avatar = models.ImageField(
        upload_to="devflow/users/avatars/",
        null=True,
        blank=True,
    )
    phone = models.CharField(max_length=30, blank=True)
    location = models.CharField(max_length=120, blank=True)

    # ───────────── Capacité & workload ─────────────
    capacity_hours_per_day = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=8,
        help_text="Capacité théorique par jour",
    )

    capacity_hours_per_week = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=40,
    )

    availability_percent = models.PositiveSmallIntegerField(
        default=100,
        help_text="Disponibilité actuelle (%)",
    )

    # ───────────── Coûts & facturation ─────────────
    cost_per_day = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Coût interne journalier",
    )

    billable_rate_per_day = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Tarif de vente journalier",
    )

    currency = models.CharField(max_length=10, default="XOF")

    # ───────────── Suivi performance ─────────────
    performance_score = models.PositiveSmallIntegerField(default=0)
    velocity_contribution = models.PositiveIntegerField(default=0)

    # ───────────── Flags ─────────────
    is_billable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    # ───────────── Méta ─────────────
    joined_company_at = models.DateField(null=True, blank=True)

    # ───────────── Hiérarchie ─────────────
    # Seul le N+1 est stocké : N+2, N+3… se déduisent de la chaîne
    # (voir management_chain()).
    manager = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
        help_text="Manager direct (N+1), dans le même workspace.",
    )

    class Meta:
        unique_together = [("user", "workspace")]
        ordering = ["user__username"]

    def __str__(self):
        return f"{self.user} · {self.get_seniority_display()}"

    def clean(self):
        super().clean()
        manager = self.manager
        if manager is None:
            return
        if (self.pk and manager.pk == self.pk) or manager.user_id == self.user_id:
            raise ValidationError({"manager": "Un collaborateur ne peut pas être son propre manager."})
        if manager.workspace_id != self.workspace_id:
            raise ValidationError({"manager": "Le manager doit appartenir au même workspace."})
        if self.pk:
            seen = set()
            node = manager
            while node is not None and node.pk not in seen:
                if node.pk == self.pk:
                    raise ValidationError({"manager": "Cette affectation créerait un cycle hiérarchique."})
                seen.add(node.pk)
                node = node.manager

    def management_chain(self, max_depth=20):
        """[N+1, N+2, …] — protégé contre les cycles hérités."""
        chain, seen = [], {self.pk}
        node = self.manager
        while node is not None and node.pk not in seen and len(chain) < max_depth:
            chain.append(node)
            seen.add(node.pk)
            node = node.manager
        return chain

    def manager_at_level(self, level):
        """level=1 → N+1, level=2 → N+2… ; None si la chaîne est plus courte."""
        chain = self.management_chain()
        return chain[level - 1] if 0 < level <= len(chain) else None

    def all_reports(self):
        """Tous les subordonnés (directs et indirects)."""
        result, seen = [], {self.pk}
        frontier = [self.pk]
        while frontier:
            children = list(
                UserProfile.objects.filter(manager_id__in=frontier).exclude(pk__in=seen)
            )
            frontier = [c.pk for c in children]
            seen.update(frontier)
            result.extend(children)
        return result


class ProjectCategory(models.Model):
    name = models.CharField(max_length=100)
    code = models.SlugField(unique=True)
    is_billable = models.BooleanField(default=False)
    budget_type = models.CharField(
        max_length=20,
        choices=[
            ("FIXED", "Forfait"),
            ("TIME", "Temps passé"),
            ("NONE", "Non facturé"),
        ],
        default="TIME"
    )
    is_strategic = models.BooleanField(default=False)
    affects_revenue = models.BooleanField(default=True)
    color = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.name


class Project(TimeStampedModel, SoftDeleteModel):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifié"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        IN_DELIVERY = "IN_DELIVERY", "Livraison"
        BLOCKED = "BLOCKED", "Bloqué"
        DELAYED = "DELAYED", "Retard"
        DONE = "DONE", "Terminé"
        ON_HOLD = "ON_HOLD", "En pause"
        CANCELLED = "CANCELLED", "Annulé"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critique"

    class HealthStatus(models.TextChoices):
        GREEN = "GREEN", "Vert"
        AMBER = "AMBER", "Orange"
        RED = "RED", "Rouge"
        GRAY = "GRAY", "Neutre"

    class Methodology(models.TextChoices):
        """
        Phase 2 — Multi-modes projet.

        Détermine les vues, modèles et générations IA disponibles pour
        un projet. Default AGILE pour préserver l'expérience existante
        (tous les projets pré-Phase 2 restent en AGILE → aucun changement
        visible côté UI).
        """
        SCRUM = "SCRUM", "Scrum"
        KANBAN = "KANBAN", "Kanban"
        AGILE = "AGILE", "Agile (mixte)"
        WATERFALL = "WATERFALL", "Waterfall / Cycle V"
        MILESTONE = "MILESTONE", "Pilotage par jalons"
        FIELD = "FIELD", "Terrain / Chantier"
        REAL_ESTATE = "REAL_ESTATE", "Immobilier"
        ADMINISTRATIVE = "ADMINISTRATIVE", "Administratif"

    methodology = models.CharField(
        max_length=20,
        choices=Methodology.choices,
        default=Methodology.AGILE,
        db_index=True,
        help_text="Détermine les vues et générations IA disponibles pour ce projet.",
    )

    @classmethod
    def normalize_methodology(cls, value):
        """« agile » / « Scrum » → code valide (« AGILE », « SCRUM ») ; valeur inconnue inchangée."""
        if not value:
            return value
        upper = str(value).strip().upper()
        return upper if upper in cls.Methodology.values else value

    category = models.ForeignKey(
        ProjectCategory,
        on_delete=models.SET_NULL,
        null=True,
        related_name="projects"
    )
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="projects")
    team = models.ForeignKey(
        Team, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="projects",
        help_text="Équipe principale (référent). Pour plusieurs équipes, utilisez le champ Équipes contributrices.",
    )
    teams = models.ManyToManyField(
        Team, blank=True, related_name="contributing_projects",
        help_text="Toutes les équipes qui contribuent au projet (multi-sélection).",
    )
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, blank=True)
    code = models.CharField(max_length=30, blank=True)
    description = models.TextField(blank=True)
    tech_stack = models.CharField(max_length=255, blank=True, help_text="Ex: Django / React / PostgreSQL")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="owned_projects",
    )
    product_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_projects",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    priority = models.CharField(max_length=20, choices=Priority.choices, default=Priority.MEDIUM)
    health_status = models.CharField(max_length=10, choices=HealthStatus.choices, default=HealthStatus.GRAY)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    risk_score = models.PositiveSmallIntegerField(default=0)
    ai_risk_label = models.CharField(max_length=30, blank=True, help_text="Ex: Faible, Moyen, Élevé, Critique")
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    delivered_at = models.DateField(null=True, blank=True)
    budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    is_favorite = models.BooleanField(default=False)
    image = models.ImageField(upload_to="devflow/projects/covers/", null=True, blank=True)

    # Phase 3 — PR14 : EAC (Estimate at Completion) et Cost Variance stockés.
    # Recalculés périodiquement par la tâche Celery scan_budget_overruns
    # (à venir en PR15/PR16) et exposés tels quels dans le dashboard pour
    # éviter de recalculer à chaque affichage. Reste 0 tant que pas recalculé.
    computed_eac = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0"),
        help_text="Estimate at Completion : coût total prévu à la fin du projet.",
    )
    computed_cost_variance = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0"),
        help_text="Écart entre baseline et forecast (positif = dépassement).",
    )
    eac_computed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("workspace", "name")]
        ordering = ["name"]
        permissions = [
            ("view_financial_data", "Peut voir les données financières des projets"),
        ]
        # PERF (Phase 0): supporte ProjectListView.get_queryset() + stats
        # (filter workspace + status + priority).
        indexes = [
            models.Index(
                fields=["workspace", "status", "priority"],
                name="proj_ws_status_prio_idx",
            ),
        ]

    def __str__(self):
        return self.name

    # ────────────────────────────────────────────────────────────────────
    # Pool d'utilisateurs disponibles pour l'IA d'affectation et les
    # widgets de sélection. Combine :
    #   - les ProjectMember explicites
    #   - les TeamMembership ACTIVE des équipes contributrices (M2M `teams`)
    #     et de l'équipe principale (FK `team`).
    # Retourne un queryset de TeamMembership distinct par utilisateur, avec
    # leur rôle utile pour l'IA.
    # ────────────────────────────────────────────────────────────────────
    def get_assignable_memberships(self):
        from django.db.models import Q
        team_ids = set(self.teams.values_list("id", flat=True))
        if self.team_id:
            team_ids.add(self.team_id)
        if not team_ids:
            return TeamMembership.objects.none()
        return (
            TeamMembership.objects
            .filter(workspace=self.workspace, team_id__in=team_ids,
                    status=TeamMembership.Status.ACTIVE)
            .select_related("user", "user__profile", "team")
            .order_by("team__name", "user__last_name")
        )

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name, fallback="project")

        # Codes de méthodologie historiques en minuscules (« agile ») : ramenés au choix
        # valide (« AGILE »), sinon le formulaire projet refuse tout enregistrement.
        self.methodology = self.normalize_methodology(self.methodology)

        if not self.code:
            self.code = next_sequential_code(
                model_class=Project,
                field_name="code",
                prefix="PRJ",
                padding=3,
            )

        self.progress_percent = max(0, min(100, self.progress_percent or 0))
        self.risk_score = compute_risk_score(self)

        super().save(*args, **kwargs)


class ProjectMember(TimeStampedModel):
    class Seniority(models.TextChoices):
        INTERN = "INTERN", "Stagiaire"
        JUNIOR = "JUNIOR", "Junior"
        MID = "MID", "Intermédiaire"
        SENIOR = "SENIOR", "Senior"
        LEAD = "LEAD", "Lead"
        EXPERT = "EXPERT", "Expert"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_memberships")
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name="project_memberships")
    role = models.CharField(max_length=60, blank=True)
    allocation_percent = models.PositiveSmallIntegerField(default=100)
    is_primary = models.BooleanField(default=False)

    class Meta:
        unique_together = [("project", "user")]
        ordering = ["project", "user"]

    def __str__(self):
        return f"{self.user} · {self.project}"


class CostCategory(TimeStampedModel):
    class CategoryType(models.TextChoices):
        HUMAN = "HUMAN", "Ressources humaines"
        SOFTWARE = "SOFTWARE", "Logiciels / Licences"
        INFRA = "INFRA", "Infrastructure / Cloud"
        EQUIPMENT = "EQUIPMENT", "Équipements"
        SUBCONTRACT = "SUBCONTRACT", "Sous-traitance"
        TRAVEL = "TRAVEL", "Déplacements"
        TRAINING = "TRAINING", "Formation"
        OTHER = "OTHER", "Autre"

    name = models.CharField(max_length=100)
    category_type = models.CharField(max_length=20, choices=CategoryType.choices, default=CategoryType.OTHER)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=20, default="#7C6FF7")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    # ─── Phase 3 (PR14) : nettoyage du doublon @property ──────────────
    # Avant Phase 3, ces 2 propriétés étaient définies 2× chacune. Python
    # ne gardait que la dernière définition, ce qui faisait :
    #   * is_labor_category : identique → aucun impact métier
    #   * is_direct_cost_category : la 2nde version INCLUAIT `OTHER`,
    #     la 1ère version l'EXCLUAIT. La sémantique active était donc
    #     la 2nde (avec OTHER). On garde ce comportement.

    @property
    def is_direct_cost_category(self):
        return self.category_type in {
            self.CategoryType.SOFTWARE,
            self.CategoryType.INFRA,
            self.CategoryType.EQUIPMENT,
            self.CategoryType.SUBCONTRACT,
            self.CategoryType.TRAVEL,
            self.CategoryType.TRAINING,
            self.CategoryType.OTHER,
        }

    @property
    def is_labor_category(self):
        return self.category_type == self.CategoryType.HUMAN


class BillingRate(TimeStampedModel, SoftDeleteModel):
    class RateUnit(models.TextChoices):
        HOURLY = "HOURLY", "Horaire"
        DAILY = "DAILY", "Journalier"
        MONTHLY = "MONTHLY", "Mensuel"

    class WorkerLevel(models.TextChoices):
        INTERN = "INTERN", "Stagiaire"
        JUNIOR = "JUNIOR", "Junior"
        MID = "MID", "Intermédiaire"
        SENIOR = "SENIOR", "Senior"
        LEAD = "LEAD", "Lead"
        EXPERT = "EXPERT", "Expert"
        OTHER = "OTHER", "Autre"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="billing_rates",
        null=True,
        blank=True,
    )
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name="billing_rates",
        null=True,
        blank=True,
    )

    name = models.CharField(max_length=120, blank=True)
    worker_level = models.CharField(max_length=20, choices=WorkerLevel.choices, default=WorkerLevel.OTHER)
    unit = models.CharField(max_length=10, choices=RateUnit.choices, default=RateUnit.DAILY)

    cost_rate_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sale_rate_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    currency = models.CharField(max_length=10, default="XOF")
    valid_from = models.DateField(default=timezone.localdate)
    valid_to = models.DateField(null=True, blank=True)

    is_internal_cost = models.BooleanField(default=True)
    is_billable_rate = models.BooleanField(default=True)

    # Phase 3 — PR14 : TJM négocié sur un projet précis. Null = tarif
    # générique (workspace-wide). Lookup order côté ProjectBudgetService :
    # tarif projet-spécifique > tarif workspace > UserProfile (legacy).
    project = models.ForeignKey(
        "Project",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="billing_rates",
        help_text="Si renseigné, ce tarif ne s'applique qu'à ce projet.",
    )

    class Meta:
        ordering = ["-valid_from"]
        verbose_name = "Tarif de facturation"
        verbose_name_plural = "Tarifs de facturation"
        indexes = [
            # Phase 3 : lookup TJM rapide par (user, project, validité)
            models.Index(fields=["user", "project", "-valid_from"],
                         name="billing_user_proj_idx"),
        ]

    def clean(self):
        errors = {}

        if not self.user and not self.team and not self.name:
            errors["name"] = "Veuillez renseigner un utilisateur, une équipe ou un nom de tarif."

        if self.user and self.team:
            errors["team"] = "Choisissez soit un utilisateur, soit une équipe, pas les deux."

        if self.valid_to and self.valid_to < self.valid_from:
            errors["valid_to"] = "La date de fin doit être postérieure à la date de début."

        if self.cost_rate_amount is not None and self.cost_rate_amount < 0:
            errors["cost_rate_amount"] = "Le coût interne ne peut pas être négatif."

        if self.sale_rate_amount is not None and self.sale_rate_amount < 0:
            errors["sale_rate_amount"] = "Le tarif de vente ne peut pas être négatif."

        if (
                self.sale_rate_amount is not None
                and self.cost_rate_amount is not None
                and self.is_billable_rate
                and self.sale_rate_amount < self.cost_rate_amount
        ):
            errors["sale_rate_amount"] = "Le tarif de vente ne peut pas être inférieur au coût interne."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.cost_rate_amount = self.cost_rate_amount or Decimal("0")
        self.sale_rate_amount = self.sale_rate_amount or Decimal("0")
        self.full_clean()
        super().save(*args, **kwargs)

    # Constante alignée sur ProjectBudgetService.DEFAULT_WORKING_DAYS_PER_MONTH
    # (jours ouvrés moyens par mois). Surchargeable via settings.WORKING_DAYS_PER_MONTH.
    @staticmethod
    def _working_days_per_month():
        from django.conf import settings as _s
        return Decimal(str(getattr(_s, "WORKING_DAYS_PER_MONTH", 22)))

    @classmethod
    def _daily_amount_for_user(cls, user, *, kind: str, on_date=None, project=None):
        """
        Méthode interne factorisée : renvoie le montant journalier (coût ou
        vente) pour un utilisateur à une date donnée. Évite la duplication
        entre get_user_daily_cost / get_user_sale_daily_rate.

        :param kind: "cost" pour le coût interne, "sale" pour le tarif de vente.
        :param on_date: date de référence (par défaut today). Permet aux
            services de prévision de calculer un coût "comme à la date X".
        :param project: Phase 3 (PR15). Si fourni, on cherche d'abord un
            BillingRate spécifique à ce projet (TJM négocié). Si aucun, on
            retombe sur les tarifs génériques (project__isnull=True).
            Si project=None : tarifs généraux uniquement.
        """
        if kind not in ("cost", "sale"):
            raise ValueError("kind must be 'cost' or 'sale'")

        today = on_date or timezone.localdate()
        profile = getattr(user, "profile", None)

        filter_kwargs = {"user": user, "valid_from__lte": today, "is_archived": False}
        if kind == "cost":
            filter_kwargs["is_internal_cost"] = True
        else:
            filter_kwargs["is_billable_rate"] = True

        # Phase 3 — PR15 : lookup en 2 passes si project fourni
        # 1ère passe : tarif projet-spécifique → priorité absolue
        # 2nde passe : tarif générique (project NULL) → fallback
        rate = None
        if project is not None:
            project_id = (
                project.pk if hasattr(project, "pk") else project
            )
            rate = (
                BillingRate.objects.filter(**filter_kwargs, project_id=project_id)
                .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
                .order_by("-valid_from", "-id")
                .first()
            )
        if rate is None:
            # Tarifs généraux uniquement : un TJM négocié sur un projet ne s'applique jamais
            # aux autres projets (ni aux calculs sans projet).
            generic_filter = {**filter_kwargs, "project__isnull": True}
            rate = (
                BillingRate.objects.filter(**generic_filter)
                .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
                .order_by("-valid_from", "-id")
                .first()
            )

        amount_field = "cost_rate_amount" if kind == "cost" else "sale_rate_amount"

        if rate:
            base = getattr(rate, amount_field, None) or Decimal("0")
            if rate.unit == BillingRate.RateUnit.DAILY:
                return base
            if rate.unit == BillingRate.RateUnit.HOURLY:
                hours_per_day = Decimal("8")
                if profile and getattr(profile, "capacity_hours_per_day", None):
                    try:
                        hp = Decimal(str(profile.capacity_hours_per_day))
                        if hp > 0:
                            hours_per_day = hp
                    except Exception:
                        pass
                return base * hours_per_day
            if rate.unit == BillingRate.RateUnit.MONTHLY:
                divisor = cls._working_days_per_month()
                if divisor <= 0:
                    return Decimal("0")
                return (base / divisor).quantize(Decimal("0.01"))

        # Fallbacks via le profil utilisateur (legacy).
        if profile is not None:
            fallback_field = "cost_per_day" if kind == "cost" else "billable_rate_per_day"
            value = getattr(profile, fallback_field, None)
            if value is not None:
                return value or Decimal("0")

        return Decimal("0")

    @classmethod
    def get_user_daily_cost(cls, user, on_date=None, project=None):
        return cls._daily_amount_for_user(
            user, kind="cost", on_date=on_date, project=project,
        )

    @classmethod
    def get_user_sale_daily_rate(cls, user, on_date=None, project=None):
        return cls._daily_amount_for_user(
            user, kind="sale", on_date=on_date, project=project,
        )

    @property
    def target_label(self):
        if self.user:
            return str(self.user)
        if self.team:
            return str(self.team)
        if self.name:
            return self.name
        return "Tarif"

    @property
    def margin_amount(self):
        return (self.sale_rate_amount or Decimal("0")) - (self.cost_rate_amount or Decimal("0"))

    @property
    def margin_percent(self):
        cost = self.cost_rate_amount or Decimal("0")
        if cost <= 0:
            return Decimal("0")
        return (self.margin_amount / cost) * Decimal("100")

    @property
    def is_currently_active(self):
        today = timezone.localdate()
        if self.valid_from and self.valid_from > today:
            return False
        if self.valid_to and self.valid_to < today:
            return False
        return True

    def __str__(self):
        return (
            f"{self.target_label} · {self.get_worker_level_display()} · "
            f"coût={self.cost_rate_amount} · vente={self.sale_rate_amount} {self.currency}"
        )


class ProjectBudget(TimeStampedModel, SoftDeleteModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ESTIMATED = "ESTIMATED", "Estimatif"
        BASELINE = "BASELINE", "Prévisionnel validé"
        APPROVED = "APPROVED", "Approuvé"
        REVISED = "REVISED", "Révisé"
        CLOSED = "CLOSED", "Clos"

    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="budgetestimatif")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    currency = models.CharField(max_length=10, default="XOF")

    estimated_labor_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estimated_software_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estimated_infra_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estimated_subcontract_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estimated_other_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    contingency_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    management_reserve_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    version_number = models.PositiveIntegerField(default=1)

    target_margin_percent = models.PositiveSmallIntegerField(default=20)
    markup_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    planned_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    approved_budget = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    alert_threshold_percent = models.PositiveSmallIntegerField(default=80)

    overhead_cost_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_project_budgets",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    # ─── Phase 3 (PR16) — Machine à états ProjectBudget.status ──────────
    # Whitelist des transitions autorisées. Toute transition vers CLOSED
    # est toujours possible (clôture forcée). Toute transition non listée
    # lève ValidationError.
    ALLOWED_STATUS_TRANSITIONS: dict = {
        "DRAFT":     {"ESTIMATED", "CLOSED"},
        "ESTIMATED": {"BASELINE", "DRAFT", "CLOSED"},
        "BASELINE":  {"APPROVED", "REVISED", "CLOSED"},
        "APPROVED":  {"REVISED", "CLOSED"},
        "REVISED":   {"APPROVED", "BASELINE", "CLOSED"},
        "CLOSED":    set(),  # terminal, plus de transition
    }

    def transition_to(self, new_status: str, *, actor=None, label: str = "",
                      auto_snapshot: bool = True):
        """
        Phase 3 (PR16) — Transition contrôlée du statut budget.

        Lève ``ValidationError`` si la transition n'est pas autorisée.
        Quand on passe à BASELINE et ``auto_snapshot=True``, on capture
        automatiquement un ProjectBudgetSnapshot kind=BASELINE pour figer
        la référence.

        :param new_status: nouvelle valeur de status (constante de Status)
        :param actor: user qui déclenche la transition (pour audit snapshot)
        :param label: libellé du snapshot baseline (auto si vide)
        :param auto_snapshot: si False, pas de snapshot automatique
        :return: l'instance ProjectBudget mise à jour (sauvegardée).
        """
        from django.core.exceptions import ValidationError as _ValidationError

        current = self.status or "DRAFT"
        if new_status == current:
            return self  # no-op

        allowed = self.ALLOWED_STATUS_TRANSITIONS.get(current, set())
        if new_status not in allowed:
            raise _ValidationError(
                f"Transition de statut budget interdite : "
                f"{current} → {new_status}. "
                f"Transitions autorisées depuis {current} : "
                f"{sorted(allowed) or 'aucune (état terminal)'}"
            )

        self.status = new_status
        if new_status == "APPROVED" and not self.approved_at:
            self.approved_at = timezone.now()
            if actor is not None:
                self.approved_by = actor
            self.save(update_fields=["status", "approved_at", "approved_by",
                                      "updated_at"])
        else:
            self.save(update_fields=["status", "updated_at"])

        # Auto-snapshot BASELINE pour figer la référence (import local
        # pour éviter le cycle services ↔ models).
        if auto_snapshot and new_status == "BASELINE":
            try:
                from project.services.budget_snapshots import BudgetSnapshotService

                BudgetSnapshotService.capture(
                    self.project,
                    label=label or f"Baseline V{self.version_number}",
                    kind="BASELINE",
                    actor=actor,
                    notes="Snapshot auto à la transition vers BASELINE.",
                )
            except Exception:
                # Best-effort : la transition principale a réussi, on ne
                # bloque pas si le snapshot échoue (le log côté service suffit).
                pass

        return self

    @property
    def total_estimated_cost(self):
        return (
                (self.estimated_labor_cost or Decimal("0"))
                + (self.estimated_software_cost or Decimal("0"))
                + (self.estimated_infra_cost or Decimal("0"))
                + (self.estimated_subcontract_cost or Decimal("0"))
                + (self.estimated_other_cost or Decimal("0"))
                + (self.contingency_amount or Decimal("0"))
                + (self.management_reserve_amount or Decimal("0"))
        )

    @property
    def direct_cost_estimated(self):
        return (
                (self.estimated_software_cost or Decimal("0"))
                + (self.estimated_infra_cost or Decimal("0"))
                + (self.estimated_subcontract_cost or Decimal("0"))
                + (self.estimated_other_cost or Decimal("0"))
        )

    @property
    def labor_cost_estimated(self):
        return self.estimated_labor_cost or Decimal("0")

    @property
    def marked_up_sale_amount(self):
        return self.total_estimated_cost * (
                Decimal("1") + ((self.markup_percent or Decimal("0")) / Decimal("100"))
        )

    @property
    def expected_revenue_amount(self):
        if (self.planned_revenue or Decimal("0")) > 0:
            return self.planned_revenue
        return self.marked_up_sale_amount

    @property
    def estimated_margin_amount(self):
        return self.expected_revenue_amount - self.total_estimated_cost

    @property
    def estimated_margin_percent(self):
        cost = self.total_estimated_cost
        if cost <= 0:
            return Decimal("0")
        return (self.estimated_margin_amount / cost) * Decimal("100")

    @property
    def estimated_gross_margin_amount(self):
        return self.expected_revenue_amount - self.direct_cost_estimated

    @property
    def estimated_operating_margin_amount(self):
        return self.expected_revenue_amount - self.direct_cost_estimated - self.labor_cost_estimated

    @property
    def estimated_net_profit_amount(self):
        return (
                self.estimated_operating_margin_amount
                - (self.overhead_cost_amount or Decimal("0"))
                - (self.tax_amount or Decimal("0"))
        )

    @property
    def estimated_profit_margin_percent(self):
        revenue = self.expected_revenue_amount
        if revenue <= 0:
            return Decimal("0")
        return (self.estimated_net_profit_amount / revenue) * Decimal("100")

    @property
    def budget_consumption_percent(self):
        if not self.approved_budget or self.approved_budget <= 0:
            return Decimal("0")
        return (self.total_estimated_cost / self.approved_budget) * Decimal("100")

    @property
    def is_over_alert_threshold(self):
        return self.budget_consumption_percent >= Decimal(str(self.alert_threshold_percent or 0))

    def __str__(self):
        return f"Budget · {self.project.name}"


class ProjectEstimateLine(TimeStampedModel):
    class EstimationSource(models.TextChoices):
        MANUAL = "MANUAL", "Manuel"
        TASK = "TASK", "Tâche"
        SPRINT = "SPRINT", "Sprint"
        MILESTONE = "MILESTONE", "Jalon"

    class BudgetStage(models.TextChoices):
        ESTIMATED = "ESTIMATED", "Estimatif"
        BASELINE = "BASELINE", "Prévisionnel validé"
        FORECAST = "FORECAST", "Forecast"
        RAF = "RAF", "Reste à faire"

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="estimate_lines",
    )
    category = models.ForeignKey(
        CostCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="estimate_lines",
    )
    source_type = models.CharField(
        max_length=20,
        choices=EstimationSource.choices,
        default=EstimationSource.MANUAL,
    )
    budget_stage = models.CharField(
        max_length=20,
        choices=BudgetStage.choices,
        default=BudgetStage.ESTIMATED,
    )

    task = models.ForeignKey(
        "Task",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="estimate_lines",
    )
    sprint = models.ForeignKey(
        "Sprint",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="estimate_lines",
    )
    milestone = models.ForeignKey(
        "Milestone",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="estimate_lines",
    )

    label = models.CharField(max_length=180)
    description = models.TextField(blank=True)

    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    cost_unit_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cost_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sale_unit_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sale_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    markup_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_estimate_lines",
    )

    class Meta:
        ordering = ["project", "budget_stage", "label"]

    def save(self, *args, **kwargs):
        quantity = self.quantity or Decimal("0")
        cost_unit = self.cost_unit_amount or Decimal("0")

        self.cost_amount = quantity * cost_unit

        markup = self.markup_percent or Decimal("0")
        if markup == 0 and self.project_id:
            budget = getattr(self.project, "budgetestimatif", None)
            if budget and getattr(budget, "markup_percent", None):
                markup = budget.markup_percent or Decimal("0")

        self.sale_unit_amount = cost_unit * (
                Decimal("1") + (markup / Decimal("100"))
        )
        self.sale_amount = quantity * self.sale_unit_amount

        super().save(*args, **kwargs)

    @property
    def margin_amount(self):
        return (self.sale_amount or Decimal("0")) - (self.cost_amount or Decimal("0"))

    def __str__(self):
        return f"{self.project.name} · {self.label}"


class ProjectRevenue(TimeStampedModel):
    class RevenueType(models.TextChoices):
        FIXED = "FIXED", "Forfait"
        MILESTONE = "MILESTONE", "Paiement jalon"
        TIME_MATERIAL = "TIME_MATERIAL", "Régie"
        LICENSE = "LICENSE", "Licence"
        OTHER = "OTHER", "Autre"

    class RevenueStatus(models.TextChoices):
        PLANNED = "PLANNED", "Prévu"
        INVOICED = "INVOICED", "Facturé"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partiellement encaissé"
        PAID = "PAID", "Encaissé"
        CANCELLED = "CANCELLED", "Annulé"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="revenues")
    revenue_type = models.CharField(max_length=20, choices=RevenueType.choices, default=RevenueType.FIXED)
    status = models.CharField(max_length=20, choices=RevenueStatus.choices, default=RevenueStatus.PLANNED)

    title = models.CharField(max_length=180)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    invoiced_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    received_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    currency = models.CharField(max_length=10, default="XOF")
    expected_date = models.DateField(null=True, blank=True)
    invoice_date = models.DateField(null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    is_received = models.BooleanField(default=False)

    class Meta:
        ordering = ["expected_date", "title"]

    @property
    def remaining_to_invoice(self):
        return max((self.amount or Decimal("0")) - (self.invoiced_amount or Decimal("0")), Decimal("0"))

    @property
    def remaining_to_collect(self):
        return max((self.invoiced_amount or Decimal("0")) - (self.received_amount or Decimal("0")), Decimal("0"))

    @property
    def is_fully_collected(self):
        return (self.received_amount or Decimal("0")) >= (self.amount or Decimal("0"))

    def __str__(self):
        return f"{self.project.name} · {self.title}"


class TimesheetCostSnapshot(TimeStampedModel):
    timesheet_entry = models.OneToOneField(
        "TimesheetEntry",
        on_delete=models.CASCADE,
        related_name="cost_snapshot",
    )
    billing_rate = models.ForeignKey(
        BillingRate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="timesheet_snapshots",
    )
    rate_unit = models.CharField(max_length=10, blank=True)
    rate_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    computed_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=10, default="XOF")

    def __str__(self):
        return f"{self.timesheet_entry} · {self.computed_cost}"


class Sprint(TimeStampedModel, SoftDeleteModel):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifié"
        ACTIVE = "ACTIVE", "En cours"
        REVIEW = "REVIEW", "Review"
        DONE = "DONE", "Terminé"
        CANCELLED = "CANCELLED", "Annulé"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="sprints")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="sprints")
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name="sprints")
    name = models.CharField(max_length=120)
    number = models.PositiveIntegerField(default=1)
    goal = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    start_date = models.DateField()
    end_date = models.DateField()
    velocity_target = models.PositiveIntegerField(default=0)
    velocity_completed = models.PositiveIntegerField(default=0)
    total_story_points = models.PositiveIntegerField(default=0)
    completed_story_points = models.PositiveIntegerField(default=0)
    remaining_story_points = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("project", "number")]
        ordering = ["-start_date"]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def remaining_days(self):
        return (self.end_date - timezone.localdate()).days

    def clean(self):
        # Date manquante : déjà signalée par le champ obligatoire (sinon TypeError → 500).
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("La date de fin doit être postérieure à la date de début.")

    def __str__(self):
        return f"{self.project.name} · Sprint {self.number}"


class SprintMetric(TimeStampedModel):
    sprint = models.ForeignKey(Sprint, on_delete=models.CASCADE, related_name="metrics")
    metric_date = models.DateField(default=timezone.localdate)
    planned_remaining_points = models.PositiveIntegerField(default=0)
    actual_remaining_points = models.PositiveIntegerField(default=0)
    completed_tasks = models.PositiveIntegerField(default=0)
    added_scope_points = models.PositiveIntegerField(default=0)
    removed_scope_points = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("sprint", "metric_date")]
        ordering = ["metric_date"]

    def __str__(self):
        return f"{self.sprint} · {self.metric_date}"


class BacklogItem(TimeStampedModel, SoftDeleteModel):
    class ItemType(models.TextChoices):
        EPIC = "EPIC", "Epic"
        STORY = "STORY", "User Story"
        TASK = "TASK", "Task"
        BUG = "BUG", "Bug"
        IMPROVEMENT = "IMPROVEMENT", "Improvement"
        SPIKE = "SPIKE", "Spike"
        # Phase 2 — Multi-modes (PR10) : étend la sémantique pour Waterfall,
        # livrables jalons et lots immobiliers.
        PHASE = "PHASE", "Phase"
        DELIVERABLE = "DELIVERABLE", "Livrable"
        LOT = "LOT", "Lot"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="backlog_items")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="backlog_items")
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name="backlog_items")
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    item_type = models.CharField(max_length=20, choices=ItemType.choices, default=ItemType.TASK)
    rank = models.PositiveIntegerField(default=0)
    story_points = models.PositiveIntegerField(default=0)
    acceptance_criteria = models.TextField(blank=True)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reported_backlog_items",
    )

    class Meta:
        ordering = ["rank", "title"]

    def __str__(self):
        return self.title


class Task(TimeStampedModel, SoftDeleteModel):
    class Status(models.TextChoices):
        TODO = "TODO", "À faire"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        REVIEW = "REVIEW", "Review"
        DONE = "DONE", "Terminé"
        BLOCKED = "BLOCKED", "Bloqué"
        CANCELLED = "CANCELLED", "Annulé"
        EXPIRED = "EXPIRED", "Expirée non traitée"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critique"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="tasks")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks")
    backlog_item = models.ForeignKey(BacklogItem, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="tasks")
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="subtasks")
    code = models.CharField(
        max_length=30, blank=True, default="",
        help_text="Référence de suivi (ex. « T01 » du portefeuille du Pôle Développement).",
    )
    title = models.CharField(max_length=220)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(max_length=20, choices=Priority.choices, default=Priority.MEDIUM)
    risk_score = models.PositiveSmallIntegerField(default=0)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    estimate_hours = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    spent_hours = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    start_date = models.DateField(
        null=True, blank=True,
        help_text="Date à partir de laquelle la tâche est planifiée (borne gauche du calendrier).",
    )
    due_date = models.DateField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    expired_at = models.DateField(
        null=True, blank=True,
        help_text="Date à laquelle la tâche a été marquée expirée non traitée.",
    )
    pm_overdue_notified_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Dernière fois que le PM a été notifié du dépassement d'échéance.",
    )
    # UX (Phase 1): permet à un utilisateur de "snoozer" une tâche jusqu'à
    # une date donnée. Affecte uniquement la visibilité dans la vue
    # "Mes actions du jour" (les listes complètes la voient toujours).
    snoozed_until = models.DateTimeField(
        null=True, blank=True,
        help_text="Si défini, la tâche est masquée des dashboards rapides "
                  "jusqu'à cette date.",
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reported_tasks",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tasks",
    )
    position = models.PositiveIntegerField(default=0)
    comments_count = models.PositiveIntegerField(default=0)
    attachments_count = models.PositiveIntegerField(default=0)
    is_flagged = models.BooleanField(default=False)

    class Meta:
        ordering = ["position", "-priority", "title"]
        # PERF (Phase 0): supporte TaskListView (filter workspace + status),
        # le scan overdue (filter due_date < today) et le kanban du sprint actif.
        indexes = [
            models.Index(fields=["workspace", "status"], name="task_ws_status_idx"),
            models.Index(fields=["due_date"], name="task_due_date_idx"),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace

        self.progress_percent = max(0, min(100, self.progress_percent))
        self.risk_score = max(0, min(100, self.risk_score))

        if self.status == self.Status.DONE and not self.completed_at:
            self.completed_at = timezone.now()

        self.full_clean()
        super().save(*args, **kwargs)

    # =========================================================================
    # Source unique de vérité pour l'affectation : maintient en cohérence
    # le FK Task.assignee et le modèle TaskAssignment (M2M étendu).
    # Les vues / services DOIVENT passer par ces méthodes.
    # =========================================================================
    def assign(self, user, *, assigned_by=None, allocation_percent=100):
        from django.db import transaction

        if user is None:
            return self.unassign(actor=assigned_by)

        with transaction.atomic():
            previous_id = self.assignee_id
            self._assigned_by = assigned_by  # picked up by signals
            self.assignee = user
            self.save(update_fields=["assignee", "updated_at"])

            TaskAssignment.objects.update_or_create(
                task=self,
                user=user,
                defaults={
                    "assigned_by": assigned_by,
                    "allocation_percent": allocation_percent,
                    "is_active": True,
                },
            )
            # Désactive les autres affectations actives sur cette tâche
            TaskAssignment.objects.filter(
                task=self, is_active=True
            ).exclude(user=user).update(is_active=False)

            # ActivityLog
            try:
                if previous_id != user.pk:
                    ActivityLog.objects.create(
                        workspace=self.workspace,
                        actor=assigned_by,
                        project=self.project,
                        task=self,
                        activity_type=ActivityLog.ActivityType.MEMBER_ASSIGNED,
                        title=f"Tâche assignée à {user}",
                        description=(
                            f"{assigned_by or 'Système'} a assigné la tâche "
                            f"« {self.title} » à {user}."
                        ),
                    )
            except Exception:
                pass

    def unassign(self, *, actor=None):
        from django.db import transaction

        with transaction.atomic():
            TaskAssignment.objects.filter(task=self, is_active=True).update(
                is_active=False
            )
            self._assigned_by = actor
            self.assignee = None
            self.save(update_fields=["assignee", "updated_at"])


class TaskAssignment(TimeStampedModel):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_assignments")
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="task_assignments_created",
    )
    allocation_percent = models.PositiveSmallIntegerField(default=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [("task", "user")]

    def __str__(self):
        return f"{self.task} -> {self.user}"


class TaskComment(TimeStampedModel):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_comments")
    body = models.TextField()
    is_internal = models.BooleanField(default=False)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Commentaire {self.pk} · {self.task}"


class TaskAttachment(TimeStampedModel):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    file = models.FileField(upload_to="devflow/tasks/attachments/")
    name = models.CharField(max_length=255, blank=True)
    mime_type = models.CharField(max_length=120, blank=True)
    size = models.PositiveBigIntegerField(default=0)

    def __str__(self):
        return self.name or self.file.name


class PullRequest(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Ouverte"
        APPROVED = "APPROVED", "Approuvée"
        CHANGES_REQUESTED = "CHANGES_REQUESTED", "Changements demandés"
        MERGED = "MERGED", "Mergée"
        CLOSED = "CLOSED", "Fermée"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="pull_requests")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="pull_requests")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="pull_requests")
    external_id = models.CharField(max_length=100, blank=True)
    title = models.CharField(max_length=220)
    repository = models.CharField(max_length=180, blank=True)
    branch_name = models.CharField(max_length=160, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="authored_prs")
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.OPEN)
    reviewers_count = models.PositiveIntegerField(default=0)
    comments_count = models.PositiveIntegerField(default=0)
    opened_at = models.DateTimeField(default=timezone.now)
    merged_at = models.DateTimeField(null=True, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["-opened_at"]

    def __str__(self):
        return self.title


class Risk(TimeStampedModel, SoftDeleteModel):
    class Severity(models.TextChoices):
        LOW = "LOW", "Faible"
        MEDIUM = "MEDIUM", "Moyen"
        HIGH = "HIGH", "Élevé"
        CRITICAL = "CRITICAL", "Critique"

    class Probability(models.TextChoices):
        LOW = "LOW", "Faible"
        MEDIUM = "MEDIUM", "Moyenne"
        HIGH = "HIGH", "Élevée"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Ouvert"
        MITIGATED = "MITIGATED", "Maîtrisé"
        ESCALATED = "ESCALATED", "Escaladé"
        CLOSED = "CLOSED", "Clos"

    class Category(models.TextChoices):
        """Nature de l'alerte (suivi de pilotage) : un risque n'est pas un blocage."""
        RISK = "RISK", "Risque"
        DEPENDENCY = "DEPENDENCY", "Dépendance"
        BLOCKER = "BLOCKER", "Blocage"
        ALERT = "ALERT", "Alerte"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="risks")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="risks")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="risks")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=12, choices=Severity.choices, default=Severity.MEDIUM)
    probability = models.CharField(max_length=12, choices=Probability.choices, default=Probability.MEDIUM)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.OPEN)
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.RISK, db_index=True)
    impact_score = models.PositiveSmallIntegerField(default=0)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="owned_risks")
    mitigation_plan = models.TextField(blank=True, help_text="Décision ou action attendue pour lever l'alerte.")
    due_date = models.DateField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    # Registre des alertes du suivi : responsable de la décision (nom libre, souvent hors DevFlow :
    # « Achats », « Port Autonome »), date de signalement et date de levée.
    decision_owner = models.CharField(max_length=160, blank=True)
    reported_on = models.DateField(null=True, blank=True)
    resolved_on = models.DateField(null=True, blank=True)

    RESOLVED = ("MITIGATED", "CLOSED")

    class Meta:
        ordering = ["-created_at"]

    @property
    def priority_score(self):
        severity_map = {
            self.Severity.LOW: 25,
            self.Severity.MEDIUM: 50,
            self.Severity.HIGH: 75,
            self.Severity.CRITICAL: 100,
        }
        probability_map = {
            self.Probability.LOW: 30,
            self.Probability.MEDIUM: 60,
            self.Probability.HIGH: 100,
        }
        severity_value = severity_map.get(self.severity, 0)
        probability_value = probability_map.get(self.probability, 0)
        return int((severity_value + probability_value + (self.impact_score or 0)) / 3)

    def save(self, *args, **kwargs):
        if not self.workspace_id:
            if self.project_id:
                self.workspace = self.project.workspace
            elif self.task_id:
                self.workspace = self.task.workspace
        # Alerte levée (maîtrisée ou close) : date de levée posée une fois ; rouverte : effacée.
        if self.status in self.RESOLVED:
            if not self.resolved_on:
                self.resolved_on = timezone.localdate()
        else:
            self.resolved_on = None
        if kwargs.get("update_fields") is not None and "status" in kwargs["update_fields"]:
            kwargs["update_fields"] = list(dict.fromkeys([*kwargs["update_fields"], "resolved_on"]))

        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class AInsight(TimeStampedModel):
    class InsightType(models.TextChoices):
        RISK = "RISK", "Risque"
        VELOCITY = "VELOCITY", "Vélocité"
        WORKLOAD = "WORKLOAD", "Charge"
        DELIVERY = "DELIVERY", "Livraison"
        PRODUCTIVITY = "PRODUCTIVITY", "Productivité"
        ALERT = "ALERT", "Alerte"
        SUGGESTION = "SUGGESTION", "Suggestion"

    class Severity(models.TextChoices):
        INFO = "INFO", "Info"
        LOW = "LOW", "Faible"
        MEDIUM = "MEDIUM", "Moyen"
        HIGH = "HIGH", "Élevé"
        CRITICAL = "CRITICAL", "Critique"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="ai_insights")
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_insights")
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_insights")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_insights")
    insight_type = models.CharField(max_length=20, choices=InsightType.choices)
    severity = models.CharField(max_length=12, choices=Severity.choices, default=Severity.INFO)
    title = models.CharField(max_length=200)
    summary = models.TextField()
    recommendation = models.TextField(blank=True)
    score = models.PositiveSmallIntegerField(default=0)
    is_read = models.BooleanField(default=False)
    is_dismissed = models.BooleanField(default=False)
    detected_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-detected_at"]

    @property
    def severity_color(self):
        mapping = {
            self.Severity.INFO: "cyan",
            self.Severity.LOW: "green",
            self.Severity.MEDIUM: "amber",
            self.Severity.HIGH: "red",
            self.Severity.CRITICAL: "red",
        }
        return mapping.get(self.severity, "gray")

    @property
    def priority_rank(self):
        mapping = {
            self.Severity.INFO: 1,
            self.Severity.LOW: 2,
            self.Severity.MEDIUM: 3,
            self.Severity.HIGH: 4,
            self.Severity.CRITICAL: 5,
        }
        return mapping.get(self.severity, 1)

    @property
    def is_actionable(self):
        return bool(self.recommendation and self.recommendation.strip())

    def clean(self):
        errors = {}

        if self.score < 0 or self.score > 100:
            errors["score"] = "Le score doit être compris entre 0 et 100."

        if self.sprint and self.project and self.sprint.project_id != self.project_id:
            errors["sprint"] = "Le sprint sélectionné n'appartient pas au projet choisi."

        if self.task and self.project and self.task.project_id != self.project_id:
            errors["task"] = "La tâche sélectionnée n'appartient pas au projet choisi."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.workspace_id:
            if self.project_id:
                self.workspace = self.project.workspace
            elif self.sprint_id:
                self.workspace = self.sprint.workspace
            elif self.task_id:
                self.workspace = self.task.workspace

        self.score = max(0, min(100, self.score or 0))
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Notification(TimeStampedModel):
    class NotificationType(models.TextChoices):
        TASK = "TASK", "Tâche"
        PROJECT = "PROJECT", "Projet"
        RISK = "RISK", "Risque"
        PR = "PR", "Pull Request"
        MESSAGE = "MESSAGE", "Message"
        SPRINT = "SPRINT", "Sprint"
        AI = "AI", "IA"
        SYSTEM = "SYSTEM", "Système"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="devflow_notifications")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="notifications")
    notification_type = models.CharField(max_length=20, choices=NotificationType.choices)
    title = models.CharField(max_length=180)
    body = models.TextField(blank=True)
    url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        # PERF (Phase 0): supporte le panel notifications (filter recipient
        # + is_read=False order by -created_at) appelé sur chaque page.
        indexes = [
            models.Index(
                fields=["recipient", "is_read", "-created_at"],
                name="notif_unread_idx",
            ),
        ]

    def __str__(self):
        return self.title


class ActivityLog(TimeStampedModel):
    class ActivityType(models.TextChoices):
        PROJECT_CREATED = "PROJECT_CREATED", "Projet créé"
        PROJECT_UPDATED = "PROJECT_UPDATED", "Projet mis à jour"
        TASK_CREATED = "TASK_CREATED", "Tâche créée"
        TASK_MOVED = "TASK_MOVED", "Tâche déplacée"
        TASK_BLOCKED = "TASK_BLOCKED", "Tâche bloquée"
        TASK_COMPLETED = "TASK_COMPLETED", "Tâche terminée"
        PR_OPENED = "PR_OPENED", "PR ouverte"
        PR_MERGED = "PR_MERGED", "PR mergée"
        SPRINT_STARTED = "SPRINT_STARTED", "Sprint démarré"
        SPRINT_REVIEWED = "SPRINT_REVIEWED", "Sprint review validée"
        MEMBER_ASSIGNED = "MEMBER_ASSIGNED", "Membre assigné"
        COMMENT_ADDED = "COMMENT_ADDED", "Commentaire ajouté"
        RISK_CREATED = "RISK_CREATED", "Risque créé"
        AI_GENERATED = "AI_GENERATED", "Insight IA"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="activity_logs")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="devflow_activities")
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="activity_logs")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="activity_logs")
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name="activity_logs")
    activity_type = models.CharField(max_length=30, choices=ActivityType.choices)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class DirectChannel(TimeStampedModel):
    """
    Conversation interne de la messagerie (jamais administrée par l'utilisateur) :
      * DM      — une seule par paire d'utilisateurs et workspace (dm_key) ;
      * TEAM    — une par équipe, membres synchronisés ;
      * PROJECT — une par projet, participants synchronisés ;
      * GROUP   — conversations historiques.
    """

    class Kind(models.TextChoices):
        DM = "DM", "Message direct"
        TEAM = "TEAM", "Équipe"
        PROJECT = "PROJECT", "Projet"
        GROUP = "GROUP", "Groupe"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="channels")
    name = models.CharField(max_length=120)
    is_private = models.BooleanField(default=False)
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, through="ChannelMembership",
                                     related_name="devflow_channels")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.GROUP, db_index=True)
    dm_key = models.CharField(
        max_length=40, null=True, blank=True,
        help_text="« <user_id_min>:<user_id_max> » pour les DM (unicité par paire).",
    )
    team = models.ForeignKey(
        Team, on_delete=models.CASCADE, null=True, blank=True, related_name="chat_channels",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, null=True, blank=True, related_name="chat_channels",
    )

    class Meta:
        unique_together = [("workspace", "name")]
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "dm_key"], name="uniq_chat_dm_pair",
                condition=Q(dm_key__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["team"], name="uniq_chat_team_channel", condition=Q(team__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["project"], name="uniq_chat_project_channel", condition=Q(project__isnull=False),
            ),
        ]

    def __str__(self):
        return self.name


class ChannelMembership(TimeStampedModel):
    channel = models.ForeignKey(DirectChannel, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="channel_memberships")
    joined_at = models.DateTimeField(default=timezone.now)
    is_muted = models.BooleanField(default=False)
    # PR-CHAT-2 : timestamp du dernier message lu (pour calcul unread_count).
    # NULL = jamais lu, tous les messages du canal comptent comme non lus.
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("channel", "user")]
        indexes = [
            models.Index(
                fields=["user", "channel", "last_read_at"],
                name="chan_memb_unread_idx",
            ),
        ]


class Message(TimeStampedModel):
    channel = models.ForeignKey(DirectChannel, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devflow_messages")
    body = models.TextField()
    is_edited = models.BooleanField(default=False)
    edited_at = models.DateTimeField(null=True, blank=True)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies")

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author} · {self.channel}"


class TimesheetEntry(TimeStampedModel):
    class ApprovalStatus(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        SUBMITTED = "SUBMITTED", "Soumis"
        APPROVED = "APPROVED", "Approuvé"
        REJECTED = "REJECTED", "Rejeté"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="timesheet_entries")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="timesheet_entries")
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="timesheet_entries")
    task = models.ForeignKey("Task", on_delete=models.SET_NULL, null=True, blank=True, related_name="timesheet_entries")

    entry_date = models.DateField(default=timezone.localdate)
    planned_hours = models.DecimalField(
        max_digits=6, decimal_places=2, default=0,
        help_text="Heures prévues pour cette ligne (planification).",
    )
    hours = models.DecimalField(max_digits=6, decimal_places=2)
    description = models.TextField(blank=True)

    is_billable = models.BooleanField(default=True)
    approval_status = models.CharField(max_length=15, choices=ApprovalStatus.choices, default=ApprovalStatus.DRAFT)

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_timesheets",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-entry_date", "-created_at"]
        # PERF (Phase 0): supporte les fiches de temps user (filter user +
        # entry_date) — utilisé partout dans budget.py et task_reminder.
        indexes = [
            models.Index(fields=["user", "entry_date"], name="ts_user_date_idx"),
        ]

    def clean(self):
        # Les heures peuvent être 0 (saisie en attente) — on bloque seulement les valeurs négatives
        # ou abusives (> 24h sur une journée).
        if self.hours is not None:
            if self.hours < 0:
                raise ValidationError({"hours": "Le nombre d'heures ne peut pas être négatif."})
            if self.hours > 24:
                raise ValidationError({"hours": "Le nombre d'heures ne peut pas dépasser 24 sur une même journée."})

    def __str__(self):
        return f"{self.user} · {self.hours}h · {self.entry_date}"


class TimesheetApprovalLog(TimeStampedModel):
    """Historique / audit du workflow hebdomadaire des timesheets."""

    class Action(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Soumise"
        APPROVED = "APPROVED", "Validée"
        REJECTED = "REJECTED", "Rejetée"
        REOPENED = "REOPENED", "Rouverte"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="timesheet_approval_logs")
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="timesheet_approval_logs",
    )
    week_start = models.DateField()
    action = models.CharField(max_length=12, choices=Action.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="timesheet_actions",
    )
    comment = models.TextField(blank=True)
    total_hours = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    entry_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "employee", "week_start"], name="ts_log_ws_emp_week_idx"),
        ]

    def __str__(self):
        return f"{self.employee} · {self.week_start} · {self.get_action_display()}"


class TimesheetReminderLog(TimeStampedModel):
    """Trace des relances / rapports envoyés : garantit l'absence de doublons."""

    class Kind(models.TextChoices):
        DAILY_MISSING = "DAILY_MISSING", "Relance quotidienne"
        WEEKLY_INCOMPLETE = "WEEKLY_INCOMPLETE", "Semaine incomplète"
        WEEKLY_MISSING = "WEEKLY_MISSING", "Aucun timesheet (critique)"
        WEEKLY_REPORT_MANAGER = "WEEKLY_REPORT_MANAGER", "Rapport hebdo N+1"
        WEEKLY_REPORT_TOP = "WEEKLY_REPORT_TOP", "Rapport hebdo direction"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="timesheet_reminder_logs")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="timesheet_reminder_logs",
    )
    kind = models.CharField(max_length=24, choices=Kind.choices)
    period_start = models.DateField()
    email_sent = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user", "kind", "period_start"],
                name="uniq_timesheet_reminder",
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.kind} · {self.period_start}"


class DashboardSnapshot(TimeStampedModel):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="dashboard_snapshots")
    snapshot_date = models.DateField(default=timezone.localdate)
    active_projects = models.PositiveIntegerField(default=0)
    completed_tasks = models.PositiveIntegerField(default=0)
    pending_tasks = models.PositiveIntegerField(default=0)
    blocked_tasks = models.PositiveIntegerField(default=0)
    active_members = models.PositiveIntegerField(default=0)
    remote_members = models.PositiveIntegerField(default=0)
    portfolio_health_percent = models.PositiveSmallIntegerField(default=0)
    delivery_forecast_percent = models.PositiveSmallIntegerField(default=0)
    open_risks = models.PositiveIntegerField(default=0)
    velocity_score = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("workspace", "snapshot_date")]
        ordering = ["-snapshot_date"]

    def __str__(self):
        return f"{self.workspace} · {self.snapshot_date}"


class UserPreference(TimeStampedModel):
    class Theme(models.TextChoices):
        LIGHT = "light", "Clair"
        DARK = "dark", "Sombre"
        SYSTEM = "system", "Système"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devflow_preference")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="user_preferences")
    theme = models.CharField(max_length=10, choices=Theme.choices, default=Theme.LIGHT)
    sidebar_collapsed = models.BooleanField(default=False)
    default_view = models.CharField(max_length=30, default="dashboard")
    show_ai_panel = models.BooleanField(default=True)
    notifications_enabled = models.BooleanField(default=True)

    def __str__(self):
        return f"Préférences de {self.user}"


# ══════════════════════════════════════════════════════════════════════════════
# 1. ÉTIQUETTES (Labels / Tags)
#    Manquait : aucun système de tagging pour les tâches et projets.
# ══════════════════════════════════════════════════════════════════════════════

class Label(TimeStampedModel):
    class Kind(models.TextChoices):
        TAG = "TAG", "Étiquette"
        # Entreprise / filiale du groupe à laquelle un projet ou une tâche est rattaché.
        COMPANY = "COMPANY", "Entreprise"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="labels")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.TAG, db_index=True)
    name = models.CharField(max_length=60)
    color = models.CharField(max_length=20, default="#F4722B")
    description = models.CharField(max_length=160, blank=True)

    class Meta:
        unique_together = [("workspace", "name")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class TaskLabel(TimeStampedModel):
    """Table de liaison Task ↔ Label (M2M explicite pour garder la traçabilité)."""
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="labels")
    label = models.ForeignKey(Label, on_delete=models.CASCADE, related_name="task_labels")
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )

    class Meta:
        unique_together = [("task", "label")]

    def __str__(self):
        return f"{self.label.name} → {self.task}"


class ProjectLabel(TimeStampedModel):
    """Même principe pour les projets."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="labels")
    label = models.ForeignKey(Label, on_delete=models.CASCADE, related_name="project_labels")

    class Meta:
        unique_together = [("project", "label")]

    def __str__(self):
        return f"{self.label.name} → {self.project}"


# ══════════════════════════════════════════════════════════════════════════════
# 2. DÉPENDANCES DE TÂCHES
#    Manquait : relation "bloque / est bloquée par" entre tâches.
# ══════════════════════════════════════════════════════════════════════════════

class TaskDependency(TimeStampedModel):
    class DependencyType(models.TextChoices):
        BLOCKS = "BLOCKS", "Bloque"
        IS_BLOCKED_BY = "IS_BLOCKED_BY", "Est bloquée par"
        RELATES_TO = "RELATES_TO", "Liée à"
        DUPLICATES = "DUPLICATES", "Duplique"
        CLONED_FROM = "CLONED_FROM", "Clonée depuis"

    from_task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="outgoing_dependencies")
    to_task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="incoming_dependencies")
    dependency_type = models.CharField(max_length=20, choices=DependencyType.choices, default=DependencyType.BLOCKS)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )

    class Meta:
        unique_together = [("from_task", "to_task", "dependency_type")]
        ordering = ["-created_at"]

    def clean(self):
        # Ids (pas les relations) : une tâche manquante ou invalide est déjà signalée par
        # le champ ; lire ``self.to_task`` levait RelatedObjectDoesNotExist (500).
        if self.from_task_id and self.from_task_id == self.to_task_id:
            raise ValidationError("Une tâche ne peut pas dépendre d'elle-même.")

    def __str__(self):
        return f"{self.from_task} {self.get_dependency_type_display()} {self.to_task}"


# ══════════════════════════════════════════════════════════════════════════════
# 3. CHECKLISTS DE TÂCHES
#    Manquait : sous-éléments de type checklist (différent des sous-tâches).
# ══════════════════════════════════════════════════════════════════════════════

class TaskChecklist(TimeStampedModel):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="checklists")
    title = models.CharField(max_length=160, default="Checklist")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return f"{self.title} · {self.task}"


class ChecklistItem(TimeStampedModel):
    checklist = models.ForeignKey(TaskChecklist, on_delete=models.CASCADE, related_name="items")
    text = models.CharField(max_length=220)
    is_checked = models.BooleanField(default=False)
    checked_at = models.DateTimeField(null=True, blank=True)
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="checked_items",
    )
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position"]

    def save(self, *args, **kwargs):
        if self.is_checked and not self.checked_at:
            self.checked_at = timezone.now()
        elif not self.is_checked:
            self.checked_at = None
            self.checked_by = None
        super().save(*args, **kwargs)

    def __str__(self):
        return self.text


# ══════════════════════════════════════════════════════════════════════════════
# 4. JALONS (Milestones)
#    Manquait : aucun concept de jalons projet (go-live, beta, release…).
# ══════════════════════════════════════════════════════════════════════════════

class Milestone(TimeStampedModel, SoftDeleteModel):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifié"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        AT_RISK = "AT_RISK", "À risque"
        DONE = "DONE", "Atteint"
        MISSED = "MISSED", "Manqué"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="milestones")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="milestones")
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PLANNED)
    due_date = models.DateField()
    completed_at = models.DateField(null=True, blank=True)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="owned_milestones",
    )

    class Meta:
        ordering = ["due_date"]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} · {self.name}"


class MilestoneTask(TimeStampedModel):
    """Association d'une tâche à un jalon."""
    milestone = models.ForeignKey(Milestone, on_delete=models.CASCADE, related_name="milestone_tasks")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="milestones")

    class Meta:
        unique_together = [("milestone", "task")]

    def __str__(self):
        return f"{self.task} → {self.milestone}"


# ══════════════════════════════════════════════════════════════════════════════
# 5. RELEASES / VERSIONS
#    Manquait : gestion des versions livrées (v1.0, v2.3-beta…).
# ══════════════════════════════════════════════════════════════════════════════

class Release(TimeStampedModel, SoftDeleteModel):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifiée"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        RELEASED = "RELEASED", "Publiée"
        CANCELLED = "CANCELLED", "Annulée"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="releases")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="releases")
    name = models.CharField(max_length=100)  # ex: "v2.4.0"
    tag = models.CharField(max_length=60, blank=True)  # ex: "stable", "beta"
    description = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PLANNED)
    release_date = models.DateField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)
    changelog = models.TextField(blank=True)
    release_url = models.URLField(blank=True)
    tasks = models.ManyToManyField(Task, blank=True, related_name="releases")
    sprints = models.ManyToManyField(Sprint, blank=True, related_name="releases")

    class Meta:
        unique_together = [("project", "name")]
        ordering = ["-release_date"]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} · {self.name}"


# ══════════════════════════════════════════════════════════════════════════════
# 6. ROADMAP
#    Manquait : feuille de route temporelle avec items positionnés.
# ══════════════════════════════════════════════════════════════════════════════

class Roadmap(TimeStampedModel, SoftDeleteModel):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="roadmaps")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    is_public = models.BooleanField(default=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="owned_roadmaps",
    )

    class Meta:
        unique_together = [("workspace", "name")]
        ordering = ["-start_date"]

    @property
    def duration_days(self):
        return (self.end_date - self.start_date).days + 1

    def __str__(self):
        return self.name


class RoadmapItem(TimeStampedModel):
    class ItemStatus(models.TextChoices):
        PLANNED = "PLANNED", "Planifié"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        DONE = "DONE", "Terminé"
        AT_RISK = "AT_RISK", "À risque"

    roadmap = models.ForeignKey(Roadmap, on_delete=models.CASCADE, related_name="items")
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="roadmap_items",
    )
    milestone = models.ForeignKey(
        Milestone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="roadmap_items",
    )
    title = models.CharField(max_length=160)
    color = models.CharField(max_length=20, default="#F4722B")
    status = models.CharField(max_length=15, choices=ItemStatus.choices, default=ItemStatus.PLANNED)
    start_date = models.DateField()
    end_date = models.DateField()
    row = models.PositiveIntegerField(default=0, help_text="Ligne d'affichage sur la roadmap")

    class Meta:
        ordering = ["start_date", "row"]

    def clean(self):
        errors = {}

        if self.end_date and self.start_date and self.end_date < self.start_date:
            errors["end_date"] = "La date de fin doit être postérieure ou égale à la date de début."

        if self.roadmap_id and self.start_date and self.start_date < self.roadmap.start_date:
            errors["start_date"] = "La date de début doit être comprise dans la période de la roadmap."

        if self.roadmap_id and self.end_date and self.end_date > self.roadmap.end_date:
            errors["end_date"] = "La date de fin doit être comprise dans la période de la roadmap."

        if self.project_id and self.milestone_id and self.milestone.project_id != self.project_id:
            errors["milestone"] = "Le jalon ne correspond pas au projet sélectionné."

        if errors:
            raise ValidationError(errors)

    @property
    def duration_days(self):
        return (self.end_date - self.start_date).days + 1

    def __str__(self):
        return f"{self.roadmap.name} · {self.title}"


# ══════════════════════════════════════════════════════════════════════════════
# 7. COLONNES KANBAN PERSONNALISÉES
#    Manquait : les colonnes du board sont codées en dur dans le frontend.
#    Chaque projet devrait pouvoir définir ses propres colonnes.
# ══════════════════════════════════════════════════════════════════════════════

class BoardColumn(TimeStampedModel):
    """Colonne Kanban configurable par projet."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="board_columns")
    name = models.CharField(max_length=80)
    mapped_status = models.CharField(
        max_length=20,
        choices=Task.Status.choices,
        blank=True,
        help_text="Statut Task auquel cette colonne correspond.",
    )
    position = models.PositiveIntegerField(default=0)
    color = models.CharField(max_length=20, blank=True)
    wip_limit = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Limite Work-In-Progress (0 = illimitée).",
    )
    is_done_column = models.BooleanField(default=False)
    # Phase 2 — Multi-modes (PR10) : permet de grouper les colonnes par phase
    # en mode Waterfall (ex: "Études · À faire", "Études · En cours", puis
    # "Construction · À faire", etc.). Reference forward-string car ProjectPhase
    # est défini plus bas dans le fichier.
    phase = models.ForeignKey(
        "ProjectPhase",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="board_columns",
        help_text="Optionnel : rattache la colonne à une phase Waterfall.",
    )

    class Meta:
        unique_together = [("project", "name")]
        ordering = ["position"]

    def __str__(self):
        return f"{self.project.name} · {self.name}"


# ══════════════════════════════════════════════════════════════════════════════
# 8. INVITATIONS AU WORKSPACE
#    Manquait : aucun workflow d'invitation par e-mail.
# ══════════════════════════════════════════════════════════════════════════════

class WorkspaceInvitation(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        ACCEPTED = "ACCEPTED", "Acceptée"
        DECLINED = "DECLINED", "Refusée"
        EXPIRED = "EXPIRED", "Expirée"
        REVOKED = "REVOKED", "Révoquée"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="invitations")
    email = models.EmailField()
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="sent_invitations",
    )
    role = models.CharField(
        max_length=20,
        choices=TeamMembership.Role.choices,
        default=TeamMembership.Role.DEVELOPER,
    )
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name="invitations")
    token = models.CharField(max_length=128, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("workspace", "email")]
        ordering = ["-created_at"]

    def is_expired(self):
        return timezone.now() > self.expires_at

    def __str__(self):
        return f"Invitation {self.email} → {self.workspace.name}"


# ══════════════════════════════════════════════════════════════════════════════
# 9. INTÉGRATIONS EXTERNES
#    Manquait : connexion à GitHub, GitLab, Jira, Slack, etc.
# ══════════════════════════════════════════════════════════════════════════════

class Integration(TimeStampedModel):
    class Provider(models.TextChoices):
        GITHUB = "GITHUB", "GitHub"
        GITLAB = "GITLAB", "GitLab"
        BITBUCKET = "BITBUCKET", "Bitbucket"
        JIRA = "JIRA", "Jira"
        SLACK = "SLACK", "Slack"
        TEAMS = "TEAMS", "Microsoft Teams"
        FIGMA = "FIGMA", "Figma"
        SENTRY = "SENTRY", "Sentry"
        DATADOG = "DATADOG", "Datadog"
        LINEAR = "LINEAR", "Linear"
        OTHER = "OTHER", "Autre"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        ERROR = "ERROR", "Erreur"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="integrations")
    provider = models.CharField(max_length=20, choices=Provider.choices)
    name = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    config = models.JSONField(default=dict, blank=True,
                              help_text="Paramètres propres au provider (org, repo, channel…)")
    # Les tokens sensibles doivent être chiffrés (ex: django-fernet-fields)
    access_token_encrypted = models.TextField(blank=True)
    refresh_token_encrypted = models.TextField(blank=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    installed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="installed_integrations",
    )

    class Meta:
        unique_together = [("workspace", "provider")]
        ordering = ["provider"]

    def __str__(self):
        return f"{self.get_provider_display()} · {self.workspace.name}"


class Webhook(TimeStampedModel):
    """Webhooks sortants (DevFlow → service externe)."""

    class Event(models.TextChoices):
        TASK_CREATED = "task.created", "Tâche créée"
        TASK_UPDATED = "task.updated", "Tâche mise à jour"
        TASK_COMPLETED = "task.completed", "Tâche terminée"
        SPRINT_STARTED = "sprint.started", "Sprint démarré"
        SPRINT_DONE = "sprint.done", "Sprint terminé"
        PR_MERGED = "pr.merged", "PR mergée"
        RISK_ESCALATED = "risk.escalated", "Risque escaladé"
        AI_INSIGHT = "ai.insight", "Insight IA"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="webhooks")
    url = models.URLField()
    secret = models.CharField(max_length=128, blank=True)
    events = models.JSONField(default=list, help_text="Liste des événements abonnés.")
    is_active = models.BooleanField(default=True)
    last_triggered_at = models.DateTimeField(null=True, blank=True)
    failure_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Webhook {self.url} · {self.workspace.name}"


# ══════════════════════════════════════════════════════════════════════════════
# 10. RÉACTIONS EMOJI
#     Manquait : réactions sur commentaires et messages (type Slack/GitHub).
# ══════════════════════════════════════════════════════════════════════════════

class Reaction(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reactions")
    emoji = models.CharField(max_length=10)
    # Relations génériques vers TaskComment ou Message (on garde deux FK nullable)
    task_comment = models.ForeignKey(
        TaskComment, on_delete=models.CASCADE,
        null=True, blank=True, related_name="reactions",
    )
    message = models.ForeignKey(
        Message, on_delete=models.CASCADE,
        null=True, blank=True, related_name="reactions",
    )

    class Meta:
        ordering = ["emoji"]

    def clean(self):
        if not self.task_comment and not self.message:
            raise ValidationError("Une réaction doit être liée à un commentaire ou à un message.")
        if self.task_comment and self.message:
            raise ValidationError("Une réaction ne peut pas être liée aux deux à la fois.")

    def __str__(self):
        return f"{self.emoji} · {self.user}"


# ══════════════════════════════════════════════════════════════════════════════
# 11. PIÈCES JOINTES AUX MESSAGES
#     Manquait : les Message n'avaient pas de système de fichiers joints.
# ══════════════════════════════════════════════════════════════════════════════

class MessageAttachment(TimeStampedModel):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="devflow/messages/attachments/")
    name = models.CharField(max_length=255, blank=True)
    mime_type = models.CharField(max_length=120, blank=True)
    size = models.PositiveBigIntegerField(default=0)

    def __str__(self):
        return self.name or self.file.name


# ══════════════════════════════════════════════════════════════════════════════
# 12. SPRINT REVIEW & RETROSPECTIVE
#     Manquait : compte-rendus des cérémonies Scrum.
# ══════════════════════════════════════════════════════════════════════════════

class SprintReview(TimeStampedModel):
    sprint = models.OneToOneField(Sprint, on_delete=models.CASCADE, related_name="review")
    held_at = models.DateTimeField(null=True, blank=True)
    facilitator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="facilitated_reviews",
    )
    demo_notes = models.TextField(blank=True)
    accepted_stories = models.ManyToManyField(BacklogItem, blank=True, related_name="reviewed_in")
    stakeholder_feedback = models.TextField(blank=True)
    velocity_actual = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"Review · {self.sprint}"


class SprintRetrospective(TimeStampedModel):
    sprint = models.OneToOneField(Sprint, on_delete=models.CASCADE, related_name="retrospective")
    held_at = models.DateTimeField(null=True, blank=True)
    facilitator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="facilitated_retros",
    )
    went_well = models.TextField(blank=True, help_text="Ce qui a bien fonctionné")
    to_improve = models.TextField(blank=True, help_text="Ce qui doit être amélioré")
    action_items = models.TextField(blank=True, help_text="Actions décidées")
    mood_score = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Score d'humeur d'équipe 1-5",
    )

    def __str__(self):
        return f"Rétro · {self.sprint}"


# ══════════════════════════════════════════════════════════════════════════════
# 13. CLÉS API WORKSPACE
#     Manquait : accès programmatique à l'API DevFlow par workspace.
# ══════════════════════════════════════════════════════════════════════════════

class APIKey(TimeStampedModel):
    class Scope(models.TextChoices):
        READ_ONLY = "READ_ONLY", "Lecture seule"
        READ_WRITE = "READ_WRITE", "Lecture / Écriture"
        ADMIN = "ADMIN", "Admin"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="api_keys")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_api_keys",
    )
    name = models.CharField(max_length=100)
    key_hash = models.CharField(max_length=128, unique=True, help_text="SHA-256 de la clé en clair.")
    key_prefix = models.CharField(max_length=10, help_text="Préfixe visible (ex: df_live_…)")
    scope = models.CharField(max_length=15, choices=Scope.choices, default=Scope.READ_ONLY)
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.key_prefix}… · {self.workspace.name}"


# ══════════════════════════════════════════════════════════════════════════════
# 14. PARAMÈTRES DU WORKSPACE
#     Manquait : configuration fine du workspace (au-delà du modèle Workspace).
# ══════════════════════════════════════════════════════════════════════════════

class WorkspaceSettings(TimeStampedModel):
    workspace = models.OneToOneField(Workspace, on_delete=models.CASCADE, related_name="settings")
    # Sprints
    default_sprint_duration_days = models.PositiveSmallIntegerField(default=14)
    story_points_scale = models.JSONField(
        default=list,
        help_text="Séquence de points ex: [1,2,3,5,8,13,21]",
    )
    # Notifications
    notify_task_assigned = models.BooleanField(default=True)
    notify_task_due_soon = models.BooleanField(default=True)
    notify_blocked_task = models.BooleanField(default=True)
    notify_pr_review = models.BooleanField(default=True)
    due_soon_threshold_days = models.PositiveSmallIntegerField(default=3)
    # IA
    ai_insights_enabled = models.BooleanField(default=True)
    ai_risk_auto_detect = models.BooleanField(default=True)
    ai_workload_suggestions = models.BooleanField(default=True)
    # Accès
    allow_guest_access = models.BooleanField(default=False)
    require_2fa = models.BooleanField(default=False)
    # Apparence
    primary_color = models.CharField(max_length=20, default="#F4722B")
    logo_url = models.URLField(blank=True)

    def __str__(self):
        return f"Settings · {self.workspace.name}"


# ══════════════════════════════════════════════════════════════════════════════
# 15. OKR — OBJECTIFS ET RÉSULTATS CLÉS
#     Manquait : alignement stratégique des équipes sur des objectifs mesurables.
# ══════════════════════════════════════════════════════════════════════════════

class Objective(TimeStampedModel, SoftDeleteModel):
    class Level(models.TextChoices):
        COMPANY = "COMPANY", "Entreprise"
        TEAM = "TEAM", "Équipe"
        INDIVIDUAL = "INDIVIDUAL", "Individuel"

    class Status(models.TextChoices):
        ON_TRACK = "ON_TRACK", "En bonne voie"
        AT_RISK = "AT_RISK", "À risque"
        BEHIND = "BEHIND", "En retard"
        DONE = "DONE", "Atteint"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="objectives")
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name="objectives")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="owned_objectives",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    level = models.CharField(max_length=15, choices=Level.choices, default=Level.TEAM)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ON_TRACK)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    start_date = models.DateField()
    end_date = models.DateField()
    quarter_label = models.CharField(max_length=20, blank=True, help_text="Ex: Q2 2026")

    class Meta:
        ordering = ["-start_date", "title"]

    def __str__(self):
        return self.title


class KeyResult(TimeStampedModel):
    class ResultType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Pourcentage"
        NUMBER = "NUMBER", "Nombre"
        BOOLEAN = "BOOLEAN", "Oui / Non"
        CURRENCY = "CURRENCY", "Montant"

    objective = models.ForeignKey(Objective, on_delete=models.CASCADE, related_name="key_results")
    title = models.CharField(max_length=200)
    result_type = models.CharField(max_length=15, choices=ResultType.choices, default=ResultType.PERCENTAGE)
    target_value = models.DecimalField(max_digits=14, decimal_places=2, default=100)
    current_value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    unit = models.CharField(max_length=30, blank=True, help_text="Ex: %, €, tickets")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="key_results",
    )

    class Meta:
        ordering = ["objective", "title"]

    @property
    def progress_percent(self):
        if self.target_value == 0:
            return 0
        value = int((self.current_value / self.target_value) * 100)
        return max(0, min(value, 100))

    def __str__(self):
        return f"{self.objective.title} · {self.title}"


class ProjectExpense(TimeStampedModel):
    class ExpenseStatus(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ESTIMATED = "ESTIMATED", "Estimatif"
        FORECAST = "FORECAST", "Prévisionnel"
        COMMITTED = "COMMITTED", "Engagé"
        ACCRUED = "ACCRUED", "Constaté"
        PAID = "PAID", "Décaissé"
        REJECTED = "REJECTED", "Rejeté"
        VALIDATED = "VALIDATED", "Validé"

    class ApprovalState(models.TextChoices):
        PENDING = "PENDING", "En attente"
        LEVEL1_APPROVED = "LEVEL1_APPROVED", "Validé niveau 1"
        LEVEL2_APPROVED = "LEVEL2_APPROVED", "Validé niveau 2"
        REJECTED = "REJECTED", "Rejeté"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="expenses")
    category = models.ForeignKey(
        CostCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="expenses",
    )
    task = models.ForeignKey("Task", on_delete=models.SET_NULL, null=True, blank=True, related_name="expenses")
    sprint = models.ForeignKey("Sprint", on_delete=models.SET_NULL, null=True, blank=True, related_name="expenses")
    milestone = models.ForeignKey("Milestone", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="expenses")

    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=ExpenseStatus.choices,
        default=ExpenseStatus.DRAFT,
    )

    approval_state = models.CharField(
        max_length=25,
        choices=ApprovalState.choices,
        default=ApprovalState.PENDING,
    )

    expense_date = models.DateField(default=timezone.localdate)
    committed_date = models.DateField(null=True, blank=True)
    paid_date = models.DateField(null=True, blank=True)

    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=10, default="XOF")
    vendor = models.CharField(max_length=150, blank=True)
    reference = models.CharField(max_length=120, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_project_expenses",
    )

    level1_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="level1_approved_project_expenses",
    )
    level1_approved_at = models.DateTimeField(null=True, blank=True)

    level2_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="level2_approved_project_expenses",
    )
    level2_approved_at = models.DateTimeField(null=True, blank=True)

    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rejected_project_expenses",
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validated_project_expenses",
    )
    validated_at = models.DateTimeField(null=True, blank=True)

    is_direct_cost = models.BooleanField(default=True)
    is_labor_cost = models.BooleanField(default=False)

    class Meta:
        ordering = ["-expense_date", "-created_at"]
        permissions = [
            ("approve_projectexpense_level1", "Peut valider une dépense au niveau 1"),
            ("approve_projectexpense_level2", "Peut valider une dépense au niveau 2"),
            ("view_projectexpense_financial", "Peut voir les dépenses projet"),
        ]

    def clean(self):
        errors = {}

        if self.amount is not None and self.amount < 0:
            errors["amount"] = "Le montant ne peut pas être négatif."

        if self.paid_date and self.committed_date and self.paid_date < self.committed_date:
            errors["paid_date"] = "La date de paiement ne peut pas être antérieure à la date d'engagement."

        if self.category:
            if getattr(self.category, "is_labor_category", False):
                self.is_labor_cost = True
                self.is_direct_cost = False
            elif getattr(self.category, "is_direct_cost_category", False):
                self.is_direct_cost = True

        if errors:
            raise ValidationError(errors)

    def approve_level1(self, user):
        if self.approval_state not in [self.ApprovalState.PENDING]:
            raise ValidationError("Cette dépense ne peut plus être validée au niveau 1.")

        self.approval_state = self.ApprovalState.LEVEL1_APPROVED
        self.level1_approved_by = user
        self.level1_approved_at = timezone.now()
        self.status = self.ExpenseStatus.COMMITTED
        self.save(update_fields=[
            "approval_state",
            "level1_approved_by",
            "level1_approved_at",
            "status",
            "updated_at",
        ])

    @property
    def can_be_edited(self):
        return self.approval_state == self.ApprovalState.PENDING

    def approve_level2(self, user):
        if self.approval_state not in [self.ApprovalState.LEVEL1_APPROVED]:
            raise ValidationError("La validation niveau 2 nécessite une validation niveau 1.")

        now = timezone.now()
        self.approval_state = self.ApprovalState.LEVEL2_APPROVED
        self.level2_approved_by = user
        self.level2_approved_at = now
        self.validated_by = user
        self.validated_at = now
        self.status = self.ExpenseStatus.VALIDATED
        self.save(update_fields=[
            "approval_state",
            "level2_approved_by",
            "level2_approved_at",
            "validated_by",
            "validated_at",
            "status",
            "updated_at",
        ])

    def reject(self, user, reason=""):
        now = timezone.now()
        self.approval_state = self.ApprovalState.REJECTED
        self.rejected_by = user
        self.rejected_at = now
        self.rejection_reason = reason or ""
        self.status = self.ExpenseStatus.REJECTED
        self.save(update_fields=[
            "approval_state",
            "rejected_by",
            "rejected_at",
            "rejection_reason",
            "status",
            "updated_at",
        ])

    @property
    def is_paid(self):
        return self.status == self.ExpenseStatus.PAID

    @property
    def is_committed(self):
        return self.status == self.ExpenseStatus.COMMITTED

    @property
    def is_fully_approved(self):
        return self.approval_state == self.ApprovalState.LEVEL2_APPROVED

    def __str__(self):
        return f"{self.project.name} · {self.title} · {self.amount}"


class ProjectDocumentImport(TimeStampedModel):
    class ImportStatus(models.TextChoices):
        UPLOADED = "UPLOADED", "Uploadé"
        PROCESSING = "PROCESSING", "En traitement"
        COMPLETED = "COMPLETED", "Terminé"
        FAILED = "FAILED", "Échec"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="project_imports")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    file = models.FileField(upload_to="devflow/project_imports/")
    status = models.CharField(max_length=20, choices=ImportStatus.choices, default=ImportStatus.UPLOADED)

    extracted_text = models.TextField(blank=True)
    ai_payload = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)

    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_imports",
    )

    def __str__(self):
        return f"Import {self.pk} · {self.workspace.name}"


class ProjectStakeholder(TimeStampedModel):
    """
    Partie prenante nommée d'un projet ou d'une activité (porteur, interlocuteur).

    Sert aux personnes qui ne sont pas (encore) des utilisateurs DevFlow : le
    nom est conservé tel quel, ``user`` est renseigné lorsqu'un rapprochement
    a été validé. Aucun compte n'est jamais créé à partir de cette table.
    """

    class Role(models.TextChoices):
        PORTEUR = "PORTEUR", "Porteur"
        PARTICIPANT = "PARTICIPANT", "Participant"
        INTERLOCUTEUR = "INTERLOCUTEUR", "Interlocuteur"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="stakeholders")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="stakeholders")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True, related_name="stakeholders")
    role = models.CharField(max_length=15, choices=Role.choices, default=Role.INTERLOCUTEUR)
    name = models.CharField(max_length=160)
    name_key = models.CharField(max_length=160, db_index=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="stakeholder_links")

    class Meta:
        ordering = ["role", "name"]
        indexes = [models.Index(fields=["project", "task", "role"], name="stakeholder_scope_idx")]

    def __str__(self):
        return f"{self.name} ({self.get_role_display()})"


class ProjectImportRecord(TimeStampedModel):
    """
    Trace d'une donnée importée : ligne source, texte d'origine, objet DevFlow
    créé / mis à jour / rattaché. Permet l'audit et l'annulation logique d'un
    import (``ProjectDocumentImport`` porte le fichier, la date et l'auteur).
    """

    class Action(models.TextChoices):
        CREATED = "CREATED", "Créé"
        UPDATED = "UPDATED", "Mis à jour"
        LINKED = "LINKED", "Rattaché"
        SKIPPED = "SKIPPED", "Ignoré"

    document_import = models.ForeignKey(ProjectDocumentImport, on_delete=models.CASCADE, related_name="records")
    section = models.CharField(max_length=12)
    row_number = models.PositiveIntegerField()
    field = models.CharField(max_length=40)
    item_index = models.PositiveSmallIntegerField(default=0)
    original_text = models.TextField(blank=True)
    action = models.CharField(max_length=10, choices=Action.choices)
    target_model = models.CharField(max_length=40, blank=True)
    target_id = models.PositiveBigIntegerField(null=True, blank=True)
    previous = models.JSONField(default=dict, blank=True)
    source_key = models.CharField(max_length=64, blank=True, db_index=True)
    rolled_back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["document_import", "section", "row_number"], name="import_record_row_idx")]

    def __str__(self):
        return f"{self.section} L{self.row_number} · {self.field} · {self.action}"


class ProjectKPI(TimeStampedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="kpis")
    name = models.CharField(max_length=120)
    value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    value_text = models.CharField(max_length=120, blank=True)
    unit = models.CharField(max_length=30, blank=True)
    module_name = models.CharField(max_length=160, blank=True)


class ProjectModuleROI(TimeStampedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="module_rois")
    module_name = models.CharField(max_length=160)
    estimated_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estimated_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    roi_percent = models.DecimalField(max_digits=8, decimal_places=2, default=0)


class SprintFinancialSnapshot(TimeStampedModel):
    sprint = models.ForeignKey(Sprint, on_delete=models.CASCADE, related_name="financial_snapshots")
    estimated_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)


class FeatureFinancialSnapshot(TimeStampedModel):
    backlog_item = models.ForeignKey(BacklogItem, on_delete=models.CASCADE, related_name="financial_snapshots")
    estimated_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estimated_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    roi_percent = models.DecimalField(max_digits=8, decimal_places=2, default=0)


# =========================================================================
# AI PROJECT STRUCTURING — Proposals
# =========================================================================
class ProjectAIProposal(TimeStampedModel):
    """
    Proposition IA générée à la création d'un projet (ou à la demande).
    Stocke la roadmap, milestones, sprints, backlog, tasks, dependencies,
    assignments suggérés. L'utilisateur valide ou rejette avant application.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente de génération"
        GENERATING = "GENERATING", "Génération en cours"
        READY = "READY", "Prête à validation"
        PARTIALLY_VALIDATED = "PARTIALLY_VALIDATED", "Partiellement validée"
        VALIDATED = "VALIDATED", "Validée"
        APPLIED = "APPLIED", "Appliquée au projet"
        REJECTED = "REJECTED", "Rejetée"
        FAILED = "FAILED", "Échec de génération"

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="ai_proposals",
    )
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="ai_proposals",
    )
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING)

    # Méta-données IA
    used_provider = models.CharField(max_length=50, blank=True)
    used_model = models.CharField(max_length=120, blank=True)
    tokens_used = models.PositiveIntegerField(default=0)
    raw_payload = models.JSONField(default=dict, blank=True)
    prompt_snapshot = models.TextField(blank=True)
    error_message = models.TextField(blank=True)

    # Synthèse pour la prévisualisation
    summary = models.TextField(blank=True)
    risks_summary = models.TextField(blank=True)
    recommendations = models.JSONField(default=list, blank=True)

    # Workflow
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_ai_proposals",
    )
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validated_ai_proposals",
    )
    validated_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Proposition IA projet"
        verbose_name_plural = "Propositions IA projet"

    def __str__(self):
        return f"Proposition IA · {self.project.name} · {self.get_status_display()}"

    # Helpers d'agrégation utilisés par les vues
    def items_by_kind(self, kind):
        return self.items.filter(kind=kind).order_by("order_index", "id")

    @property
    def task_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.TASK)

    @property
    def sprint_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.SPRINT)

    @property
    def milestone_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.MILESTONE)

    @property
    def roadmap_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.ROADMAP_ITEM)

    @property
    def backlog_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.BACKLOG)

    @property
    def dependency_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.DEPENDENCY)

    @property
    def assignment_items(self):
        return self.items_by_kind(ProjectAIProposalItem.Kind.ASSIGNMENT)

    @property
    def total_items_count(self):
        return self.items.count()

    @property
    def validated_items_count(self):
        return self.items.filter(item_status=ProjectAIProposalItem.ItemStatus.VALIDATED).count()

    @property
    def is_editable(self):
        return self.status in {
            self.Status.READY,
            self.Status.PARTIALLY_VALIDATED,
            self.Status.VALIDATED,
        }


class ProjectAIProposalItem(TimeStampedModel):
    """
    Item individuel d'une proposition IA. Le payload est volontairement
    flexible (JSONField) pour accueillir les attributs propres à chaque
    type sans multiplier les colonnes inutilisées.
    """

    class Kind(models.TextChoices):
        ROADMAP_ITEM = "ROADMAP_ITEM", "Phase roadmap"
        MILESTONE = "MILESTONE", "Jalon"
        SPRINT = "SPRINT", "Sprint"
        BACKLOG = "BACKLOG", "Élément de backlog"
        TASK = "TASK", "Tâche"
        DEPENDENCY = "DEPENDENCY", "Dépendance"
        ASSIGNMENT = "ASSIGNMENT", "Affectation"

    class ItemStatus(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposé"
        EDITED = "EDITED", "Modifié"
        VALIDATED = "VALIDATED", "Validé"
        REJECTED = "REJECTED", "Rejeté"
        APPLIED = "APPLIED", "Appliqué"

    proposal = models.ForeignKey(
        ProjectAIProposal,
        on_delete=models.CASCADE,
        related_name="items",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    item_status = models.CharField(
        max_length=15,
        choices=ItemStatus.choices,
        default=ItemStatus.PROPOSED,
    )

    # Identifiant logique pour les références internes (ex. pour relier
    # une dépendance à une tâche par son `local_ref`)
    local_ref = models.CharField(max_length=80, blank=True)

    # Champs courants (suffisants pour 90% des cas)
    title = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    order_index = models.PositiveIntegerField(default=0)

    # Tâche-spécifique (les autres types peuvent réutiliser ce qui leur sert)
    priority = models.CharField(max_length=20, blank=True)
    complexity = models.CharField(max_length=20, blank=True)
    estimate_hours = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    recommended_profile = models.CharField(max_length=120, blank=True)
    recommended_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="proposed_assignments",
    )
    sprint_ref = models.CharField(max_length=80, blank=True)
    milestone_ref = models.CharField(max_length=80, blank=True)
    depends_on_refs = models.JSONField(default=list, blank=True)
    acceptance_criteria = models.JSONField(default=list, blank=True)

    # Sprint-spécifique
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    velocity_target = models.PositiveIntegerField(default=0)

    # Free-form payload (extensions futures sans migration)
    extra_payload = models.JSONField(default=dict, blank=True)

    # Workflow
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="edited_ai_proposal_items",
    )
    edited_at = models.DateTimeField(null=True, blank=True)
    applied_object_id = models.PositiveIntegerField(null=True, blank=True)
    applied_object_model = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["proposal", "kind", "order_index"]
        indexes = [
            models.Index(fields=["proposal", "kind"]),
            models.Index(fields=["proposal", "item_status"]),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.title or self.local_ref}"


class ProjectMeeting(TimeStampedModel, SoftDeleteModel):
    """Réunion projet (cadrage, suivi, sprint review, comité, etc.)."""

    class MeetingType(models.TextChoices):
        FRAMING = "FRAMING", "Cadrage"
        FOLLOW_UP = "FOLLOW_UP", "Suivi"
        SPRINT_REVIEW = "SPRINT_REVIEW", "Sprint review"
        PROJECT_COMMITTEE = "PROJECT_COMMITTEE", "Comité projet"
        STEERING_COMMITTEE = "STEERING_COMMITTEE", "Comité de pilotage"
        RETROSPECTIVE = "RETROSPECTIVE", "Rétrospective"
        OTHER = "OTHER", "Autre"

    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifiée"
        HELD = "HELD", "Tenue"
        CANCELLED = "CANCELLED", "Annulée"
        POSTPONED = "POSTPONED", "Reportée"

    workspace = models.ForeignKey(
        "Workspace", on_delete=models.CASCADE, related_name="meetings"
    )
    # Une réunion peut couvrir plusieurs projets en revue (comité, sprint
    # review multi-projets…). Le champ ``project`` reste optionnel pour
    # rétro-compatibilité avec les réunions 1-projet existantes.
    project = models.ForeignKey(
        "Project", on_delete=models.CASCADE, related_name="meetings",
        null=True, blank=True,
        help_text="Projet principal (optionnel). Pour une revue multi-projets, utilisez plutôt 'projects'.",
    )
    projects = models.ManyToManyField(
        "Project",
        related_name="committee_meetings",
        blank=True,
        help_text="Projets passés en revue dans cette réunion (comité, revue, etc.).",
    )
    series = models.ForeignKey(
        "MeetingSeries", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="occurrences",
        help_text="Si l'occurrence vient d'une série récurrente.",
    )
    sprint = models.ForeignKey(
        "Sprint", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="meetings",
    )
    title = models.CharField(max_length=200)
    meeting_type = models.CharField(
        max_length=25, choices=MeetingType.choices, default=MeetingType.FOLLOW_UP,
    )
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.PLANNED,
    )

    scheduled_at = models.DateTimeField()
    duration_minutes = models.PositiveIntegerField(default=60)
    location = models.CharField(max_length=200, blank=True)
    meeting_link = models.URLField(blank=True)

    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="organized_meetings",
    )
    internal_participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="attended_meetings",
        blank=True,
    )
    external_participants = models.TextField(
        blank=True,
        help_text="Liste libre, un par ligne (Nom — Société — Email)",
    )

    agenda = models.TextField(blank=True, help_text="Ordre du jour")
    notes = models.TextField(blank=True, help_text="Prise de notes / compte-rendu")
    decisions = models.TextField(blank=True, help_text="Décisions prises")
    blockers = models.TextField(blank=True, help_text="Points bloquants")
    next_steps = models.TextField(blank=True, help_text="Prochaine étape")

    # Synthèse IA (générée à la demande)
    ai_summary = models.TextField(blank=True)
    ai_extracted_at = models.DateTimeField(null=True, blank=True)
    ai_used_provider = models.CharField(max_length=50, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="created_meetings",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="updated_meetings",
    )

    class Meta:
        ordering = ["-scheduled_at"]
        verbose_name = "Réunion projet"
        verbose_name_plural = "Réunions projet"
        permissions = [
            ("ai_process_meeting", "Peut lancer le traitement IA d'une réunion"),
        ]

    def __str__(self):
        if self.project_id:
            return f"{self.title} · {self.project.name}"
        return self.title

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    @property
    def duration_label(self):
        h, m = divmod(self.duration_minutes or 0, 60)
        if h and m:
            return f"{h}h {m:02d}"
        if h:
            return f"{h}h"
        return f"{m} min"

    @property
    def participants_count(self):
        external = sum(1 for line in (self.external_participants or "").splitlines() if line.strip())
        return self.internal_participants.count() + external

    @property
    def status_color(self):
        return {
            self.Status.PLANNED: "cyan",
            self.Status.HELD: "green",
            self.Status.CANCELLED: "red",
            self.Status.POSTPONED: "amber",
        }.get(self.status, "cyan")


class MeetingActionItem(TimeStampedModel):
    """Action décidée pendant une réunion. Convertible en Task."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Ouverte"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        DONE = "DONE", "Terminée"
        CANCELLED = "CANCELLED", "Annulée"

    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE, related_name="action_items",
    )
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="meeting_action_items",
    )
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.OPEN,
    )
    priority = models.CharField(
        max_length=20,
        choices=[
            ("LOW", "Low"), ("MEDIUM", "Medium"),
            ("HIGH", "High"), ("CRITICAL", "Critique"),
        ],
        default="MEDIUM",
    )

    # Lien optionnel vers la Task créée à partir de cette action
    converted_task = models.ForeignKey(
        "Task",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="source_meeting_actions",
    )
    converted_at = models.DateTimeField(null=True, blank=True)
    converted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="converted_meeting_actions",
    )

    class Meta:
        ordering = ["due_date", "-created_at"]
        verbose_name = "Action de réunion"
        verbose_name_plural = "Actions de réunion"

    def __str__(self):
        return f"{self.title} · {self.meeting.title}"


class MeetingAttachment(TimeStampedModel):
    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE, related_name="attachments",
    )
    file = models.FileField(upload_to="devflow/meetings/")
    label = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="meeting_uploads",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.label or self.file.name


# ─────────────────────────────────────────────────────────────────────────
# PR-MEET-RSVP : Statut RSVP + Présence par participant
# ─────────────────────────────────────────────────────────────────────────
class MeetingParticipation(TimeStampedModel):
    """
    Statut RSVP + Présence d'un User pour une ProjectMeeting donnée.

    Coexistence avec ``ProjectMeeting.internal_participants`` (M2M existant) :
    on synchronise les deux dans le form de création/édition pour ne pas
    casser le code existant. ``internal_participants`` reste la source de
    vérité pour "qui est invité" — cette table en est l'extension.

    Cycle de vie :
      1. Création réunion → 1 row par invité (rsvp_status=INVITED)
      2. Avant la réunion → l'invité peut self-RSVP (ACCEPTED/DECLINED/TENTATIVE)
      3. Pendant / après → l'invité confirme sa présence OU l'organisateur
         marque la présence (admin override).
    """

    class RSVPStatus(models.TextChoices):
        INVITED = "INVITED", "Invité"
        ACCEPTED = "ACCEPTED", "Accepté"
        DECLINED = "DECLINED", "Décliné"
        TENTATIVE = "TENTATIVE", "Peut-être"

    class AttendanceStatus(models.TextChoices):
        UNKNOWN = "UNKNOWN", "Non renseigné"
        PRESENT = "PRESENT", "Présent"
        ABSENT = "ABSENT", "Absent"
        LATE = "LATE", "Retard"
        LEFT_EARLY = "LEFT_EARLY", "Parti tôt"

    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE,
        related_name="participations",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="meeting_participations",
    )

    # RSVP (avant la réunion)
    rsvp_status = models.CharField(
        max_length=12, choices=RSVPStatus.choices,
        default=RSVPStatus.INVITED, db_index=True,
    )
    rsvp_at = models.DateTimeField(null=True, blank=True)
    rsvp_note = models.CharField(max_length=300, blank=True)

    # Présence (pendant / après la réunion)
    attendance_status = models.CharField(
        max_length=12, choices=AttendanceStatus.choices,
        default=AttendanceStatus.UNKNOWN, db_index=True,
    )
    attendance_marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="marked_attendances",
        help_text="L'utilisateur qui a marqué la présence (souvent l'organisateur).",
    )
    attendance_marked_at = models.DateTimeField(null=True, blank=True)
    self_confirmed = models.BooleanField(
        default=False,
        help_text="True si le participant lui-même a confirmé sa présence.",
    )

    class Meta:
        unique_together = [("meeting", "user")]
        ordering = ["meeting", "user__last_name", "user__first_name"]
        indexes = [
            models.Index(fields=["meeting", "rsvp_status"]),
            models.Index(fields=["meeting", "attendance_status"]),
        ]
        verbose_name = "Participation à une réunion"
        verbose_name_plural = "Participations aux réunions"

    def __str__(self):
        return f"{self.user} → {self.meeting.title} ({self.rsvp_status})"

    @property
    def is_attended(self) -> bool:
        """Le participant a-t-il été réellement présent ?"""
        return self.attendance_status in (
            self.AttendanceStatus.PRESENT, self.AttendanceStatus.LATE,
            self.AttendanceStatus.LEFT_EARLY,
        )

    @property
    def rsvp_badge_color(self) -> str:
        return {
            self.RSVPStatus.INVITED: "amber",
            self.RSVPStatus.ACCEPTED: "green",
            self.RSVPStatus.DECLINED: "red",
            self.RSVPStatus.TENTATIVE: "cyan",
        }.get(self.rsvp_status, "amber")

    @property
    def attendance_badge_color(self) -> str:
        return {
            self.AttendanceStatus.UNKNOWN: "amber",
            self.AttendanceStatus.PRESENT: "green",
            self.AttendanceStatus.ABSENT: "red",
            self.AttendanceStatus.LATE: "amber",
            self.AttendanceStatus.LEFT_EARLY: "amber",
        }.get(self.attendance_status, "amber")


# ─────────────────────────────────────────────────────────────────────────
# PR-MEET-AGENDA-LIVE : Ordre du jour structuré (items individuels)
# ─────────────────────────────────────────────────────────────────────────
class MeetingAgendaItem(TimeStampedModel):
    """
    Un point d'ordre du jour structuré et trackable.

    Contrairement au champ ``ProjectMeeting.agenda`` (texte libre), cette
    table permet l'édition live pendant la réunion : ajout, suppression,
    réordonnancement (drag-and-drop via ``position``), marquage du statut
    (à traiter / en cours / traité / reporté).
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "À traiter"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        DONE = "DONE", "Traité"
        POSTPONED = "POSTPONED", "Reporté"
        SKIPPED = "SKIPPED", "Passé"

    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE,
        related_name="agenda_items",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="owned_agenda_items",
        help_text="Personne qui présente / défend ce point",
    )
    duration_minutes = models.PositiveIntegerField(
        default=5,
        help_text="Durée estimée allouée à ce point (min).",
    )
    position = models.PositiveIntegerField(default=0, db_index=True)
    status = models.CharField(
        max_length=15, choices=Status.choices,
        default=Status.PENDING, db_index=True,
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, help_text="Notes prises pendant ce point.")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="created_agenda_items",
    )

    class Meta:
        ordering = ["position", "id"]
        indexes = [
            models.Index(fields=["meeting", "position"]),
            models.Index(fields=["meeting", "status"]),
        ]
        verbose_name = "Point d'ordre du jour"
        verbose_name_plural = "Points d'ordre du jour"

    def __str__(self):
        return f"{self.position}. {self.title}"

    @property
    def status_color(self):
        return {
            self.Status.PENDING: "amber",
            self.Status.IN_PROGRESS: "cyan",
            self.Status.DONE: "green",
            self.Status.POSTPONED: "red",
            self.Status.SKIPPED: "gray",
        }.get(self.status, "amber")


# ─────────────────────────────────────────────────────────────────────────
# Module Enregistrement audio + transcription IA (PR-REC-1)
# ─────────────────────────────────────────────────────────────────────────
def _recording_storage():
    """
    Storage dédié aux enregistrements audio (bucket MinIO/S3 séparé).
    Fallback sur le default storage si la config 'recordings' n'existe pas
    (par ex. en dev local sans MinIO configuré).
    """
    try:
        from django.core.files.storage import storages
        return storages["recordings"]
    except Exception:
        from django.core.files.storage import default_storage
        return default_storage


def _audio_upload_path(instance, filename):
    """Chemin : devflow/recordings/<workspace_id>/<meeting_id>/<filename>"""
    meeting_id = instance.meeting_id or "orphan"
    workspace_id = (instance.workspace_id
                    or (instance.meeting.workspace_id if instance.meeting_id else "orphan"))
    return f"devflow/recordings/{workspace_id}/{meeting_id}/{filename}"


def _speaker_sample_upload_path(instance, filename):
    """Chemin : devflow/recordings/<ws>/<meeting>/samples/<label>/<filename>"""
    rec = instance.recording
    workspace_id = rec.workspace_id or rec.meeting.workspace_id
    meeting_id = rec.meeting_id
    label = instance.speaker_label or "unknown"
    return f"devflow/recordings/{workspace_id}/{meeting_id}/samples/{label}/{filename}"


class MeetingRecording(TimeStampedModel):
    """
    Enregistrement audio d'une réunion. Stocke le fichier audio brut + le
    statut du pipeline IA (upload → transcription → diarisation → mapping
    voix → résumé).

    Isolation tenant via ``workspace`` FK + duplication depuis ``meeting``.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        UPLOADING = "uploading", "Upload en cours"
        UPLOADED = "uploaded", "Audio uploadé"
        TRANSCRIBING = "transcribing", "Transcription en cours"
        DIARIZING = "diarizing", "Détection des voix"
        WAITING_SPEAKER_MAPPING = "waiting_speaker_mapping", "Identification voix"
        GENERATING_SUMMARY = "generating_summary", "Génération du compte-rendu"
        COMPLETED = "completed", "Terminé"
        FAILED = "failed", "Échec"
        CANCELLED = "cancelled", "Annulé"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="meeting_recordings",
    )
    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE, related_name="recordings",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name="recordings_made",
    )

    audio_file = models.FileField(
        upload_to=_audio_upload_path, max_length=600, null=True, blank=True,
        storage=_recording_storage,
        help_text="Fichier audio brut (webm/opus/mp3/wav).",
    )
    original_filename = models.CharField(max_length=255, blank=True)
    mime_type = models.CharField(max_length=80, blank=True)
    duration_seconds = models.FloatField(default=0)
    file_size_bytes = models.BigIntegerField(default=0)

    status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.DRAFT,
        db_index=True,
    )
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    # ── Consentement RGPD ──────────────────────────────────────────────
    consent_acknowledged = models.BooleanField(
        default=False,
        help_text="L'organisateur a confirmé avoir informé les participants.",
    )
    consent_acknowledged_at = models.DateTimeField(null=True, blank=True)

    # ── Transcription / IA ─────────────────────────────────────────────
    full_transcript = models.TextField(blank=True)
    final_transcript = models.TextField(
        blank=True,
        help_text="Transcript final avec noms réels des speakers (post-mapping).",
    )
    summary_markdown = models.TextField(
        blank=True,
        help_text="Compte-rendu structuré (Markdown) généré par l'IA.",
    )
    transcription_provider = models.CharField(max_length=40, blank=True)
    summary_provider = models.CharField(max_length=40, blank=True)
    tokens_used = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Enregistrement de réunion"
        verbose_name_plural = "Enregistrements de réunion"
        indexes = [
            models.Index(fields=["workspace", "status"]),
            models.Index(fields=["meeting", "-created_at"]),
        ]

    def __str__(self):
        return f"Enregistrement de {self.meeting.title} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.meeting_id:
            self.workspace = self.meeting.workspace
        super().save(*args, **kwargs)

    @property
    def is_terminal(self):
        return self.status in {
            self.Status.COMPLETED, self.Status.FAILED, self.Status.CANCELLED,
        }

    # PR-REC-UX : progression % par étape pour l'affichage UI
    # On expose 2 propriétés : progress_percent (0-100) et progress_label
    # (texte court). Les vues htmx les utilisent pour la barre de progression.
    _PROGRESS_TABLE = {
        Status.DRAFT: (0, "En attente"),
        Status.UPLOADING: (5, "Envoi de l'audio"),
        Status.UPLOADED: (15, "Audio reçu"),
        Status.TRANSCRIBING: (35, "Transcription IA"),
        Status.DIARIZING: (55, "Détection des voix"),
        Status.WAITING_SPEAKER_MAPPING: (70, "Identification des voix (humain)"),
        Status.GENERATING_SUMMARY: (88, "Génération du compte-rendu"),
        Status.COMPLETED: (100, "Terminé"),
        Status.FAILED: (100, "Échec"),
        Status.CANCELLED: (100, "Annulé"),
    }

    @property
    def progress_percent(self) -> int:
        return self._PROGRESS_TABLE.get(self.status, (0, ""))[0]

    @property
    def progress_label(self) -> str:
        return self._PROGRESS_TABLE.get(self.status, (0, "—"))[1]

    @property
    def progress_color(self) -> str:
        """Couleur Tailwind pour la barre selon état."""
        if self.status == self.Status.FAILED:
            return "devred"
        if self.status == self.Status.CANCELLED:
            return "devamber"
        if self.status == self.Status.COMPLETED:
            return "devgreen"
        return "devaccent"


class SpeakerSegment(TimeStampedModel):
    """
    Segment de transcription diarisé (1 speaker × 1 plage temporelle).
    Issu de la sortie AssemblyAI utterances.
    """
    recording = models.ForeignKey(
        MeetingRecording, on_delete=models.CASCADE, related_name="segments",
    )
    speaker_label = models.CharField(
        max_length=40,
        help_text="Label brut diarisé (ex: 'SPEAKER_00', 'A', 'B').",
    )
    start_seconds = models.FloatField(default=0)
    end_seconds = models.FloatField(default=0)
    text = models.TextField()
    confidence = models.FloatField(default=0)

    class Meta:
        ordering = ["recording", "start_seconds", "id"]
        indexes = [
            models.Index(fields=["recording", "speaker_label"]),
            models.Index(fields=["recording", "start_seconds"]),
        ]

    def __str__(self):
        return f"{self.speaker_label} [{self.start_seconds:.1f}-{self.end_seconds:.1f}]"


class DetectedSpeaker(TimeStampedModel):
    """
    Voix unique détectée dans l'enregistrement, à mapper manuellement à
    un MeetingParticipant. Stocke un extrait audio représentatif (10s max)
    pour permettre l'identification à l'oreille.
    """
    recording = models.ForeignKey(
        MeetingRecording, on_delete=models.CASCADE, related_name="speakers",
    )
    speaker_label = models.CharField(max_length=40, db_index=True)
    display_name = models.CharField(max_length=200, blank=True)
    total_duration_seconds = models.FloatField(default=0)
    total_segments = models.PositiveIntegerField(default=0)

    sample_audio = models.FileField(
        upload_to=_speaker_sample_upload_path, max_length=600,
        null=True, blank=True,
        storage=_recording_storage,
        help_text="Extrait MP3 ~8s pour identification à l'oreille.",
    )
    sample_start_seconds = models.FloatField(default=0)
    sample_end_seconds = models.FloatField(default=0)

    # ── Mapping manuel ─────────────────────────────────────────────────
    mapped_participant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name="speaker_mappings",
    )
    is_confirmed = models.BooleanField(default=False)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name="confirmed_speaker_mappings",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["recording", "speaker_label"]
        constraints = [
            models.UniqueConstraint(
                fields=["recording", "speaker_label"],
                name="uniq_detected_speaker_per_recording",
            ),
        ]
        indexes = [
            models.Index(fields=["recording", "is_confirmed"]),
        ]

    def __str__(self):
        if self.mapped_participant:
            return f"{self.speaker_label} → {self.mapped_participant}"
        return self.speaker_label


class SpeakerParticipantMapping(TimeStampedModel):
    """
    Trace historique des mappings voix → participant. Permet l'audit et le
    rollback. Une seule mapping ACTIVE à un instant T pour un couple
    (recording, speaker_label).
    """
    recording = models.ForeignKey(
        MeetingRecording, on_delete=models.CASCADE,
        related_name="speaker_mappings",
    )
    speaker_label = models.CharField(max_length=40)
    participant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="received_speaker_mappings",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name="speaker_mappings_made",
    )
    is_active = models.BooleanField(default=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recording", "speaker_label", "is_active"]),
        ]

    def __str__(self):
        return f"{self.speaker_label} → {self.participant}"


class RecordingAIExtraction(TimeStampedModel):
    """
    Brouillons IA (décisions, actions, risques) à valider par l'utilisateur
    avant création des vrais objets DevFlow (MeetingActionItem, etc.).

    Permet à l'utilisateur de cocher / décocher ce qu'il garde avant que
    le système crée les enregistrements définitifs.
    """

    class Kind(models.TextChoices):
        DECISION = "decision", "Décision"
        ACTION = "action", "Action"
        RISK = "risk", "Risque"
        NOTE = "note", "Note"
        # PR-MEET-6 : suggestions IA de création d'objets DevFlow
        PROJECT_SUGGESTION = "project_suggestion", "Suggestion : nouveau projet"
        SPRINT_SUGGESTION = "sprint_suggestion", "Suggestion : nouveau sprint"
        MILESTONE_SUGGESTION = "milestone_suggestion", "Suggestion : nouveau jalon"
        # PR-MEET-6 : références à des entités EXISTANTES mentionnées
        PROJECT_MENTION = "project_mention", "Projet mentionné"
        SPRINT_MENTION = "sprint_mention", "Sprint mentionné"
        MILESTONE_MENTION = "milestone_mention", "Jalon mentionné"
        # PR-MEET-AI-ENRICH : tâches détectées + suggérées
        TASK_MENTION = "task_mention", "Tâche mentionnée"
        TASK_SUGGESTION = "task_suggestion", "Suggestion : nouvelle tâche"

    recording = models.ForeignKey(
        MeetingRecording, on_delete=models.CASCADE,
        related_name="ai_extractions",
    )
    # max_length=25 pour tenir 'milestone_suggestion' (20 chars) + marge
    kind = models.CharField(max_length=25, choices=Kind.choices)
    title = models.CharField(max_length=250)
    description = models.TextField(blank=True)
    assignee_hint = models.CharField(
        max_length=120, blank=True,
        help_text="Nom détecté par l'IA (à matcher à un User si possible).",
    )
    due_date_hint = models.CharField(max_length=80, blank=True)
    priority_hint = models.CharField(max_length=15, blank=True)
    confidence = models.FloatField(default=0)
    is_accepted = models.BooleanField(
        default=False,
        help_text="L'utilisateur a confirmé cette extraction.",
    )
    accepted_at = models.DateTimeField(null=True, blank=True)
    # FK vers les objets DevFlow réels créés à l'acceptation
    created_action_item = models.ForeignKey(
        MeetingActionItem, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="source_extraction",
    )

    class Meta:
        ordering = ["recording", "kind", "id"]
        indexes = [
            models.Index(fields=["recording", "kind", "is_accepted"]),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.title[:50]}"


# ─────────────────────────────────────────────────────────────────────────
# Réunions cycliques (séries) + revue projet par projet (PR-MEET-1)
# ─────────────────────────────────────────────────────────────────────────
class MeetingSeries(TimeStampedModel, SoftDeleteModel):
    """
    Série récurrente de réunions (ex: Comité hebdo lundi 9h, Daily 9h30,
    Sprint Review tous les 14 jours, Comité de pilotage mensuel).

    Une série génère automatiquement des occurrences ``ProjectMeeting``
    (cf. ``MeetingService.generate_occurrences`` + Celery beat journalier).
    Chaque occurrence reste éditable indépendamment (notes, participants,
    statut), la série ne pousse que les valeurs par défaut.
    """

    class Recurrence(models.TextChoices):
        NONE = "NONE", "Aucune (réunion unique)"
        DAILY = "DAILY", "Quotidienne (jours ouvrés)"
        WEEKLY = "WEEKLY", "Hebdomadaire"
        BIWEEKLY = "BIWEEKLY", "Bi-hebdomadaire"
        MONTHLY = "MONTHLY", "Mensuelle (jour du mois)"

    workspace = models.ForeignKey(
        "Workspace", on_delete=models.CASCADE, related_name="meeting_series"
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    meeting_type = models.CharField(
        max_length=25,
        choices=ProjectMeeting.MeetingType.choices,
        default=ProjectMeeting.MeetingType.FOLLOW_UP,
    )

    # ── Récurrence ─────────────────────────────────────────────────────
    recurrence = models.CharField(
        max_length=15, choices=Recurrence.choices, default=Recurrence.WEEKLY,
    )
    # WEEKLY / BIWEEKLY : jour de la semaine (0=lundi, 6=dimanche)
    weekday = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Pour les récurrences hebdo/bi-hebdo : 0=lundi…6=dimanche.",
    )
    # MONTHLY : jour du mois (1-31). 0 = dernier jour du mois.
    month_day = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Pour la récurrence mensuelle : 1-31, ou 0 = dernier jour.",
    )

    # ── Heure & durée ──────────────────────────────────────────────────
    time_local = models.TimeField(
        help_text="Heure locale de l'occurrence (ex: 09:30).",
    )
    duration_minutes = models.PositiveIntegerField(default=60)
    location = models.CharField(max_length=200, blank=True)
    meeting_link = models.URLField(blank=True)

    # ── Validité de la série ───────────────────────────────────────────
    start_date = models.DateField(
        help_text="Date de la 1ère occurrence (ex: lundi prochain).",
    )
    end_date = models.DateField(
        null=True, blank=True,
        help_text="Si renseignée, plus aucune occurrence après cette date.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Si False, la génération auto cesse mais l'historique reste.",
    )

    # ── Participants & projets par défaut ──────────────────────────────
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="organized_meeting_series",
    )
    default_participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="default_meeting_series",
        blank=True,
        help_text="Participants invités automatiquement à chaque occurrence.",
    )
    default_projects = models.ManyToManyField(
        "Project",
        related_name="default_meeting_series",
        blank=True,
        help_text=(
            "Projets pré-renseignés en revue à chaque occurrence. "
            "Permet le scénario 'Comité hebdo : on passe TOUS les projets en revue'."
        ),
    )
    default_agenda = models.TextField(
        blank=True,
        help_text="Ordre du jour par défaut (peut être édité par occurrence).",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="created_meeting_series",
    )

    class Meta:
        ordering = ["-is_active", "name"]
        verbose_name = "Série de réunions"
        verbose_name_plural = "Séries de réunions"
        indexes = [
            models.Index(fields=["workspace", "is_active"]),
        ]

    def __str__(self):
        return self.name

    @property
    def recurrence_label(self):
        """Libellé humain de la récurrence (ex: 'Tous les lundis à 09:30')."""
        days = ["lundi", "mardi", "mercredi", "jeudi",
                "vendredi", "samedi", "dimanche"]
        time_str = self.time_local.strftime("%H:%M") if self.time_local else ""
        if self.recurrence == self.Recurrence.NONE:
            return f"Unique · {self.start_date} {time_str}"
        if self.recurrence == self.Recurrence.DAILY:
            return f"Tous les jours ouvrés à {time_str}"
        if self.recurrence == self.Recurrence.WEEKLY:
            day = days[self.weekday] if self.weekday is not None else "?"
            return f"Tous les {day}s à {time_str}"
        if self.recurrence == self.Recurrence.BIWEEKLY:
            day = days[self.weekday] if self.weekday is not None else "?"
            return f"Un {day} sur deux à {time_str}"
        if self.recurrence == self.Recurrence.MONTHLY:
            d = "dernier" if self.month_day == 0 else f"{self.month_day}"
            return f"Le {d} jour de chaque mois à {time_str}"
        return self.get_recurrence_display()


class MeetingDecision(TimeStampedModel, SoftDeleteModel):
    """
    Registre transversal des décisions prises en réunion (PR-MEET-5).

    Plus structuré que le champ texte ``ProjectMeeting.decisions`` : permet
    de filtrer/rechercher toutes les décisions du workspace, de tracker
    leur exécution et de les lier à plusieurs projets.

    Une RecordingAIExtraction acceptée peut créer un MeetingDecision réel
    (via ``source_extraction`` FK ajoutée plus tard si besoin).
    """

    class Status(models.TextChoices):
        VALIDATED = "VALIDATED", "Validée"
        PENDING = "PENDING", "En attente"
        EXECUTED = "EXECUTED", "Exécutée"
        REVERSED = "REVERSED", "Annulée"

    class Category(models.TextChoices):
        STRATEGIC = "STRATEGIC", "Stratégique"
        BUDGETARY = "BUDGETARY", "Budgétaire"
        OPERATIONAL = "OPERATIONAL", "Opérationnelle"
        TECHNICAL = "TECHNICAL", "Technique"
        HR = "HR", "RH"
        OTHER = "OTHER", "Autre"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="meeting_decisions",
    )
    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="structured_decisions",
        help_text="Réunion à l'origine de la décision (peut être null si décision hors réunion).",
    )
    projects = models.ManyToManyField(
        "Project", related_name="meeting_decisions", blank=True,
        help_text="Projets impactés par cette décision.",
    )
    task = models.ForeignKey(
        "Task", on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions",
        help_text="Tâche / activité concernée lorsque la décision porte sur une activité précise.",
    )

    title = models.CharField(max_length=250)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=15, choices=Category.choices, default=Category.OPERATIONAL,
        db_index=True,
    )
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.VALIDATED,
        db_index=True,
    )
    decided_at = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="decisions_made",
    )
    executed_at = models.DateTimeField(null=True, blank=True)
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="decisions_executed",
    )
    impact_summary = models.TextField(blank=True)
    cost_impact = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
    )

    class Meta:
        ordering = ["-decided_at", "-id"]
        verbose_name = "Décision de réunion"
        verbose_name_plural = "Décisions de réunion"
        indexes = [
            models.Index(fields=["workspace", "status"]),
            models.Index(fields=["workspace", "-decided_at"]),
        ]

    def __str__(self):
        return f"{self.title[:60]} ({self.get_status_display()})"


class MeetingFollowUp(TimeStampedModel):
    """
    Suivi post-réunion (PR-MEET-5).

    Permet de tracker les relances, les relectures du compte-rendu, les
    réponses des participants externes, etc. Un follow-up = un point
    de contact lié à une réunion.
    """

    class Kind(models.TextChoices):
        REMINDER_BEFORE = "reminder_before", "Rappel avant"
        REMINDER_AFTER = "reminder_after", "Relance après"
        MINUTES_SENT = "minutes_sent", "Compte-rendu envoyé"
        ACK = "ack", "Accusé de réception"
        NOTE = "note", "Note libre"

    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE, related_name="follow_ups",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    sent_at = models.DateTimeField(default=timezone.now)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="sent_follow_ups",
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="received_follow_ups",
    )
    target_email = models.EmailField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-sent_at", "-id"]
        indexes = [
            models.Index(fields=["meeting", "kind"]),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.meeting.title}"


class MeetingMinutesVersion(TimeStampedModel):
    """
    Snapshot historique d'un compte-rendu de réunion (PR-MEET-7).
    Chaque édition ou régénération IA produit une nouvelle version.
    Permet rollback et audit.
    """
    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE,
        related_name="minutes_versions",
    )
    recording = models.ForeignKey(
        "MeetingRecording", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="minutes_versions",
    )
    version_number = models.PositiveIntegerField(default=1)
    content_markdown = models.TextField(blank=True)
    saved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="saved_minutes_versions",
    )
    is_current = models.BooleanField(default=False)
    source = models.CharField(
        max_length=20, default="manual",
        help_text="manual | ai_regenerate | ai_initial",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["meeting", "-version_number"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["meeting", "version_number"],
                name="uniq_meeting_minutes_version",
            ),
        ]

    def __str__(self):
        return f"{self.meeting.title} · v{self.version_number}"


class WorkspaceVoicePrint(TimeStampedModel):
    """
    Empreinte vocale persistante d'un utilisateur dans un workspace
    (PR-MEET-5). Permet la diarisation automatique sur les réunions
    suivantes.

    Une voiceprint est créée/mise à jour quand un SpeakerParticipantMapping
    est confirmé : on garde une référence vers le ``DetectedSpeaker``
    représentatif et son ``sample_audio`` pour matcher les futures voix.

    NB : la reconnaissance vocale automatique (matching cosinus sur les
    embeddings) sera l'objet d'une PR ultérieure. Pour l'instant on
    stocke juste les métadonnées + le pointeur vers le dernier sample.
    """

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="voice_prints",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="voice_prints",
    )
    # Dernière voix détectée mappée → ce user dans ce workspace
    last_detected_speaker = models.ForeignKey(
        "DetectedSpeaker", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="voice_prints_anchored",
    )
    # Total cumulé de mappings confirmés (mesure la confiance)
    mappings_count = models.PositiveIntegerField(default=0)
    last_seen_at = models.DateTimeField(default=timezone.now)
    # Optionnel : embedding vocal pour matching auto (futur)
    # On stocke en JSONField pour rester portable (vector DB plus tard)
    embedding = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="uniq_voiceprint_per_user_workspace",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "-last_seen_at"]),
        ]

    def __str__(self):
        return f"VoicePrint {self.user} · {self.workspace}"


class MeetingProjectReview(TimeStampedModel):
    """
    Un point de revue d'un projet lors d'une réunion. Un enregistrement
    par couple (meeting, project). C'est la trace structurée du « tour
    de table projet par projet » qu'on attend en comité.

    Tous les champs sont optionnels — l'utilisateur remplit ce qui est
    pertinent pour le projet à cet instant. Le PDF/Word de compte-rendu
    affichera une section par review.
    """

    class StatusSnapshot(models.TextChoices):
        ON_TRACK = "ON_TRACK", "Sur les rails"
        AT_RISK = "AT_RISK", "À risque"
        BLOCKED = "BLOCKED", "Bloqué"
        AHEAD = "AHEAD", "En avance"
        COMPLETED = "COMPLETED", "Terminé"
        ON_HOLD = "ON_HOLD", "En attente"

    meeting = models.ForeignKey(
        ProjectMeeting, on_delete=models.CASCADE,
        related_name="project_reviews",
    )
    project = models.ForeignKey(
        "Project", on_delete=models.CASCADE,
        related_name="meeting_reviews",
    )
    # Ordre d'affichage dans le compte-rendu (drag-to-reorder côté UI)
    position = models.PositiveIntegerField(default=0)

    # ── Snapshot du projet à la date de la réunion ─────────────────────
    status_snapshot = models.CharField(
        max_length=15, choices=StatusSnapshot.choices,
        default=StatusSnapshot.ON_TRACK,
    )
    progress_pct = models.PositiveSmallIntegerField(
        default=0,
        help_text="Avancement en % à la date de la revue (0-100).",
    )
    presented_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="presented_meeting_reviews",
    )

    # ── Contenu structuré ──────────────────────────────────────────────
    achievements = models.TextField(
        blank=True,
        help_text="Réalisations / avancées depuis la dernière revue.",
    )
    blockers = models.TextField(
        blank=True,
        help_text="Points bloquants / risques identifiés.",
    )
    decisions = models.TextField(
        blank=True,
        help_text="Décisions prises pendant la réunion concernant ce projet.",
    )
    actions_to_take = models.TextField(
        blank=True,
        help_text=(
            "Actions à mener avant la prochaine revue, "
            "format libre ou puces (- action @qui — pour quand)."
        ),
    )
    next_milestone = models.CharField(
        max_length=200, blank=True,
        help_text="Prochain jalon attendu (texte libre).",
    )
    next_milestone_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["meeting", "position", "id"]
        verbose_name = "Revue projet"
        verbose_name_plural = "Revues projet"
        constraints = [
            models.UniqueConstraint(
                fields=["meeting", "project"],
                name="uniq_meeting_project_review",
            ),
        ]
        indexes = [
            models.Index(fields=["meeting", "position"]),
            models.Index(fields=["project", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.meeting.title} · {self.project.name}"


class AIChatSession(TimeStampedModel):
    """
    Session conversationnelle DevFlow AI. Permet de garder l'historique
    multi-tours, le contexte projet/sprint actif, et les statistiques
    d'usage.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_chat_sessions",
    )
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="ai_chat_sessions",
        null=True,
        blank=True,
    )
    project = models.ForeignKey(
        "Project",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ai_chat_sessions",
    )
    title = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Session chat IA"
        verbose_name_plural = "Sessions chat IA"

    def __str__(self):
        return self.title or f"Chat #{self.pk} · {self.user}"


class AIChatMessage(TimeStampedModel):
    class Role(models.TextChoices):
        USER = "USER", "Utilisateur"
        ASSISTANT = "ASSISTANT", "Assistant"
        SYSTEM = "SYSTEM", "Système"

    session = models.ForeignKey(
        AIChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=12, choices=Role.choices)
    content = models.TextField()
    intent = models.CharField(max_length=80, blank=True)
    used_provider = models.CharField(max_length=50, blank=True)
    used_model = models.CharField(max_length=120, blank=True)
    tokens_used = models.PositiveIntegerField(default=0)
    context_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["session", "created_at"])]

    def __str__(self):
        return f"[{self.role}] {self.content[:60]}"


class TaskReminder(TimeStampedModel):
    """
    Trace des rappels envoyés sur une tâche : permet d'éviter le spam,
    de mesurer la réactivité et de produire un historique exploitable.
    """

    class Reason(models.TextChoices):
        OVERDUE = "OVERDUE", "Tâche en retard"
        STALE = "STALE", "Tâche stagnante"
        DUE_SOON = "DUE_SOON", "Échéance proche"
        BLOCKED = "BLOCKED", "Tâche bloquée"

    class Channel(models.TextChoices):
        EMAIL = "EMAIL", "Email"
        IN_APP = "IN_APP", "Notification in-app"
        BOTH = "BOTH", "Email + in-app"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="reminders")
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="task_reminders",
    )
    reason = models.CharField(max_length=20, choices=Reason.choices, default=Reason.STALE)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.BOTH)

    # Snapshot au moment de l'envoi (pour audit même si la tâche change)
    task_status_at_send = models.CharField(max_length=20, blank=True)
    task_due_date_at_send = models.DateField(null=True, blank=True)
    days_overdue = models.IntegerField(default=0)

    # Métriques de suivi
    is_acknowledged = models.BooleanField(default=False)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    triggered_status_change = models.BooleanField(
        default=False,
        help_text="Vrai si l'assignee a mis à jour la tâche après ce rappel.",
    )

    sent_at = models.DateTimeField(default=timezone.now)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ["-sent_at"]
        indexes = [
            models.Index(fields=["task", "-sent_at"]),
            models.Index(fields=["recipient", "-sent_at"]),
        ]
        verbose_name = "Rappel tâche"
        verbose_name_plural = "Rappels tâches"

    def __str__(self):
        return f"Rappel {self.task} → {self.recipient} ({self.get_reason_display()})"


class ProjectAIProposalLog(TimeStampedModel):
    """Journal des actions sur une proposition IA (audit & traçabilité)."""

    class Action(models.TextChoices):
        TRIGGERED = "TRIGGERED", "Déclenchée"
        GENERATED = "GENERATED", "Générée"
        ITEM_EDITED = "ITEM_EDITED", "Item modifié"
        ITEM_VALIDATED = "ITEM_VALIDATED", "Item validé"
        ITEM_REJECTED = "ITEM_REJECTED", "Item rejeté"
        VALIDATED = "VALIDATED", "Proposition validée"
        APPLIED = "APPLIED", "Proposition appliquée"
        REJECTED = "REJECTED", "Proposition rejetée"
        FAILED = "FAILED", "Échec"

    proposal = models.ForeignKey(
        ProjectAIProposal,
        on_delete=models.CASCADE,
        related_name="logs",
    )
    action = models.CharField(max_length=25, choices=Action.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ai_proposal_actions",
    )
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.action}] {self.proposal_id}"



# ══════════════════════════════════════════════════════════════════════════════
# 14. FACTURATION CLIENT
#     Invoice → InvoiceLine → InvoicePayment.
#     Une facture est rattachée à un projet (et donc à un workspace).
#     Elle peut être générée automatiquement depuis :
#       - les ProjectEstimateLine (mode forfait)
#       - les TimesheetEntry × BillingRate (mode régie)
#       - les Milestones (jalons facturables)
# ══════════════════════════════════════════════════════════════════════════════

class InvoiceClient(TimeStampedModel, SoftDeleteModel):
    """
    Client final destinataire des factures. Distinct du Workspace pour
    permettre à un même workspace d'émettre vers plusieurs clients.
    """
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="invoice_clients"
    )
    name = models.CharField(max_length=180)
    legal_name = models.CharField(max_length=200, blank=True)
    tax_id = models.CharField(
        max_length=60, blank=True,
        help_text="N° TVA / NIF / SIRET / autre identifiant fiscal."
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address_line1 = models.CharField(max_length=200, blank=True)
    address_line2 = models.CharField(max_length=200, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=120, blank=True)
    country = models.CharField(max_length=80, blank=True)
    contact_name = models.CharField(max_length=180, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        unique_together = [("workspace", "name")]

    def __str__(self):
        return self.name


class Invoice(TimeStampedModel, SoftDeleteModel):
    """Facture client liée à un projet."""
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ISSUED = "ISSUED", "Émise"
        SENT = "SENT", "Envoyée"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partiellement payée"
        PAID = "PAID", "Payée"
        OVERDUE = "OVERDUE", "En retard"
        CANCELLED = "CANCELLED", "Annulée"
    class BillingMode(models.TextChoices):
        FIXED = "FIXED", "Forfait (Estimate Lines)"
        TIME_AND_MATERIALS = "TIME_AND_MATERIALS", "Régie (Timesheets)"
        MILESTONE = "MILESTONE", "Sur jalon"
        MANUAL = "MANUAL", "Manuel"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="invoices"
    )
    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, related_name="invoices",
        null=True, blank=True,
        help_text=(
            "Projet associé. Facultatif : une facture peut être émise "
            "librement (consulting flat-fee, licence, frais divers...). "
            "La facture reste toujours rattachée à un workspace."
        ),
    )
    client = models.ForeignKey(
        InvoiceClient, on_delete=models.PROTECT,
        related_name="invoices", null=True, blank=True,
    )

    # Identification
    number = models.CharField(
        max_length=40, blank=True,
        help_text="Auto-généré si non renseigné (FAC-AAAA-NNNN)."
    )
    title = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)

    # Dates
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    paid_at = models.DateField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    # Montants (calculés depuis les InvoiceLine au save)
    subtotal_ht = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("18.00"),
        help_text="Taux de TVA en % appliqué globalement (par défaut 18%)."
    )
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=10, default="XOF")

    # Statut & métadonnées
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    billing_mode = models.CharField(
        max_length=25, choices=BillingMode.choices, default=BillingMode.MANUAL
    )

    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="issued_invoices",
    )
    pdf_file = models.FileField(
        upload_to="devflow/invoices/", null=True, blank=True
    )

    class Meta:
        ordering = ["-issue_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "number"],
                name="uniq_invoice_number_per_workspace",
                condition=~Q(number=""),
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "status"]),
            models.Index(fields=["project", "status"]),
            models.Index(fields=["due_date"]),
        ]

    def __str__(self):
        # Project peut être null (facture libre) — on tombe alors sur le
        # client, ou à défaut sur "Hors projet".
        if self.project_id:
            ref = self.project.name
        elif self.client_id:
            ref = self.client.name
        else:
            ref = "Hors projet"
        return f"{self.number or 'Brouillon'} · {ref}"

    # ────────────────────────────────────────────────────────────────────
    # Numérotation
    # ────────────────────────────────────────────────────────────────────
    @classmethod
    def generate_number(cls, workspace):
        """Génère un numéro FAC-AAAA-NNNN unique par workspace + année."""
        year = timezone.localdate().year
        prefix = f"FAC-{year}-"
        last = (
            cls.objects.filter(workspace=workspace, number__startswith=prefix)
            .order_by("-number").first()
        )
        next_seq = 1
        if last and last.number:
            try:
                next_seq = int(last.number.rsplit("-", 1)[-1]) + 1
            except (ValueError, IndexError):
                next_seq = cls.objects.filter(
                    workspace=workspace, number__startswith=prefix
                ).count() + 1
        return f"{prefix}{next_seq:04d}"

    # ────────────────────────────────────────────────────────────────────
    # Calculs
    # ────────────────────────────────────────────────────────────────────
    def recompute_totals(self, save=True):
        from django.db.models import Sum

        lines_total = self.lines.aggregate(s=Sum("total_amount"))["s"] or Decimal("0")
        discount = self.discount_amount or Decimal("0")
        subtotal = (lines_total - discount).quantize(Decimal("0.01"))
        if subtotal < 0:
            subtotal = Decimal("0")

        rate = self.tax_rate or Decimal("0")
        tax = (subtotal * rate / Decimal("100")).quantize(Decimal("0.01"))
        ttc = (subtotal + tax).quantize(Decimal("0.01"))

        paid = self.payments.filter(
            status=InvoicePayment.Status.CONFIRMED
        ).aggregate(s=Sum("amount"))["s"] or Decimal("0")

        self.subtotal_ht = subtotal
        self.tax_amount = tax
        self.total_ttc = ttc
        self.paid_amount = paid

        # Statut auto
        if self.status not in {self.Status.CANCELLED, self.Status.DRAFT}:
            if paid >= ttc and ttc > 0:
                self.status = self.Status.PAID
                if not self.paid_at:
                    self.paid_at = timezone.localdate()
            elif paid > 0:
                self.status = self.Status.PARTIALLY_PAID
            elif self.due_date and self.due_date < timezone.localdate():
                self.status = self.Status.OVERDUE

        if save:
            self.save(update_fields=[
                "subtotal_ht", "tax_amount", "total_ttc",
                "paid_amount", "status", "paid_at", "updated_at",
            ])

    @property
    def remaining_due(self):
        return (self.total_ttc or Decimal("0")) - (self.paid_amount or Decimal("0"))

    def save(self, *args, **kwargs):
        if self.project_id and not self.workspace_id:
            self.workspace = self.project.workspace
        if not self.number and self.workspace_id and self.status != self.Status.DRAFT:
            self.number = self.generate_number(self.workspace)
        if not self.due_date and self.issue_date:
            from datetime import timedelta
            self.due_date = self.issue_date + timedelta(days=30)
        super().save(*args, **kwargs)


class InvoiceLine(TimeStampedModel):
    """Ligne d'une facture."""

    class LineType(models.TextChoices):
        SERVICE = "SERVICE", "Prestation"
        TIME = "TIME", "Régie / Heures"
        EXPENSE = "EXPENSE", "Frais refacturé"
        MILESTONE = "MILESTONE", "Jalon"
        DISCOUNT = "DISCOUNT", "Remise"
        OTHER = "OTHER", "Autre"

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="lines"
    )
    line_type = models.CharField(
        max_length=15, choices=LineType.choices, default=LineType.SERVICE
    )
    label = models.CharField(max_length=240)
    description = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    position = models.PositiveIntegerField(default=0)

    # Liens optionnels vers les sources qui ont engendré la ligne
    estimate_line = models.ForeignKey(
        ProjectEstimateLine, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="invoice_lines",
    )
    milestone = models.ForeignKey(
        "Milestone", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="invoice_lines",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="invoice_lines",
    )

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.label} ({self.total_amount})"

    def save(self, *args, **kwargs):
        qty = self.quantity or Decimal("0")
        price = self.unit_price or Decimal("0")
        self.total_amount = (qty * price).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)


class InvoicePayment(TimeStampedModel):
    """Paiement enregistré sur une facture."""

    class Method(models.TextChoices):
        BANK_TRANSFER = "BANK_TRANSFER", "Virement bancaire"
        CARD = "CARD", "Carte bancaire"
        CASH = "CASH", "Espèces"
        CHECK = "CHECK", "Chèque"
        MOBILE_MONEY = "MOBILE_MONEY", "Mobile Money"
        OTHER = "OTHER", "Autre"

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        CONFIRMED = "CONFIRMED", "Confirmé"
        REFUNDED = "REFUNDED", "Remboursé"
        FAILED = "FAILED", "Échoué"

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="payments"
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    received_at = models.DateField(default=timezone.localdate)
    method = models.CharField(
        max_length=20, choices=Method.choices, default=Method.BANK_TRANSFER
    )
    reference = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.CONFIRMED
    )
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="recorded_payments",
    )

    class Meta:
        ordering = ["-received_at", "-id"]

    def __str__(self):
        return f"{self.amount} · {self.invoice.number} ({self.get_method_display()})"


# ════════════════════════════════════════════════════════════════════════════
# Phase 2 — Multi-modes projet
# ════════════════════════════════════════════════════════════════════════════
# Cinq modèles additifs pour les méthodologies Waterfall / Terrain /
# Immobilier / Administratif + préférences de vue. Aucun impact sur les
# modèles existants : tous nullable et liés en CASCADE / SET_NULL au projet
# parent. Les projets Scrum / Kanban / Agile n'utilisent simplement aucune
# de ces tables.
# ════════════════════════════════════════════════════════════════════════════


class ProjectPhase(TimeStampedModel, SoftDeleteModel):
    """
    Phase d'un projet Waterfall / Cycle V (séquentielle).

    Une phase peut bloquer la suivante via `gate_required=True`. Le %
    d'avancement est calculé par les vues (pas via signal pour rester
    léger). Utilisable en parallèle des sprints sur un projet hybride.
    """

    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifiée"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        REVIEW = "REVIEW", "Revue de gate"
        DONE = "DONE", "Terminée"
        BLOCKED = "BLOCKED", "Bloquée"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="phases",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="phases",
    )
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    position = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLANNED,
        db_index=True,
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    gate_required = models.BooleanField(
        default=False,
        help_text="Si vrai, la phase suivante ne peut démarrer qu'après "
                  "validation de cette phase.",
    )
    progress_percent = models.PositiveSmallIntegerField(default=0)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="owned_phases",
    )

    class Meta:
        ordering = ["project", "position", "id"]
        unique_together = [("project", "name")]
        indexes = [
            models.Index(fields=["project", "position"],
                         name="phase_project_pos_idx"),
        ]

    def clean(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValidationError(
                "La date de début ne peut pas être postérieure à la date de fin."
            )

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} · {self.name}"


class ProjectViewPreference(TimeStampedModel):
    """
    Préférence de vue par utilisateur et par projet.

    Stocke le mode d'affichage choisi (KANBAN, LIST, GANTT, CALENDAR,
    PHASES, MAP) pour qu'un utilisateur retrouve sa vue habituelle.
    Indépendant de Project.methodology (la méthodologie définit ce qui
    est *disponible*, la préférence ce qui est *affiché par défaut*).
    """

    class ViewMode(models.TextChoices):
        KANBAN = "KANBAN", "Kanban"
        LIST = "LIST", "Liste"
        GANTT = "GANTT", "Gantt"
        CALENDAR = "CALENDAR", "Calendrier"
        PHASES = "PHASES", "Phases"
        MAP = "MAP", "Carte"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="project_view_preferences",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE,
        related_name="view_preferences",
    )
    view_mode = models.CharField(
        max_length=20, choices=ViewMode.choices, default=ViewMode.KANBAN,
    )

    class Meta:
        unique_together = [("user", "project")]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.user} · {self.project} → {self.view_mode}"


class FieldReport(TimeStampedModel, SoftDeleteModel):
    """
    Rapport journalier de chantier / terrain.

    Conçu pour les projets `Project.Methodology.FIELD` : photos, météo,
    effectifs, géolocalisation, notes. Un rapport par jour et par projet
    par défaut (pas de contrainte unique pour permettre plusieurs équipes
    sur un même chantier).
    """

    class Weather(models.TextChoices):
        SUNNY = "SUNNY", "Ensoleillé"
        CLOUDY = "CLOUDY", "Nuageux"
        RAINY = "RAINY", "Pluvieux"
        STORMY = "STORMY", "Orageux"
        WINDY = "WINDY", "Venteux"
        OTHER = "OTHER", "Autre"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="field_reports",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="field_reports",
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="field_reports",
    )
    report_date = models.DateField(default=timezone.localdate)
    location_name = models.CharField(max_length=200, blank=True)
    location_lat = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
    )
    location_lng = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
    )
    weather = models.CharField(
        max_length=12, choices=Weather.choices,
        default=Weather.OTHER, blank=True,
    )
    workforce_count = models.PositiveIntegerField(default=0)
    incidents = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-report_date", "-id"]
        indexes = [
            models.Index(fields=["project", "-report_date"],
                         name="field_report_proj_date_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} — {self.report_date}"


class FieldReportPhoto(TimeStampedModel):
    """Photo rattachée à un rapport de chantier."""

    report = models.ForeignKey(
        FieldReport, on_delete=models.CASCADE, related_name="photos",
    )
    image = models.ImageField(upload_to="devflow/field_reports/")
    caption = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="uploaded_field_photos",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Photo · {self.report}"


class RealEstateLot(TimeStampedModel, SoftDeleteModel):
    """
    Lot d'un projet immobilier (`Project.Methodology.REAL_ESTATE`).

    Cas d'usage : promotion immobilière (vente lots), gestion locative
    (suivi occupation), etc. Le statut du lot suit son cycle commercial.
    """

    class LotStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Disponible"
        RESERVED = "RESERVED", "Réservé"
        OPTION = "OPTION", "Sous option"
        SOLD = "SOLD", "Vendu"
        DELIVERED = "DELIVERED", "Livré"
        WITHDRAWN = "WITHDRAWN", "Retiré"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="real_estate_lots",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="real_estate_lots",
    )
    lot_number = models.CharField(max_length=40)
    floor = models.CharField(max_length=40, blank=True)
    surface_m2 = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("0"),
    )
    bedrooms = models.PositiveSmallIntegerField(default=0)
    price = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0"),
    )
    currency = models.CharField(max_length=3, default="XOF")
    status = models.CharField(
        max_length=12, choices=LotStatus.choices,
        default=LotStatus.AVAILABLE, db_index=True,
    )
    buyer_name = models.CharField(max_length=200, blank=True)
    buyer_email = models.EmailField(blank=True)
    buyer_phone = models.CharField(max_length=40, blank=True)
    reserved_at = models.DateField(null=True, blank=True)
    sold_at = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["project", "lot_number"]
        unique_together = [("project", "lot_number")]
        indexes = [
            models.Index(fields=["project", "status"],
                         name="lot_proj_status_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} · Lot {self.lot_number}"


class AdminCase(TimeStampedModel, SoftDeleteModel):
    """
    Dossier administratif (`Project.Methodology.ADMINISTRATIVE`).

    Cas d'usage : instruction de dossier (permis, licence, demande),
    workflow administratif avec deadline et SLA. Le `requested_at` et
    `sla_days` permettent de calculer la date limite côté vue.
    """

    class CaseStatus(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        SUBMITTED = "SUBMITTED", "Déposé"
        UNDER_REVIEW = "UNDER_REVIEW", "Instruction"
        AWAITING_INFO = "AWAITING_INFO", "Informations attendues"
        APPROVED = "APPROVED", "Validé"
        REJECTED = "REJECTED", "Rejeté"
        CLOSED = "CLOSED", "Clôturé"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="admin_cases",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="admin_cases",
    )
    reference = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    applicant = models.CharField(max_length=200, blank=True)
    document_type = models.CharField(
        max_length=120, blank=True,
        help_text="Ex: permis de construire, licence d'exploitation, …",
    )
    status = models.CharField(
        max_length=20, choices=CaseStatus.choices,
        default=CaseStatus.DRAFT, db_index=True,
    )
    requested_at = models.DateField(null=True, blank=True)
    sla_days = models.PositiveIntegerField(
        default=0,
        help_text="Délai de traitement réglementaire en jours (0 = pas de SLA).",
    )
    deadline = models.DateField(null=True, blank=True)
    decided_at = models.DateField(null=True, blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="assigned_admin_cases",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-requested_at", "-id"]
        unique_together = [("project", "reference")]
        indexes = [
            models.Index(fields=["project", "status"],
                         name="case_proj_status_idx"),
            models.Index(fields=["deadline"], name="case_deadline_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        # Auto-calcul deadline si requested_at + sla_days et pas de deadline manuelle
        if (self.requested_at and self.sla_days and not self.deadline):
            from datetime import timedelta
            self.deadline = self.requested_at + timedelta(days=int(self.sla_days))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} · {self.title}"


# ════════════════════════════════════════════════════════════════════════════
# PR1-METHODO — Moteur de gestion multi-méthodologies (data-driven)
# ════════════════════════════════════════════════════════════════════════════
# Permet à DevFlow de gérer simultanément Scrum, Kanban, Waterfall, Prince2,
# PMBOK, SAFe, DevOps, Lean, Hybride et toute méthodologie personnalisée.
#
# Modèles introduits :
#   * Methodology         — la méthodologie (système ou custom par workspace)
#   * MethodologyStatus   — un statut de tâche/livrable
#   * MethodologyRole     — un rôle métier (PO, SM, PM, Sponsor, ...)
#   * MethodologyCeremony — une cérémonie type (Sprint Planning, Daily, ...)
#   * MethodologyKPI      — un indicateur affiché au dashboard
#   * MethodologyArtifact — un document type généré par l'IA (User Story, WBS...)
#
# Coexistence avec l'existant : on garde ``Project.methodology`` (TextChoices)
# pour rétro-compatibilité. Une migration data (PR3) mappera les codes
# existants ("SCRUM", "KANBAN", ...) vers des objets Methodology seedés.
class Methodology(TimeStampedModel):
    """
    Définit une méthodologie de gestion de projet (Scrum, Kanban, ...).

    Une méthodologie est soit :
      - SYSTÈME (workspace=None, is_system=True) — fournie par DevFlow,
        non modifiable par les workspaces ;
      - CUSTOM (workspace=X, is_system=False) — créée par un admin pour
        son workspace, librement modifiable.

    Le champ ``code`` est unique pour permettre le mapping avec
    ``Project.methodology`` (CharField) existant.
    """

    class Family(models.TextChoices):
        AGILE = "agile", "Agile / Itératif"
        SEQUENTIAL = "sequential", "Séquentiel / Linéaire"
        HYBRID = "hybrid", "Hybride"
        LEAN = "lean", "Lean / Flow-based"
        FORMAL = "formal", "Formel / Gouvernance"
        CUSTOM = "custom", "Personnalisé"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE,
        null=True, blank=True,
        related_name="methodologies",
        help_text="NULL = méthodologie système (visible par tous les workspaces).",
    )
    code = models.SlugField(
        max_length=50, unique=True,
        help_text="Identifiant stable (ex : 'scrum', 'kanban', 'waterfall').",
    )
    name = models.CharField(max_length=100)
    family = models.CharField(
        max_length=20, choices=Family.choices, default=Family.AGILE,
        db_index=True,
    )
    description = models.TextField(blank=True)
    icon = models.CharField(
        max_length=50, blank=True,
        help_text="Classe FontAwesome ou nom court (ex : 'fa-flag-checkered').",
    )
    accent_color = models.CharField(
        max_length=7, blank=True,
        help_text="Couleur hex pour la pastille (#1d4ed8...).",
    )
    is_system = models.BooleanField(
        default=False,
        help_text="True = fournie par DevFlow, non modifiable.",
    )
    is_active = models.BooleanField(default=True)
    config = models.JSONField(
        default=dict, blank=True,
        help_text=(
            "Bag de settings : { 'has_sprints': true, 'has_phases': false, "
            "'has_wip_limits': true, 'requires_estimation': true, ... }"
        ),
    )

    class Meta:
        ordering = ["family", "name"]
        verbose_name = "Méthodologie"
        verbose_name_plural = "Méthodologies"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                name="uniq_methodology_per_workspace_name",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "is_active"]),
            models.Index(fields=["family", "is_active"]),
        ]

    def __str__(self):
        scope = "Système" if self.is_system else (self.workspace.name if self.workspace else "Global")
        return f"{self.name} ({scope})"


class MethodologyStatus(TimeStampedModel):
    """
    Un statut applicable aux Task/BacklogItem dans une méthodologie donnée.

    Chaque statut est rattaché à une ``category`` standardisée (todo/wip/done)
    pour que les KPIs et burndowns puissent agréger correctement quelle que
    soit la méthodologie.
    """

    class Category(models.TextChoices):
        TODO = "todo", "À faire"
        WIP = "wip", "En cours"
        REVIEW = "review", "Revue"
        DONE = "done", "Terminé"
        BLOCKED = "blocked", "Bloqué"
        CANCELLED = "cancelled", "Annulé"

    methodology = models.ForeignKey(
        Methodology, on_delete=models.CASCADE, related_name="statuses",
    )
    code = models.SlugField(
        max_length=50,
        help_text="Identifiant local à la méthodologie (ex : 'in_review').",
    )
    name = models.CharField(max_length=80)
    category = models.CharField(
        max_length=20, choices=Category.choices, db_index=True,
    )
    color = models.CharField(
        max_length=7, blank=True,
        help_text="#hex pour le badge dans l'UI.",
    )
    position = models.PositiveIntegerField(default=0, db_index=True)
    is_initial = models.BooleanField(
        default=False,
        help_text="True = statut par défaut à la création d'un objet.",
    )
    is_final = models.BooleanField(
        default=False,
        help_text="True = statut terminal (compte pour 'completed').",
    )
    wip_limit = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Limite WIP (Kanban). Null = pas de limite.",
    )

    class Meta:
        ordering = ["methodology", "position", "name"]
        verbose_name = "Statut méthodologie"
        verbose_name_plural = "Statuts méthodologie"
        constraints = [
            models.UniqueConstraint(
                fields=["methodology", "code"],
                name="uniq_status_per_methodology",
            ),
        ]
        indexes = [
            models.Index(fields=["methodology", "position"]),
            models.Index(fields=["methodology", "category"]),
        ]

    def __str__(self):
        return f"{self.methodology.code}.{self.code}"


class MethodologyRole(TimeStampedModel):
    """
    Un rôle métier dans une méthodologie (Product Owner, Scrum Master,
    Project Manager, Sponsor, Quality Assurance, ...).

    Distinct du RBAC : un rôle méthodologie est un poste fonctionnel
    attribué à un User dans le contexte d'un projet. Les permissions
    techniques restent gérées par le RBAC central (PR23).
    """

    methodology = models.ForeignKey(
        Methodology, on_delete=models.CASCADE, related_name="roles",
    )
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    is_required = models.BooleanField(
        default=False,
        help_text="True = le projet ne peut pas démarrer sans ce rôle pourvu.",
    )
    max_holders = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Nombre maximum de titulaires (Scrum Master = 1, Dev = N).",
    )
    suggested_rbac_role = models.CharField(
        max_length=50, blank=True,
        help_text="Rôle RBAC suggéré (ex : 'project_manager').",
    )

    class Meta:
        ordering = ["methodology", "name"]
        verbose_name = "Rôle méthodologie"
        verbose_name_plural = "Rôles méthodologie"
        constraints = [
            models.UniqueConstraint(
                fields=["methodology", "code"],
                name="uniq_role_per_methodology",
            ),
        ]

    def __str__(self):
        return f"{self.methodology.code}.{self.code}"


class MethodologyCeremony(TimeStampedModel):
    """
    Une cérémonie / réunion type d'une méthodologie.

    Sert de template pour créer rapidement des `MeetingSeries` adaptées
    (Sprint Planning, Daily Standup, Sprint Review, Sprint Retrospective,
    Sprint Demo, Backlog Refinement, COPIL, Steering Committee...).
    """

    class Cadence(models.TextChoices):
        ONCE = "once", "Unique (au démarrage)"
        DAILY = "daily", "Quotidienne"
        WEEKLY = "weekly", "Hebdomadaire"
        BIWEEKLY = "biweekly", "Bi-hebdo"
        MONTHLY = "monthly", "Mensuelle"
        PER_SPRINT = "per_sprint", "Par sprint"
        PER_PHASE = "per_phase", "Par phase"
        PER_MILESTONE = "per_milestone", "Par jalon"
        ON_DEMAND = "on_demand", "À la demande"

    methodology = models.ForeignKey(
        Methodology, on_delete=models.CASCADE, related_name="ceremonies",
    )
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    cadence = models.CharField(
        max_length=20, choices=Cadence.choices, default=Cadence.PER_SPRINT,
    )
    default_duration_min = models.PositiveIntegerField(
        default=30,
        help_text="Durée standard en minutes.",
    )
    template_agenda = models.TextField(
        blank=True,
        help_text="Ordre du jour template (markdown).",
    )
    required_role_codes = models.JSONField(
        default=list, blank=True,
        help_text="Rôles obligatoirement présents (ex : ['scrum_master', 'po']).",
    )
    position = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["methodology", "position", "name"]
        verbose_name = "Cérémonie méthodologie"
        verbose_name_plural = "Cérémonies méthodologie"
        constraints = [
            models.UniqueConstraint(
                fields=["methodology", "code"],
                name="uniq_ceremony_per_methodology",
            ),
        ]

    def __str__(self):
        return f"{self.methodology.code}.{self.code}"


class MethodologyKPI(TimeStampedModel):
    """
    Un indicateur clé associé à une méthodologie, affiché sur le dashboard
    projet via une stratégie de calcul (``compute_strategy``).

    Le ``compute_strategy`` est un identifiant qui pointe vers une fonction
    dans le registre ``project.services.methodology.kpis``. Cela permet
    d'ajouter de nouveaux KPIs sans modifier le modèle.
    """

    class ChartType(models.TextChoices):
        NUMBER = "number", "Nombre simple"
        GAUGE = "gauge", "Jauge"
        BAR = "bar", "Bar chart"
        LINE = "line", "Line chart"
        STACKED_BAR = "stacked_bar", "Bar empilé"
        PIE = "pie", "Pie chart"
        BURNDOWN = "burndown", "Burndown"
        BURNUP = "burnup", "Burnup"
        CUMULATIVE_FLOW = "cumulative_flow", "Cumulative Flow Diagram"
        GANTT = "gantt", "Gantt"
        SPARKLINE = "sparkline", "Sparkline"

    methodology = models.ForeignKey(
        Methodology, on_delete=models.CASCADE, related_name="kpis",
    )
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    unit = models.CharField(
        max_length=20, blank=True,
        help_text="Ex : 'story_points', 'days', '%', 'tickets'.",
    )
    chart_type = models.CharField(
        max_length=20, choices=ChartType.choices, default=ChartType.NUMBER,
    )
    compute_strategy = models.CharField(
        max_length=80,
        help_text="Identifiant de la stratégie de calcul (ex : 'velocity').",
    )
    target_value = models.FloatField(null=True, blank=True)
    is_pinned = models.BooleanField(
        default=False,
        help_text="True = KPI affiché en gros / en haut du dashboard.",
    )
    position = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["methodology", "-is_pinned", "position"]
        verbose_name = "KPI méthodologie"
        verbose_name_plural = "KPIs méthodologie"
        constraints = [
            models.UniqueConstraint(
                fields=["methodology", "code"],
                name="uniq_kpi_per_methodology",
            ),
        ]

    def __str__(self):
        return f"{self.methodology.code}.{self.code}"


class MethodologyWorkflow(TimeStampedModel):
    """
    Un workflow nommé regroupant un ensemble de transitions autorisées
    entre statuts pour une catégorie d'objet (Task, Story, Epic,
    Deliverable, ...) dans une méthodologie donnée.

    Un projet peut référencer un workflow via son ``Methodology`` —
    plusieurs workflows peuvent coexister (ex : un workflow simple
    pour les tâches dev, un workflow strict pour les livrables QA).
    """

    class AppliesTo(models.TextChoices):
        TASK = "task", "Tâche"
        STORY = "story", "User Story"
        EPIC = "epic", "Epic"
        FEATURE = "feature", "Feature"
        BUG = "bug", "Bug"
        DELIVERABLE = "deliverable", "Livrable"
        PHASE = "phase", "Phase"
        MILESTONE = "milestone", "Jalon"
        RISK = "risk", "Risque"
        ANY = "any", "Tout objet"

    methodology = models.ForeignKey(
        Methodology, on_delete=models.CASCADE, related_name="workflows",
    )
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    applies_to = models.CharField(
        max_length=20, choices=AppliesTo.choices, default=AppliesTo.TASK,
        db_index=True,
    )
    is_default = models.BooleanField(
        default=False,
        help_text="Workflow par défaut pour cette catégorie d'objet.",
    )

    class Meta:
        ordering = ["methodology", "applies_to", "name"]
        verbose_name = "Workflow méthodologie"
        verbose_name_plural = "Workflows méthodologie"
        constraints = [
            models.UniqueConstraint(
                fields=["methodology", "code"],
                name="uniq_workflow_per_methodology",
            ),
        ]
        indexes = [
            models.Index(fields=["methodology", "applies_to"]),
        ]

    def __str__(self):
        return f"{self.methodology.code}.{self.code}"


class WorkflowTransition(TimeStampedModel):
    """
    Une transition autorisée entre deux ``MethodologyStatus`` dans un
    workflow donné.

    Peut être :
      - Manuelle (un utilisateur la déclenche)
      - Auto-trigger : déclenchée par un événement système
        (ex : ``on_pr_merged``, ``on_all_subtasks_done``, ``on_review_approved``)

    Validation : ``WorkflowEngine.can_transition(task, target, user)``
    vérifie que :
      1. La transition est définie dans le workflow
      2. ``user`` possède au moins un des ``required_role_codes``
      3. Les conditions ``conditions_json`` sont remplies
    """

    class AutoTrigger(models.TextChoices):
        NONE = "none", "—"
        PR_MERGED = "on_pr_merged", "PR mergée"
        PR_OPENED = "on_pr_opened", "PR ouverte"
        ALL_SUBTASKS_DONE = "on_all_subtasks_done", "Toutes sous-tâches DONE"
        REVIEW_APPROVED = "on_review_approved", "Revue approuvée"
        DEADLINE_PASSED = "on_deadline_passed", "Échéance dépassée"
        BLOCKED_RESOLVED = "on_blocked_resolved", "Bloqueur résolu"
        BUDGET_EXCEEDED = "on_budget_exceeded", "Budget dépassé"

    workflow = models.ForeignKey(
        MethodologyWorkflow, on_delete=models.CASCADE,
        related_name="transitions",
    )
    from_status = models.ForeignKey(
        MethodologyStatus, on_delete=models.CASCADE,
        related_name="outgoing_transitions",
    )
    to_status = models.ForeignKey(
        MethodologyStatus, on_delete=models.CASCADE,
        related_name="incoming_transitions",
    )
    label = models.CharField(
        max_length=80, blank=True,
        help_text="Libellé du bouton (ex : 'Démarrer', 'Soumettre à revue').",
    )
    required_role_codes = models.JSONField(
        default=list, blank=True,
        help_text="Liste de codes de MethodologyRole autorisés (ex : ['po', 'sm']). Vide = tout user du projet.",
    )
    requires_comment = models.BooleanField(
        default=False,
        help_text="True = l'utilisateur doit saisir un commentaire pour transitionner.",
    )
    auto_trigger = models.CharField(
        max_length=30, choices=AutoTrigger.choices, default=AutoTrigger.NONE,
        db_index=True,
    )
    conditions_json = models.JSONField(
        default=dict, blank=True,
        help_text=(
            "Conditions structurées vérifiées au runtime "
            "(ex : {'min_estimate': 1, 'requires_assignee': true})."
        ),
    )

    class Meta:
        ordering = ["workflow", "from_status", "to_status"]
        verbose_name = "Transition workflow"
        verbose_name_plural = "Transitions workflow"
        constraints = [
            models.UniqueConstraint(
                fields=["workflow", "from_status", "to_status"],
                name="uniq_transition_per_workflow",
            ),
        ]
        indexes = [
            models.Index(fields=["workflow", "auto_trigger"]),
        ]

    def __str__(self):
        return f"{self.from_status} → {self.to_status}"


class AIActionLog(TimeStampedModel):
    """
    Trace d'une action exécutée par le copilote IA pour le compte d'un user
    (PR16-METHODO).

    Permet l'audit, le debug et l'undo. Chaque tool-call est loggé
    AVANT exécution (avec status=PENDING) puis update avec le résultat.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "En cours"
        SUCCESS = "SUCCESS", "Succès"
        FAILED = "FAILED", "Échec"
        DENIED = "DENIED", "Refusé (permissions)"
        UNDONE = "UNDONE", "Annulé par user"

    workspace = models.ForeignKey(
        "Workspace", on_delete=models.CASCADE, related_name="ai_action_logs",
    )
    project = models.ForeignKey(
        "Project", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="ai_action_logs",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="ai_actions",
    )
    tool_name = models.CharField(max_length=80, db_index=True)
    arguments = models.JSONField(default=dict, blank=True)
    user_message = models.TextField(
        blank=True,
        help_text="Le message original du user qui a déclenché ce call.",
    )
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.PENDING,
        db_index=True,
    )
    result = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    affected_object_type = models.CharField(max_length=50, blank=True)
    affected_object_id = models.PositiveBigIntegerField(null=True, blank=True)
    is_reversible = models.BooleanField(default=False)
    undone_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Action IA (audit)"
        verbose_name_plural = "Actions IA (audit)"
        indexes = [
            models.Index(fields=["workspace", "-created_at"]),
            models.Index(fields=["project", "-created_at"]),
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["tool_name", "status"]),
        ]

    def __str__(self):
        return f"{self.tool_name}({self.status}) by {self.user}"


class ProjectTemplate(TimeStampedModel):
    """
    Template de projet sectoriel (PR14-METHODO).

    Contient une structure type (phases, tâches, jalons, risques) à appliquer
    automatiquement à la création d'un projet. Rattaché à une méthodologie
    par défaut, sectorisé pour faciliter la sélection.
    """

    class Sector(models.TextChoices):
        IT = "it", "Informatique / Tech"
        CONSTRUCTION = "construction", "Construction / BTP"
        INDUSTRY = "industry", "Industrie / Production"
        HEALTH = "health", "Santé / Recherche"
        FINANCE = "finance", "Finance / Banque"
        ADMINISTRATION = "administration", "Administration / Public"
        EDUCATION = "education", "Éducation / Formation"
        MARKETING = "marketing", "Marketing / Communication"
        OTHER = "other", "Autre"

    name = models.CharField(max_length=120)
    sector = models.CharField(
        max_length=20, choices=Sector.choices, db_index=True,
    )
    sub_sector = models.CharField(
        max_length=80, blank=True,
        help_text="Ex : 'ERP', 'Mobile App', 'Bâtiment', 'Hôpital'.",
    )
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=50, blank=True)
    methodology = models.ForeignKey(
        "Methodology", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="templates",
        help_text="Méthodologie par défaut appliquée à partir de ce template.",
    )
    estimated_duration_days = models.PositiveIntegerField(
        default=90,
        help_text="Durée typique en jours pour un projet de ce template.",
    )
    estimated_budget = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
    )
    default_phases = models.JSONField(
        default=list, blank=True,
        help_text="[{'name': 'Étude', 'duration_days': 15, 'description': '...'}]",
    )
    default_milestones = models.JSONField(
        default=list, blank=True,
        help_text="[{'name': 'Validation cadrage', 'offset_days': 15}]",
    )
    default_risks = models.JSONField(
        default=list, blank=True,
        help_text="[{'title': '...', 'category': '...', 'probability': 3, 'impact': 4}]",
    )
    default_tasks = models.JSONField(
        default=list, blank=True,
        help_text="[{'title': '...', 'phase': '...', 'duration_days': 5}]",
    )
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    usage_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sector", "name"]
        verbose_name = "Template projet"
        verbose_name_plural = "Templates projet"
        indexes = [
            models.Index(fields=["sector", "is_active"]),
            models.Index(fields=["methodology", "is_active"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_sector_display()})"


class ProjectArtifact(TimeStampedModel):
    """
    Un artefact généré pour un projet (PR13-METHODO).

    Conserve l'historique : chaque génération crée une nouvelle version
    (``version`` incrémenté). On peut retrouver l'évolution d'un même
    artifact_code sur un projet.
    """

    project = models.ForeignKey(
        "Project", on_delete=models.CASCADE, related_name="artifacts",
    )
    methodology_artifact = models.ForeignKey(
        "MethodologyArtifact", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="instances",
    )
    artifact_code = models.SlugField(max_length=50, db_index=True)
    title = models.CharField(max_length=120)
    content = models.TextField(blank=True)
    template_kind = models.CharField(max_length=20, default="markdown")
    version = models.PositiveIntegerField(default=1)
    ai_provider = models.CharField(max_length=40, blank=True)
    ai_prompt_used = models.TextField(blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="artifacts_generated",
    )
    is_current = models.BooleanField(
        default=True,
        help_text="True = version courante affichée. False = historique.",
    )
    file = models.FileField(
        upload_to="devflow/artifacts/", null=True, blank=True,
        help_text="Pour les artefacts binaires (docx, pdf, csv).",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Artefact projet"
        verbose_name_plural = "Artefacts projet"
        indexes = [
            models.Index(fields=["project", "artifact_code"]),
            models.Index(fields=["project", "is_current"]),
        ]

    def __str__(self):
        return f"{self.project.name} · {self.title} v{self.version}"


class MethodologyAIProfile(TimeStampedModel):
    """
    Profil IA spécialisé pour une méthodologie (PR9-METHODO).

    Contient le persona, le system prompt et les capacités. Quand un user
    discute avec le copilote sur un projet, le ``MethodologyAIService``
    injecte automatiquement ce prompt avant son message pour que l'IA
    adopte la bonne personnalité (Scrum Master virtuel, Kanban Coach,
    PM Waterfall, etc.).
    """

    methodology = models.OneToOneField(
        "Methodology", on_delete=models.CASCADE, related_name="ai_profile",
    )
    persona = models.CharField(
        max_length=200,
        help_text="Une phrase pour décrire la personnalité (ex : 'Scrum Master virtuel agile et bienveillant').",
    )
    system_prompt = models.TextField(
        help_text="Prompt système complet (instructions, format, ton).",
    )
    capabilities = models.JSONField(
        default=list, blank=True,
        help_text="Liste de capacités/tools déclarées (ex : ['create_backlog', 'estimate_stories']).",
    )
    tone = models.CharField(
        max_length=30, blank=True,
        help_text="Ton recommandé (ex : 'directive', 'coach', 'analytical').",
    )
    examples = models.JSONField(
        default=list, blank=True,
        help_text="Few-shot examples : [{'user': '...', 'assistant': '...'}].",
    )

    class Meta:
        verbose_name = "Profil IA méthodologie"
        verbose_name_plural = "Profils IA méthodologie"

    def __str__(self):
        return f"AI Profile · {self.methodology.code}"


class MethodologyArtifact(TimeStampedModel):
    """
    Un document type qu'on peut générer pour un projet de cette méthodologie
    (User Story, Epic, WBS, Risk Register, Business Case, Project Charter, ...).

    Le champ ``ai_prompt_key`` pointe vers une entrée de ``AIPromptTemplate``
    (PR21) qui contient le prompt système et les variables attendues.
    """

    class TemplateKind(models.TextChoices):
        MARKDOWN = "markdown", "Markdown"
        DOCX = "docx", "Word (.docx)"
        PDF = "pdf", "PDF"
        JSON = "json", "JSON structuré"
        CSV = "csv", "CSV"

    methodology = models.ForeignKey(
        Methodology, on_delete=models.CASCADE, related_name="artifacts",
    )
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    template_kind = models.CharField(
        max_length=20, choices=TemplateKind.choices,
        default=TemplateKind.MARKDOWN,
    )
    ai_prompt_key = models.CharField(
        max_length=80,
        help_text="Clé du AIPromptTemplate à utiliser pour générer ce doc.",
    )
    is_recommended = models.BooleanField(
        default=False,
        help_text="True = artefact mis en avant dans l'UI projet.",
    )
    position = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["methodology", "-is_recommended", "position"]
        verbose_name = "Artefact méthodologie"
        verbose_name_plural = "Artefacts méthodologie"
        constraints = [
            models.UniqueConstraint(
                fields=["methodology", "code"],
                name="uniq_artifact_per_methodology",
            ),
        ]

    def __str__(self):
        return f"{self.methodology.code}.{self.code}"


# ════════════════════════════════════════════════════════════════════════════
# Phase 3 — Budget V2
# ════════════════════════════════════════════════════════════════════════════
# Snapshots de budget (baseline & forecast) + persistance des runs IA pour
# mesurer la précision dans le temps. Tous nouveaux modèles additifs,
# scopés workspace.
# ════════════════════════════════════════════════════════════════════════════


class ProjectBudgetSnapshot(TimeStampedModel):
    """
    Snapshot d'un budget projet à un instant T.

    Cas d'usage :
      * Baseline V1 (à la validation initiale du budget)
      * Forecast à date (suivi mensuel / trimestriel)
      * Avant-après réorganisation projet

    Le payload est un dump JSON du résultat de
    ``ProjectBudgetService.build_budget_overview(project)`` figé au moment
    du snapshot. Permet de comparer côte-à-côte deux versions du budget.
    """

    class SnapshotKind(models.TextChoices):
        BASELINE = "BASELINE", "Baseline (référence)"
        FORECAST = "FORECAST", "Forecast (projection)"
        MANUAL = "MANUAL", "Snapshot manuel"
        AUTO = "AUTO", "Snapshot automatique"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="budget_snapshots",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="budget_snapshots",
    )
    label = models.CharField(max_length=120)
    kind = models.CharField(
        max_length=20, choices=SnapshotKind.choices,
        default=SnapshotKind.MANUAL, db_index=True,
    )
    snapshot_date = models.DateField(default=timezone.localdate)
    payload = models.JSONField(default=dict)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="created_budget_snapshots",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-snapshot_date", "-id"]
        indexes = [
            models.Index(fields=["project", "-snapshot_date"],
                         name="snap_proj_date_idx"),
            models.Index(fields=["project", "kind"],
                         name="snap_proj_kind_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} · {self.label} ({self.snapshot_date})"


class ProjectBudgetForecastRun(TimeStampedModel):
    """
    Persistance d'un run IA de ``BudgetForecastService.forecast()``.

    Sert deux objectifs :
      1. Audit (qui a déclenché ce forecast, avec quel provider, combien
         de tokens consommés).
      2. Mesure de précision dans le temps : à T+30 jours, on compare
         ``forecast_at_completion`` au coût réel observé. Indispensable
         pour calibrer la confiance dans les prédictions IA.
    """

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE,
        related_name="budget_forecast_runs",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE,
        related_name="budget_forecast_runs",
    )
    horizon_end = models.DateField()
    base_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    optimistic_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    pessimistic_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    expected_margin = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    expected_margin_percent = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0"))
    overrun_risk_percent = models.PositiveSmallIntegerField(default=0)
    confidence = models.CharField(max_length=10, default="medium",
                                   help_text="low / medium / high")
    used_provider = models.CharField(max_length=30, default="heuristic")
    used_model = models.CharField(max_length=80, blank=True)
    tokens_used = models.PositiveIntegerField(default=0)
    ai_summary = models.TextField(blank=True)
    payload = models.JSONField(default=dict)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="triggered_forecast_runs",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["project", "-created_at"],
                         name="forecast_proj_date_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.name} · Forecast {self.created_at:%Y-%m-%d}"


# ════════════════════════════════════════════════════════════════════════════
# Phase 4 — IA V2 (PR18-19-20)
# ════════════════════════════════════════════════════════════════════════════
# Deux modèles additifs :
#   * AIUsageQuota : limite mensuelle de tokens par workspace
#   * AIPromptTemplate : bibliothèque de prompts éditable par workspace
# ════════════════════════════════════════════════════════════════════════════


class AIUsageQuota(TimeStampedModel):
    """
    Quota mensuel de consommation IA par workspace.

    Vérifié AVANT chaque appel provider via ``AIQuotaService.check_and_consume``.
    Réinitialisé automatiquement quand on franchit ``period_start + 1 mois``.
    """

    workspace = models.OneToOneField(
        Workspace, on_delete=models.CASCADE, related_name="ai_quota",
    )
    monthly_token_limit = models.PositiveIntegerField(
        default=1_000_000,
        help_text="Quota mensuel de tokens (0 = illimité).",
    )
    monthly_tokens_used = models.PositiveIntegerField(default=0)
    period_start = models.DateField(
        default=timezone.localdate,
        help_text="Début du cycle mensuel courant.",
    )
    last_call_at = models.DateTimeField(null=True, blank=True)
    over_limit_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]

    @property
    def is_unlimited(self) -> bool:
        return self.monthly_token_limit == 0

    @property
    def remaining_tokens(self) -> int:
        if self.is_unlimited:
            return 10**9  # symbole illimité
        return max(self.monthly_token_limit - self.monthly_tokens_used, 0)

    @property
    def usage_percent(self) -> int:
        if self.is_unlimited or self.monthly_token_limit <= 0:
            return 0
        return min(int(self.monthly_tokens_used * 100 / self.monthly_token_limit), 999)

    def __str__(self):
        return f"AIQuota[{self.workspace.name}] {self.monthly_tokens_used}/{self.monthly_token_limit}"


class AIPromptTemplate(TimeStampedModel, SoftDeleteModel):
    """
    Bibliothèque de prompts éditables par workspace.

    Les services IA (Genesis, Forecast, Risk, Summary…) appellent
    ``AIPromptLibrary.get_prompt(intent, workspace, default=...)`` pour
    récupérer le prompt à utiliser. Si aucun template workspace n'est défini
    pour cet intent, le default codé en dur dans le service est utilisé
    (rétro-compatible avec l'existant Phase 0-3).
    """

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="ai_prompts",
    )
    name = models.CharField(max_length=120)
    intent = models.CharField(
        max_length=60,
        help_text="Clé d'usage : project_summary, project_recommendations, "
                  "budget_forecast, risk_analysis, project_genesis…",
    )
    template = models.TextField(
        help_text="Prompt complet. Variables Jinja-like : {project_name}, "
                  "{description}, {team}, etc. — interpolées côté service.",
    )
    is_default = models.BooleanField(
        default=False,
        help_text="Si vrai, ce template est utilisé en premier pour cet intent.",
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="created_ai_prompts",
    )

    class Meta:
        ordering = ["workspace", "intent", "name"]
        unique_together = [("workspace", "intent", "name")]
        indexes = [
            models.Index(fields=["workspace", "intent", "is_default"],
                         name="prompt_ws_intent_idx"),
        ]

    def __str__(self):
        return f"{self.workspace.name} · {self.intent} · {self.name}"


# ════════════════════════════════════════════════════════════════════════════
# Phase 5 — Notifications intelligentes (PR21)
# ════════════════════════════════════════════════════════════════════════════
# Modèle de préférences notifications + digests pour réduire le spam et
# permettre à chaque user de choisir comment / quand être notifié.
# ════════════════════════════════════════════════════════════════════════════


class NotificationPreference(TimeStampedModel):
    """
    Préférences notifications par utilisateur (1-1).

    Chaque user peut choisir :
      * sur quels canaux il reçoit chaque notification (in-app, email, digest)
      * à quelle fréquence (immédiat, horaire regroupé, quotidien digest)
      * pendant quelles heures NE PAS recevoir d'email (silence nocturne)

    Auto-seedé à la première lecture via NotificationPreferenceService.
    """

    class NotifyFrequency(models.TextChoices):
        IMMEDIATE = "IMMEDIATE", "Immédiat"
        HOURLY = "HOURLY", "Toutes les heures (regroupé)"
        DAILY = "DAILY", "Quotidien (digest)"
        DISABLED = "DISABLED", "Désactivées"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
    )
    channel_in_app = models.BooleanField(default=True)
    channel_email = models.BooleanField(default=True)
    channel_digest = models.BooleanField(
        default=True,
        help_text="Recevoir un digest récap (cumul des notifs sur la période).",
    )
    notify_frequency = models.CharField(
        max_length=12,
        choices=NotifyFrequency.choices,
        default=NotifyFrequency.IMMEDIATE,
    )
    # Heures de calme (timezone Africa/Abidjan par défaut côté CELERY_TIMEZONE) :
    # quiet_hours_start=22, quiet_hours_end=7 → silence 22h-7h.
    # Si start == end → pas de silence (mode 24/7).
    quiet_hours_start = models.PositiveSmallIntegerField(
        default=22,
        help_text="Heure de début du silence (0-23). Aucun email envoyé.",
    )
    quiet_hours_end = models.PositiveSmallIntegerField(
        default=7,
        help_text="Heure de fin du silence (0-23).",
    )
    # Liste des notification_type qui forcent un envoi immédiat même en
    # mode HOURLY/DAILY/quiet hours (urgences). JSON pour rester souple.
    priority_types = models.JSONField(
        default=list, blank=True,
        help_text='Notification types qui bypassent le digest. Ex: ["RISK"].',
    )

    class Meta:
        ordering = ["-updated_at"]

    def is_quiet_hour(self, now=None) -> bool:
        """Retourne True si l'heure courante est dans la plage de silence."""
        from datetime import datetime as _dt
        now = now or timezone.localtime()
        if isinstance(now, _dt):
            hour = now.hour
        else:
            hour = int(now)
        if self.quiet_hours_start == self.quiet_hours_end:
            return False
        if self.quiet_hours_start < self.quiet_hours_end:
            # ex: 1-7 → silence si 1 <= h < 7
            return self.quiet_hours_start <= hour < self.quiet_hours_end
        # ex: 22-7 → silence si h >= 22 OU h < 7 (déborde minuit)
        return hour >= self.quiet_hours_start or hour < self.quiet_hours_end

    def __str__(self):
        return f"NotifPrefs[{self.user}] {self.notify_frequency}"


class NotificationDigest(TimeStampedModel):
    """
    Digest envoyé périodiquement à un user (regroupe N notifications).

    Conserve l'historique pour audit + permet de re-télécharger un digest.
    """

    class Frequency(models.TextChoices):
        HOURLY = "HOURLY", "Horaire"
        DAILY = "DAILY", "Quotidien"
        WEEKLY = "WEEKLY", "Hebdomadaire"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_digests",
    )
    frequency = models.CharField(
        max_length=10,
        choices=Frequency.choices,
        default=Frequency.DAILY,
    )
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    notifications_count = models.PositiveIntegerField(default=0)
    payload = models.JSONField(
        default=dict,
        help_text="Récap structuré : groupes par type/projet, top 5 actions...",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_via_email = models.BooleanField(default=False)

    class Meta:
        ordering = ["-period_end", "-id"]
        indexes = [
            models.Index(fields=["user", "-period_end"],
                         name="digest_user_period_idx"),
        ]

    def __str__(self):
        return f"Digest {self.frequency} pour {self.user} ({self.period_end:%Y-%m-%d})"


# ════════════════════════════════════════════════════════════════════════════
# Phase 5 — PR22 : Rapports projet IA hebdomadaires
# ════════════════════════════════════════════════════════════════════════════


class ProjectAIReport(TimeStampedModel, SoftDeleteModel):
    """
    Rapport projet généré automatiquement par l'IA (hebdomadaire par défaut,
    ou à la demande).

    Le contenu est en Markdown structuré (résumé exécutif, avancement,
    risques, recommandations, KPIs). Persisté pour audit + permet de
    re-télécharger / partager un rapport passé.
    """

    class ReportStatus(models.TextChoices):
        PENDING = "PENDING", "En attente"
        GENERATING = "GENERATING", "Génération en cours"
        READY = "READY", "Prêt"
        FAILED = "FAILED", "Échec"

    class ReportPeriod(models.TextChoices):
        WEEKLY = "WEEKLY", "Hebdomadaire"
        MONTHLY = "MONTHLY", "Mensuel"
        AD_HOC = "AD_HOC", "À la demande"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="ai_reports",
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="ai_reports",
    )
    period = models.CharField(
        max_length=10, choices=ReportPeriod.choices,
        default=ReportPeriod.WEEKLY,
    )
    period_start = models.DateField()
    period_end = models.DateField()
    title = models.CharField(max_length=200)

    status = models.CharField(
        max_length=15, choices=ReportStatus.choices,
        default=ReportStatus.PENDING, db_index=True,
    )
    content_markdown = models.TextField(
        blank=True,
        help_text="Contenu structuré en Markdown.",
    )
    summary = models.TextField(
        blank=True,
        help_text="Résumé exécutif (1-2 phrases) extrait du rapport.",
    )
    payload = models.JSONField(
        default=dict, blank=True,
        help_text="Données structurées qui ont servi à générer le rapport.",
    )

    used_provider = models.CharField(max_length=30, default="heuristic")
    used_model = models.CharField(max_length=80, blank=True)
    tokens_used = models.PositiveIntegerField(default=0)
    generated_at = models.DateTimeField(null=True, blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="generated_ai_reports",
    )
    failure_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-period_end", "-id"]
        indexes = [
            models.Index(fields=["project", "-period_end"],
                         name="ai_report_proj_period_idx"),
            models.Index(fields=["project", "status"],
                         name="ai_report_proj_status_idx"),
        ]
        # Anti-doublon : un rapport hebdo par projet par semaine
        constraints = [
            models.UniqueConstraint(
                fields=["project", "period", "period_start"],
                name="uniq_ai_report_period",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.workspace_id and self.project_id:
            self.workspace = self.project.workspace
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Rapport {self.project.name} · {self.period_start} → {self.period_end}"


# ════════════════════════════════════════════════════════════════════════════
# RBAC — Workspace Role Assignment (PR23 — Sécurité globale)
# ════════════════════════════════════════════════════════════════════════════
# Modèle ORTHOGONAL à TeamMembership.Role (qui est technique : CTO, PM, Dev…).
# Ici on définit le **rôle business RBAC** d'un user dans un workspace
# donné : SuperAdmin, Owner, PM, Lead, Member, Client.
#
# Un user peut avoir des rôles DIFFÉRENTS dans des workspaces différents
# (ex: Owner de W1 + Member de W2).
# ════════════════════════════════════════════════════════════════════════════


class WorkspaceRoleAssignment(TimeStampedModel):
    """
    Attribue un rôle RBAC à un utilisateur dans un workspace.

    Conventions :
      * SUPER_ADMIN est défini par ``User.is_superuser`` (pas une row ici)
      * WORKSPACE_OWNER est implicite pour ``Workspace.owner`` (pas besoin
        d'une assignation explicite, mais on peut en avoir une pour audit)
      * Les autres rôles requièrent une row explicite, sinon ``MEMBER``
        par défaut pour tout user ayant accès au workspace.
    """

    class Role(models.TextChoices):
        WORKSPACE_OWNER = "WORKSPACE_OWNER", "Propriétaire workspace"
        PROJECT_MANAGER = "PROJECT_MANAGER", "Chef de projet"
        TEAM_LEAD = "TEAM_LEAD", "Lead équipe"
        MEMBER = "MEMBER", "Membre"
        CLIENT = "CLIENT", "Client"

    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="rbac_assignments",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="rbac_assignments",
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.MEMBER,
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="rbac_assignments_made",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["workspace", "user"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="uniq_workspace_role_per_user",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "role"],
                name="rbac_ws_role_idx",
            ),
            models.Index(
                fields=["user", "workspace"],
                name="rbac_user_ws_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.workspace.name} → {self.get_role_display()}"


# ════════════════════════════════════════════════════════════════════════════
# PR24 — Security Audit Log
# ════════════════════════════════════════════════════════════════════════════


class SecurityAuditLog(models.Model):
    """
    Journal d'audit sécurité. Trace les événements sensibles :
      * login / logout / failed login
      * création / modification / suppression de ressources sensibles
      * accès refusé (403)
      * changements de permissions / rôles
      * exports de données
    """

    class EventType(models.TextChoices):
        LOGIN = "LOGIN", "Connexion"
        LOGOUT = "LOGOUT", "Déconnexion"
        LOGIN_FAILED = "LOGIN_FAILED", "Connexion échouée"
        CREATE = "CREATE", "Création"
        UPDATE = "UPDATE", "Modification"
        DELETE = "DELETE", "Suppression"
        ACCESS_DENIED = "ACCESS_DENIED", "Accès refusé"
        PERMISSION_CHANGE = "PERMISSION_CHANGE", "Permissions modifiées"
        ROLE_CHANGE = "ROLE_CHANGE", "Rôle modifié"
        EXPORT = "EXPORT", "Export de données"
        OTHER = "OTHER", "Autre"

    class Severity(models.TextChoices):
        INFO = "INFO", "Info"
        WARNING = "WARNING", "Avertissement"
        CRITICAL = "CRITICAL", "Critique"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="security_audit_logs",
    )
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="security_audit_logs",
    )
    event_type = models.CharField(
        max_length=20, choices=EventType.choices, db_index=True,
    )
    severity = models.CharField(
        max_length=10, choices=Severity.choices,
        default=Severity.INFO, db_index=True,
    )
    action = models.CharField(
        max_length=80,
        help_text="Code action métier (ex: project.delete, budget.export).",
    )
    target_type = models.CharField(
        max_length=80, blank=True,
        help_text="Nom du modèle ciblé (ex: Project, Workspace).",
    )
    target_id = models.PositiveBigIntegerField(null=True, blank=True)
    target_repr = models.CharField(max_length=200, blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    request_path = models.CharField(max_length=500, blank=True)
    request_method = models.CharField(max_length=10, blank=True)

    metadata = models.JSONField(default=dict, blank=True)
    success = models.BooleanField(default=True)
    error_message = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "-created_at"],
                         name="audit_ws_date_idx"),
            models.Index(fields=["user", "-created_at"],
                         name="audit_user_date_idx"),
            models.Index(fields=["event_type", "-created_at"],
                         name="audit_event_date_idx"),
        ]

    def __str__(self):
        return f"[{self.severity}] {self.event_type} · {self.action} · {self.created_at:%Y-%m-%d %H:%M}"


# Ticketing multi-applications (modèles déclarés dans un module dédié, même app « project »).
from project.models_ticketing import (  # noqa: E402,F401
    ExternalApplication, Ticket, TicketAttachment, TicketComment, TicketEvent, TicketRoutingRule,
    TicketEmailMessage, TicketMailbox, TicketSLAPolicy, TicketWebhookDelivery,
)
