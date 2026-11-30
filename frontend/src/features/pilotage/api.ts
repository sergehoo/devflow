/**
 * Pilotage — « Suivi Pôle Développement ».
 * Vue consolidée des projets, tâches, risques, décisions et du journal existants : toutes
 * les règles (périmètre RBAC, filtres, calculs) sont appliquées par Django
 * (`project/api/views_tracking.py`). Ce module ne fait que lire et transmettre.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { invalidateTaskViews } from "@/features/tasks/sync";
import { api, ApiError, getCookie } from "@/services/api";

export interface Ref { id: number; name: string }
export interface Choice { value: string; label: string }
export type StatusKey = "en_cours" | "suspendu" | "realise" | "annule";

export interface TrackingAlert {
  id: number;
  type: "risk" | "decision";
  kind: string;
  kind_label: string;
  severity: string | null;
  severity_label: string;
  text: string;
  /** Registre des alertes (classeur v2) : décision / action attendue, responsable, dates, état. */
  expected?: string;
  decision_owner?: string;
  reported_on?: string | null;
  resolved_on?: string | null;
  state?: "open" | "resolved";
  state_label?: string;
  days_open?: number | null;
}

/** Santé d'une ligne (colonne « Santé » du portefeuille). */
export type HealthKey = "done" | "on_track" | "soon" | "blocked" | "late" | "suspended" | "cancelled";
/** Statut d'une action à mener (onglet « Actions »). */
export type ActionStatusKey = "done" | "planned" | "soon" | "late" | "unplanned";

export interface TrackingAction {
  id: number | null;
  text: string;
  start?: string | null;
  due: string | null;
  status: string;
  late: boolean;
  /** Échéance retenue : saisie, sinon fin prévue du projet / de la tâche (`due_inherited`). */
  due_effective?: string | null;
  due_inherited?: boolean;
  days_left?: number | null;
  action_status?: ActionStatusKey;
  action_status_label?: string;
  week?: string;
  control?: string;
}

export interface Person { name: string; user_id: number | null }

export interface TrackingRow {
  id: string;
  kind: "project" | "task";
  pk: number;
  /** Réf. du portefeuille (« P01 ») ; « P-12 » quand aucune référence n'est saisie. */
  ref: string;
  ref_is_code?: boolean;
  type_label?: string;
  workspace: Ref;
  project: Ref;
  title: string;
  companies: string[];
  owners: Person[];
  participants: Person[];
  contacts: string[];
  comment?: string;
  progress: number;
  status: string;
  status_label: string;
  status_key: StatusKey;
  sheet_status: string;
  portfolio_status: string;
  health: HealthKey;
  health_label: string;
  /** Contrôles de cohérence en échec ; `control` = le premier, « OK » sinon. */
  checks: string[];
  control: string;
  start: string | null;
  end: string | null;
  late: boolean;
  days_late: number;
  days_left?: number | null;
  due_soon: boolean;
  stale: boolean;
  done: { text: string; date: string | null; source: string; id?: number }[];
  done_count: number;
  next: TrackingAction[];
  next_count: number;
  next_due?: string | null;
  actions_done: number;
  actions_open: number;
  actions_late: number;
  actions_soon?: number;
  actions_unplanned?: number;
  alerts: TrackingAlert[];
  alerts_resolved: TrackingAlert[];
  alerts_resolved_count: number;
  main_alert?: string;
  blocked: boolean;
  pending_decisions: number;
  updated_at: string | null;
  /** Heures saisies dans les timesheets (projet : tâches et activités ; activité : sous-tâches comprises). */
  logged_hours: number;
  /** Heures saisies sur la période (filtres Du / Au, sinon 30 derniers jours). */
  period_hours?: number;
  last_logged_at: string | null;
  url: string;
}

export interface TrackingKpis {
  projects_total: number;
  projects_active: number;
  projects_done: number;
  projects_suspended: number;
  projects_late: number;
  due_soon: number;
  progress_avg: number;
  projects_blocked: number;
  pending_decisions: number;
  tasks_open: number;
  tasks_late: number;
  activities_total: number;
  items_total: number;
  items_active: number;
  items_active_zero: number;
  items_done: number;
  items_suspended: number;
  items_progress_avg: number;
  health_late: number;
  health_blocked: number;
  actions_done: number;
  actions_open: number;
  actions_unplanned: number;
  actions_late: number;
  actions_soon: number;
  alerts_open: number;
  alerts_resolved: number;
  checks_failed: number;
  hours_rows: number;
}

export interface EntityLine {
  label: string; projects: number; tasks: number; active: number; done: number; progress_avg: number;
  actions_open: number; actions_late: number; alerts_open: number; hours: number; late: number; blocked: number;
  total?: boolean;
}

export interface PersonLoad {
  key: string; name: string; user_id: number | null; carried: number; carried_active: number; participations: number;
  actions_open: number; actions_late: number; alerts_open: number; hours: number; occupation: number | null;
}

export interface UpcomingAction {
  due: string; days_left: number | null; ref: string; row_id: string; title: string; action: string; task_id: number | null;
  owner: string; status: ActionStatusKey; status_label: string; inherited: boolean;
}

export interface AttentionLine {
  row_id: string; ref: string; title: string; companies: string[]; progress: number; health: HealthKey; health_label: string; reason: string;
}

/** Saisies de temps de la période (onglets « Suivi quotidien » / « Analyse temps » du classeur). */
export interface TimeSummary {
  period: { start: string; end: string };
  capacity_week: number;
  capacity_day: number;
  working_days: number;
  hours_total: number;
  hours_outside: number;
  entries: number;
  drafts: number;
  last_entry: string | null;
  expected: number;
  missing_days: number;
  completion: number | null;
  hours_per_day: number | null;
  weeks: { key: string; label: string }[];
  people: {
    user_id: number; name: string; hours: number; entries: number; drafts: number; days_missing: number; days_partial: number;
    occupation: number | null; last_entry: string | null; weeks: Record<string, number>;
  }[];
  daily: { date: string; weekday: string; workday: boolean; elapsed: boolean; hours: Record<string, number> }[];
}

export interface ChartPoint { key?: string; label: string; value: number }

export interface TrackingBoard {
  rows: TrackingRow[];
  count: number;
  total: number;
  kpis: TrackingKpis;
  charts: {
    by_company: ChartPoint[];
    by_status: ChartPoint[];
    progress: ChartPoint[];
    deadlines: ChartPoint[];
    workload: { label: string; projects: number; tasks: number }[];
    alerts: ChartPoint[];
    by_health: ChartPoint[];
  };
  entities: EntityLine[];
  people: PersonLoad[];
  upcoming: UpcomingAction[];
  attention: AttentionLine[];
  time: TimeSummary;
  options: {
    companies: string[];
    owners: Choice[];
    projects: Choice[];
    workspaces: Choice[];
    statuses: Choice[];
    health: Choice[];
    alerts: Choice[];
  };
  /** Filtres actifs, formulés par Django (repris tels quels dans les exports). */
  filters: string[];
  scope: { label: string; restricted: boolean };
  can_import: boolean;
  /** Droit de lever / rouvrir les alertes du registre (``project.edit``). */
  can_resolve: boolean;
  generated_at: string;
}

/** Filtres de l'écran : mêmes noms que les paramètres de l'API et des exports. */
export const FILTER_KEYS = [
  "q", "section", "workspace", "company", "project", "owner", "status", "health", "from", "to", "late", "alert", "progress_min", "progress_max",
] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];
export type TrackingFilters = Partial<Record<FilterKey, string>>;

export function filtersFrom(search: URLSearchParams): TrackingFilters {
  const filters: TrackingFilters = {};
  FILTER_KEYS.forEach((key) => {
    const value = search.get(key);
    if (value) filters[key] = value;
  });
  return filters;
}

export type ExportVariant = "direction" | "weekly" | "monthly";
/** Mise en page Excel : classeur de l'équipe (défaut) ou feuille « PROJET » historique de la Direction. */
export type ExportLayout = "suivi" | "direction";

/** Lien d'export : les filtres actifs sont transmis, le périmètre reste calculé par Django. */
export function trackingExportUrl(filters: TrackingFilters = {}, fmt: "xlsx" | "pdf" = "xlsx", variant?: ExportVariant, layout?: ExportLayout): string {
  const query = new URLSearchParams();
  query.set("fmt", fmt);
  if (variant) query.set("variant", variant);
  if (layout && fmt === "xlsx") query.set("layout", layout);
  FILTER_KEYS.forEach((key) => {
    const value = filters[key];
    if (value) query.set(key, value);
  });
  return `/api/v1/tracking/export/?${query.toString()}`;
}

const KEY = ["tracking"] as const;

/* ─── Fenêtre d'export (bouton « Exporter le suivi Excel » des Projets et du tableau de bord) ─── */

export interface ExportProject {
  id: number;
  name: string;
  code: string;
  workspace: Ref;
  status: string;
  status_label: string;
  start_date: string | null;
  target_date: string | null;
  progress: number;
  /** Projet d'accueil : il apporte ses activités (bloc « tâches / activités » du classeur). */
  is_activities: boolean;
  activity_count: number;
  /** Dernière activité : tâche créée ou terminée, temps saisi, jalon atteint, historique du suivi. */
  last_activity: string | null;
  /** Activités sur la période demandée (`null` sans période). */
  period_activity: number | null;
}
export type ExportMode = "full" | "period";
export type ExportPeriod =
  | { kind: "month"; year: number; month: number }
  | { kind: "quarter"; year: number; quarter: number }
  | { kind: "year"; year: number }
  | { kind: "custom"; start: string; end: string };
export interface SelectionExport { projects: number[]; period: ExportPeriod; mode: ExportMode; layout?: ExportLayout }

/** Projets cochables : le périmètre (RBAC, projets visibles) et l'activité sont calculés par Django. */
export function useExportProjects(workspaceId: number | undefined, enabled: boolean, range?: { start: string; end: string }) {
  return useQuery({
    queryKey: [...KEY, "export-projects", workspaceId ?? null, range?.start ?? null, range?.end ?? null],
    queryFn: ({ signal }) =>
      api<{ projects: ExportProject[]; max: number; scope: string }>("tracking/export/projects/", {
        signal, params: { workspace: workspaceId, start: range?.start, end: range?.end },
      }),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export const EXPORT_ERROR = "Le fichier n'a pas pu être généré. Réessayez ; si le problème persiste, contactez l'administrateur.";

/** POST de la sélection → classeur Excel enregistré par le navigateur. Erreurs 400 : `ApiError` (détail, `inaccessible`). */
export async function downloadSelectionExport(body: SelectionExport): Promise<{ filename: string; rows: number }> {
  const token = getCookie("csrftoken");
  const res = await fetch("/api/v1/tracking/export/", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json", Accept: "application/json", "X-Requested-With": "XMLHttpRequest",
      ...(token ? { "X-CSRFToken": token } : {}),
    },
    body: JSON.stringify(body),
  });
  const type = res.headers.get("Content-Type") ?? "";
  if (!res.ok) {
    const data: unknown = type.includes("application/json") ? await res.json().catch(() => null) : null;
    const detail = data && typeof data === "object" && typeof (data as { detail?: unknown }).detail === "string"
      ? (data as { detail: string }).detail : EXPORT_ERROR;
    throw new ApiError(res.status, detail, data);
  }
  if (!type.includes("spreadsheetml")) throw new ApiError(res.status, EXPORT_ERROR, null);
  const match = /filename="?([^";]+)"?/i.exec(res.headers.get("Content-Disposition") ?? "");
  const filename = match?.[1] ?? "Suivi_Pole_Developpement.xlsx";
  const url = URL.createObjectURL(await res.blob());
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
  return { filename, rows: Number(res.headers.get("X-Export-Rows") ?? 0) };
}

export function useTrackingBoard(filters: TrackingFilters) {
  return useQuery({
    queryKey: [...KEY, "board", filters],
    queryFn: ({ signal }) => api<TrackingBoard>("tracking/board/", { signal, params: filters }),
    placeholderData: keepPreviousData,
  });
}

/** Lever / rouvrir une alerte du registre ; le suivi (et les fiches) est rechargé. */
export function useResolveAlert() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ type, id, action }: { type: TrackingAlert["type"]; id: number; action: "resolve" | "reopen" }) =>
      api<{ id: number; type: string; state: "open" | "resolved"; state_label: string; resolved_on: string | null }>(
        `tracking/alerts/${type}/${id}/`, { method: "POST", body: { action } }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: KEY }); },
  });
}

export interface TrackingBrief {
  generated_at: string;
  facts: { kind: string; text: string; rows: string[] }[];
  text: string;
  source: "rules" | "ai";
}

export function useTrackingBrief(filters: TrackingFilters, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "brief", filters],
    queryFn: ({ signal }) => api<TrackingBrief>("tracking/brief/", { signal, params: filters }),
    enabled,
  });
}

/** Reformulation par l'IA DevFlow des constats déjà calculés (aucune donnée inventée). */
export function useAiBrief(filters: TrackingFilters) {
  return useMutation({
    mutationFn: () => api<TrackingBrief>("tracking/brief/", { method: "POST", params: filters, body: {} }),
  });
}

export interface ProjectTracking {
  row: TrackingRow | null;
  activities: TrackingRow[];
  recent: { id: number; title: string; actor: string; type: string; created_at: string }[];
}

export function useProjectTracking(projectId: number) {
  return useQuery({
    queryKey: [...KEY, "project", projectId],
    queryFn: ({ signal }) => api<ProjectTracking>(`tracking/projects/${projectId}/`, { signal }),
    retry: false,
  });
}

// ---------------------------------------------------------------------------
// Assistant d'import du classeur de suivi
// ---------------------------------------------------------------------------
export type ImportState = "uploaded" | "analyzed" | "applied" | "rolled_back";
export type RowAction = "skip" | "create" | "link" | "update";

export interface ImportStats {
  projects: number;
  tasks: number;
  actions_done: number;
  actions_next: number;
  alerts: number;
  companies: number;
  people: number;
  unresolved_people: number;
  ambiguities: number;
  warnings: number;
  participants?: number;
  actions_completed?: number;
  alerts_resolved?: number;
}

export interface ImportSummary {
  id: number;
  file_name: string;
  workspace: Ref;
  uploaded_by: string;
  created_at: string;
  state: ImportState;
  stats: Partial<ImportStats>;
  applied_at: string | null;
  applied_by: Ref | null;
  rolled_back_at: string | null;
  rolled_back_by: Ref | null;
}

export interface ImportWarning { row: string; line: number; field: string; code: string; message: string }

export interface AnalysisItem {
  id: string;
  text: string;
  start?: string | null;
  due?: string | null;
  match: { id: number } | null;
  default: { action: "create" | "link" | "skip"; target_id: number | null };
}

export interface AnalysisAlert {
  id: string;
  text: string;
  kind: string;
  severity: string;
  match: { id: number } | null;
  default: { action: "create" | "link" | "skip"; target_id: number | null; kind: string; severity: string };
}

export interface AnalysisRow {
  id: string;
  section: "projects" | "tasks";
  row: number;
  title: string;
  companies: string[];
  owners: string[];
  /** Classeur v2 : référence, participants et commentaire de la ligne du portefeuille. */
  ref?: string;
  participants?: string[];
  comment?: string;
  contacts: string[];
  done: { id: string; text: string }[];
  next: AnalysisItem[];
  alerts: AnalysisAlert[];
  start: string | null;
  end: string | null;
  progress: number | null;
  progress_raw: string;
  status_raw: string;
  status_key: StatusKey | null;
  raw: Record<string, string>;
  warnings: ImportWarning[];
  match: { id: number; name: string; archived: boolean } | null;
  /** Projets existants au nom proche (lignes projet sans correspondance exacte) : suggestion, jamais appliquée d'office. */
  candidates?: { id: number; name: string; archived: boolean; score: number }[];
  default: { action: RowAction; target_id: number | null; project_id?: number | null };
}

export interface Ambiguity {
  id: string;
  row: string;
  line: number;
  field: string;
  message: string;
  options: { value: string | number | null; label: string }[];
  default: string | number | null;
  suggestion?: string | number | null;
}

export interface ImportAnalysis {
  analyzed_at: string;
  /** « portfolio » : classeur v2 (Portefeuille, Actions, Alertes) ; « direction » : feuille historique. */
  format?: "portfolio" | "direction";
  sources?: Partial<Record<"portfolio" | "actions" | "alerts", { sheet: string; header_row: number; rows: number }>>;
  sections: { kind: "projects" | "tasks"; sheet: string; title: string; header_row: number; first_row: number | null; last_row: number | null; rows: number }[];
  rows: AnalysisRow[];
  companies: { key: string; name: string; rows: string[]; ambiguous: boolean; match: { id: number; name: string; kind: string } | null; default: { action: "link" | "create"; label_id: number | null } }[];
  people: { key: string; name: string; roles: string[]; rows: string[]; match: Ref | null; candidates: Ref[]; unresolved: boolean; default: { user_id: number | null } }[];
  statuses: { key: string; raw: string; known: StatusKey | null; rows: number; default: { project: string | null; task: string | null } }[];
  container: { default: { mode: "existing" | "create"; project_id: number | null; name: string } };
  ambiguities: Ambiguity[];
  warnings: ImportWarning[];
  stats: ImportStats;
  unresolved_members: string[];
}

/** Décisions de l'utilisateur : seules les différences avec les propositions sont envoyées. */
export interface ImportDecisions {
  people?: Record<string, { user_id: number | null }>;
  companies?: Record<string, { action: "link" | "create"; label_id: number | null }>;
  statuses?: Record<string, { project?: string | null; task?: string | null }>;
  rows?: Record<string, { action: RowAction; target_id?: number | null; project_id?: number | null }>;
  items?: Record<string, { action: "create" | "link" | "skip"; target_id?: number | null }>;
  alerts?: Record<string, { action?: "create" | "link" | "skip"; kind?: string; severity?: string }>;
  ambiguities?: Record<string, string | number | null>;
  container?: { mode: "existing" | "create"; project_id?: number | null; name?: string };
  done_as_tasks?: boolean;
}

export interface ImportReport {
  counts: Record<string, Record<string, number>>;
  unresolved_members: string[];
  ambiguities_kept: string[];
  warnings: number;
  records: number;
}

export interface ImportDetail extends ImportSummary {
  analysis: ImportAnalysis | null;
  decisions: ImportDecisions | null;
  report: ImportReport | null;
  rollback: Partial<Record<"archived" | "removed" | "restored", number>> | null;
  options: {
    users: Ref[];
    projects: (Ref & { container: boolean })[];
    labels: (Ref & { kind: string })[];
    project_statuses: Choice[];
    task_statuses: Choice[];
    alert_kinds: Choice[];
    severities: Choice[];
  };
}

export interface ImportRecord {
  id: number;
  section: string;
  row: number;
  field: string;
  index: number;
  text: string;
  action: string;
  action_label: string;
  target_model: string;
  target_id: number | null;
  rolled_back: boolean;
}

const IMPORTS = [...KEY, "imports"] as const;

export function useTrackingImports(enabled = true) {
  return useQuery({
    queryKey: [...IMPORTS, "list"],
    queryFn: ({ signal }) => api<{ results: ImportSummary[]; workspaces: Ref[] }>("tracking/imports/", { signal }),
    enabled,
    retry: false,
  });
}

/**
 * Le service Django nomme les blocs « PROJECTS » / « TASKS » (analyse stockée telle quelle) ;
 * l'interface raisonne en « projects » / « tasks ». Sans cette normalisation, les lignes projet
 * étaient traitées comme des tâches (rattachement impossible) et le récapitulatif plantait.
 */
export function normalizeImport(detail: ImportDetail): ImportDetail {
  const analysis = detail.analysis;
  if (!analysis) return detail;
  const lower = <T extends string>(v: string) => v.toLowerCase() as T;
  return {
    ...detail,
    analysis: {
      ...analysis,
      sections: analysis.sections.map((s) => ({ ...s, kind: lower<"projects" | "tasks">(s.kind) })),
      rows: analysis.rows.map((r) => ({ ...r, section: lower<"projects" | "tasks">(r.section) })),
    },
  };
}

export function useTrackingImport(id: number) {
  return useQuery({
    queryKey: [...IMPORTS, id],
    queryFn: ({ signal }) => api<ImportDetail>(`tracking/imports/${id}/`, { signal }).then(normalizeImport),
    retry: false,
  });
}

export function useUploadTracking() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ workspace, file }: { workspace: number; file: File }) => {
      const body = new FormData();
      body.set("workspace", String(workspace));
      body.set("file", file);
      return api<ImportDetail>("tracking/imports/", { method: "POST", body }).then(normalizeImport);
    },
    onSuccess: (detail) => {
      client.setQueryData([...IMPORTS, detail.id], detail);
      void client.invalidateQueries({ queryKey: [...IMPORTS, "list"] });
    },
  });
}

/** `analyze` relance l'analyse, `apply` applique les décisions, `rollback` annule logiquement. */
export function useImportAction(id: number, action: "analyze" | "apply" | "rollback") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (decisions?: ImportDecisions) =>
      api<ImportDetail>(`tracking/imports/${id}/${action}/`, { method: "POST", body: action === "apply" ? { decisions: decisions ?? {} } : {} })
        .then(normalizeImport),
    onSuccess: (detail) => {
      client.setQueryData([...IMPORTS, id], detail);
      // Les données du suivi (et le journal d'audit) ont changé.
      void client.invalidateQueries({
        queryKey: KEY,
        predicate: (q) => !(q.queryKey[1] === "imports" && q.queryKey[2] === id && q.queryKey.length === 3),
      });
      // L'import écrit les tâches elles-mêmes : /tasks, le timesheet et les fiches projet suivent.
      if (action !== "analyze") void invalidateTaskViews(client);
    },
  });
}

export function useImportRecords(id: number, page: number, enabled: boolean) {
  return useQuery({
    queryKey: [...IMPORTS, id, "records", page],
    queryFn: ({ signal }) =>
      api<{ count: number; page: number; num_pages: number; results: ImportRecord[] }>(`tracking/imports/${id}/records/`, { signal, params: { page } }),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function useImportTaskSearch(id: number, q: string) {
  return useQuery({
    queryKey: [...IMPORTS, id, "tasks", q],
    queryFn: ({ signal }) =>
      api<{ results: { id: number; title: string; project: string }[] }>(`tracking/imports/${id}/tasks/`, { signal, params: { q } }),
    enabled: q.trim().length >= 2,
  });
}
