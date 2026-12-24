/**
 * Vues du Suivi Pôle Développement calquées sur les onglets du classeur de l'équipe :
 * Actions (une ligne par action), Alertes (registre ouvert / levé), Synthèse (tableau de
 * bord : santé, entités, charge, échéances, attention) et Temps (suivi quotidien et analyse).
 * Tout est calculé par Django sur les lignes visibles ; l'écran ne fait que présenter.
 */
import { CheckCircle2, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyLine, Pill, Section, Table, Td } from "@/features/projet/ui";
import { formatDate, formatHours } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useResolveAlert, type ActionStatusKey, type TrackingAlert, type TrackingBoard, type TrackingRow } from "./api";
import { ACTION_TONE, alertTone, HEALTH_BAR, HEALTH_TONE, percent } from "./format";
import { Progress } from "./ui";

const fold = (text: string) => text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const rowLink = (r: Pick<TrackingRow, "kind" | "pk">) => (r.kind === "project" ? `/projects/${r.pk}` : `/tasks/${r.pk}`);

function Days({ value }: { value: number | null | undefined }) {
  if (value == null) return <span className="text-muted-foreground">—</span>;
  return <span className={cn("tabular-nums", value < 0 && "font-semibold text-destructive")}>{value > 0 ? `+${value}` : value} j</span>;
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------
const ACTION_FILTERS: [string, string][] = [
  ["open", "À mener (ouvertes)"], ["late", "En retard"], ["soon", "≤ 7 jours"], ["unplanned", "À planifier"], ["planned", "Planifiées"], ["done", "Menées"],
];

interface ActionLine {
  key: string; row: TrackingRow; text: string; category: "Menée" | "À mener"; start: string | null; due: string | null;
  inherited: boolean; days: number | null; status: ActionStatusKey; statusLabel: string; control: string; taskId: number | null;
}

export function ActionsView({ rows }: { rows: TrackingRow[] }) {
  const [filter, setFilter] = useState("open");
  const [q, setQ] = useState("");
  const lines = useMemo<ActionLine[]>(() => {
    const out: ActionLine[] = [];
    rows.forEach((r) => {
      r.next.forEach((n, i) => out.push({
        key: `${r.id}-n${n.id ?? i}`, row: r, text: n.text, category: "À mener", start: n.start ?? null,
        due: n.due_effective ?? n.due, inherited: !!n.due_inherited, days: n.days_left ?? null,
        status: n.action_status ?? (n.late ? "late" : "planned"), statusLabel: n.action_status_label ?? "", control: n.control ?? "OK", taskId: n.id,
      }));
      r.done.forEach((d, i) => out.push({
        key: `${r.id}-d${i}`, row: r, text: d.text, category: "Menée", start: null, due: d.date, inherited: false, days: null,
        status: "done", statusLabel: "Réalisée", control: "OK", taskId: d.source === "task" ? d.id ?? null : null,
      }));
    });
    return out;
  }, [rows]);
  const needle = fold(q.trim());
  const shown = lines
    .filter((l) => (filter === "open" ? l.status !== "done" : l.status === filter))
    .filter((l) => !needle || fold(`${l.row.ref} ${l.row.title} ${l.text} ${l.row.owners.map((o) => o.name).join(" ")}`).includes(needle))
    .sort((a, b) => (a.status === "done" ? (b.due ?? "").localeCompare(a.due ?? "") : (a.due ?? "9999").localeCompare(b.due ?? "9999")));
  const count = (key: string) => lines.filter((l) => (key === "open" ? l.status !== "done" : l.status === key)).length;
  return (
    <Section title="Actions" count={shown.length}
      description="Une ligne par action : menées (historique, tâches terminées, temps saisi) et à mener (tâches ouvertes). Échéance retenue = échéance saisie, sinon fin prévue de la ligne.">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Catégorie d'actions" className="flex flex-wrap gap-1.5">
          {ACTION_FILTERS.map(([key, label]) => (
            <Button key={key} size="sm" variant={filter === key ? "default" : "outline"} aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {label}<span className="ml-1 tabular-nums opacity-70">{count(key)}</span>
            </Button>
          ))}
        </div>
        <Input type="search" className="max-w-xs" placeholder="Réf., projet, action, porteur…" aria-label="Rechercher une action" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {shown.length === 0 ? <EmptyLine>Aucune action dans cette catégorie.</EmptyLine> : (
        <Table caption="Actions du suivi" minWidth="min-w-[980px]"
          head={["Réf.", "Projet / tâche", "Action", "Porteur", "Début", "Échéance", "Jours", "Statut", "Contrôle"]}>
          {shown.map((l) => (
            <tr key={l.key} className="hover:bg-hover">
              <Td className="whitespace-nowrap font-semibold">{l.row.ref}</Td>
              <Td className="max-w-[14rem]"><Link to={rowLink(l.row)} className="hover:text-brand">{l.row.title}</Link></Td>
              <Td className="max-w-[24rem] break-words">
                {l.taskId ? <Link to={`/tasks/${l.taskId}`} className="hover:text-brand">{l.text}</Link> : l.text}
                {l.category === "Menée" && <span className="ml-1.5 text-xs text-success">· menée</span>}
              </Td>
              <Td>{l.row.owners.map((o) => o.name).join(", ") || "—"}</Td>
              <Td className="whitespace-nowrap">{formatDate(l.start)}</Td>
              <Td className="whitespace-nowrap">
                {formatDate(l.due)}
                {l.inherited && <span className="ml-1 text-xs text-muted-foreground" title="Échéance non saisie : fin prévue du projet / de la tâche">(fin prévue)</span>}
              </Td>
              <Td><Days value={l.days} /></Td>
              <Td><Pill tone={ACTION_TONE[l.status]}>{l.statusLabel}</Pill></Td>
              <Td className={cn("text-xs", l.control === "OK" ? "text-success" : "text-destructive")}>{l.control}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------------------
// Alertes
// ---------------------------------------------------------------------------
export function AlertsView({ rows, canResolve }: { rows: TrackingRow[]; canResolve: boolean }) {
  const [state, setState] = useState<"open" | "resolved">("open");
  const resolve = useResolveAlert();
  const lines = rows.flatMap((r) => (state === "open" ? r.alerts : r.alerts_resolved).map((a) => ({ row: r, alert: a })));
  const total = { open: rows.reduce((n, r) => n + r.alerts.length, 0), resolved: rows.reduce((n, r) => n + r.alerts_resolved_count, 0) };
  const act = (alert: TrackingAlert, action: "resolve" | "reopen") =>
    resolve.mutate({ type: alert.type, id: alert.id, action }, {
      onSuccess: () => toast.success(action === "resolve" ? "Alerte levée." : "Alerte rouverte."),
      onError: (e) => toast.error(e.message),
    });
  return (
    <Section title="Alertes & décisions" count={lines.length}
      description="Registre des points bloquants et décisions attendues. Lever une alerte renseigne sa date de levée (et la retire de la santé « Bloqué / en attente »).">
      <div role="group" aria-label="État des alertes" className="mb-4 flex gap-1.5">
        <Button size="sm" variant={state === "open" ? "default" : "outline"} aria-pressed={state === "open"} onClick={() => setState("open")}>
          Ouvertes<span className="ml-1 tabular-nums opacity-70">{total.open}</span>
        </Button>
        <Button size="sm" variant={state === "resolved" ? "default" : "outline"} aria-pressed={state === "resolved"} onClick={() => setState("resolved")}>
          Levées<span className="ml-1 tabular-nums opacity-70">{total.resolved}</span>
        </Button>
      </div>
      {lines.length === 0 ? <EmptyLine>{state === "open" ? "Aucune alerte ouverte." : "Aucune alerte levée."}</EmptyLine> : (
        <Table caption="Registre des alertes" minWidth="min-w-[1020px]"
          head={["Réf.", "Projet / tâche", "Alerte / point bloquant", "Décision / action attendue", "Responsable décision", "Signalée le",
            state === "open" ? "Jours ouverts" : "Levée le", ...(canResolve ? [<span key="a" className="sr-only">Action</span>] : [])]}>
          {lines.map(({ row, alert }) => (
            <tr key={`${alert.type}-${alert.id}`} className="hover:bg-hover">
              <Td className="whitespace-nowrap font-semibold">{row.ref}</Td>
              <Td className="max-w-[14rem]"><Link to={rowLink(row)} className="hover:text-brand">{row.title}</Link></Td>
              <Td className="max-w-[22rem] break-words">
                <Pill tone={alertTone(alert)} className="mr-1.5">{alert.kind_label}</Pill>{alert.text}
              </Td>
              <Td className="max-w-[16rem] break-words text-muted-foreground">{alert.expected || "—"}</Td>
              <Td>{alert.decision_owner || "—"}</Td>
              <Td className="whitespace-nowrap">{formatDate(alert.reported_on)}</Td>
              <Td className="whitespace-nowrap tabular-nums">
                {state === "open" ? <span className={cn((alert.days_open ?? 0) >= 14 && "font-semibold text-destructive")}>{alert.days_open ?? "—"} j</span> : formatDate(alert.resolved_on)}
              </Td>
              {canResolve && (
                <Td className="whitespace-nowrap text-right">
                  {state === "open" ? (
                    <Button size="sm" variant="outline" disabled={resolve.isPending} onClick={() => act(alert, "resolve")}
                      aria-label={`Lever l'alerte « ${alert.text} »`}><CheckCircle2 aria-hidden="true" />Lever</Button>
                  ) : (
                    <Button size="sm" variant="ghost" disabled={resolve.isPending} onClick={() => act(alert, "reopen")}
                      aria-label={`Rouvrir l'alerte « ${alert.text} »`}><RotateCcw aria-hidden="true" />Rouvrir</Button>
                  )}
                </Td>
              )}
            </tr>
          ))}
        </Table>
      )}
      {state === "resolved" && total.resolved > lines.length && (
        <p className="mt-3 text-xs text-muted-foreground">Les 10 dernières alertes levées de chaque ligne sont affichées.</p>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------------------
// Synthèse (tableau de bord du classeur)
// ---------------------------------------------------------------------------
export function SynthesisView({ data, onHealth }: { data: TrackingBoard; onHealth: (key: string) => void }) {
  const health = data.charts.by_health;
  const max = Math.max(1, ...health.map((h) => h.value));
  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
        <Section title="Répartition par santé" description="Cliquer pour filtrer le portefeuille.">
          <ul className="space-y-2">
            {health.map((h) => (
              <li key={h.key}>
                <button type="button" onClick={() => onHealth(h.key ?? "")}
                  className="grid w-full grid-cols-[minmax(0,9rem)_1fr_2rem] items-center gap-2 rounded-lg px-1 py-0.5 text-left text-sm hover:bg-hover">
                  <span className="truncate text-muted-foreground">{h.label}</span>
                  <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                    <span className={cn("block h-full rounded-full", HEALTH_BAR[(h.key ?? "on_track") as keyof typeof HEALTH_BAR])} style={{ width: `${(h.value / max) * 100}%` }} />
                  </span>
                  <span className="text-right font-semibold tabular-nums">{h.value}</span>
                </button>
              </li>
            ))}
          </ul>
        </Section>
        <Section title="Projets / tâches nécessitant une attention" count={data.attention.length} description="En retard ou bloqués : alerte principale, sinon contrôle de cohérence.">
          {data.attention.length === 0 ? <EmptyLine>Rien à signaler.</EmptyLine> : (
            <Table caption="Lignes à surveiller" head={["Réf.", "Projet / tâche", "Entité", "Avancement", "Santé", "Alerte principale / contrôle"]} minWidth="min-w-[760px]">
              {data.attention.map((a) => (
                <tr key={a.row_id}>
                  <Td className="font-semibold">{a.ref}</Td>
                  <Td className="max-w-[14rem]">{a.title}</Td>
                  <Td>{a.companies.join(", ") || "—"}</Td>
                  <Td className="w-32"><Progress value={a.progress} label={`Avancement de ${a.title}`} /></Td>
                  <Td><Pill tone={HEALTH_TONE[a.health]}>{a.health_label}</Pill></Td>
                  <Td className="max-w-[18rem] break-words text-muted-foreground">{a.reason || "—"}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Section>
      </div>

      <Section title="Synthèse par entité" count={Math.max(0, data.entities.length - 1)}>
        {data.entities.length === 0 ? <EmptyLine>Aucune ligne.</EmptyLine> : (
          <Table caption="Synthèse par entité" minWidth="min-w-[960px]"
            head={["Entité", "Projets", "Tâches", "En cours", "Réalisés", "Avanc. moyen", "Actions ouvertes", "Actions en retard", "Alertes ouvertes", "Heures (période)", "En retard", "Bloqués"]}>
            {data.entities.map((e) => (
              <tr key={e.label} className={cn(e.total && "bg-muted/50 font-semibold")}>
                <Td>{e.label}</Td>
                {[e.projects, e.tasks, e.active, e.done].map((v, i) => <Td key={i} className="tabular-nums">{v}</Td>)}
                <Td className="tabular-nums">{e.progress_avg} %</Td>
                <Td className="tabular-nums">{e.actions_open}</Td>
                <Td className={cn("tabular-nums", e.actions_late > 0 && "text-destructive")}>{e.actions_late}</Td>
                <Td className={cn("tabular-nums", e.alerts_open > 0 && "text-warning")}>{e.alerts_open}</Td>
                <Td className="whitespace-nowrap tabular-nums">{formatHours(e.hours)}</Td>
                <Td className={cn("tabular-nums", e.late > 0 && "text-destructive")}>{e.late}</Td>
                <Td className={cn("tabular-nums", e.blocked > 0 && "text-warning")}>{e.blocked}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Section>

      <Section title="Charge par collaborateur" count={data.people.length}
        description={`Porteur = responsable unique ; participations = lignes où la personne figure en participant. Taux d'occupation = heures / (${data.time.capacity_week} h par semaine ouvrée écoulée).`}>
        {data.people.length === 0 ? <EmptyLine>Aucun collaborateur.</EmptyLine> : (
          <Table caption="Charge par collaborateur" minWidth="min-w-[900px]"
            head={["Collaborateur", "Lignes portées", "dont en cours", "Participations", "Actions ouvertes", "Actions en retard", "Alertes ouvertes", "Heures (période)", "Occupation"]}>
            {data.people.map((p) => (
              <tr key={p.key}>
                <Td className="font-medium">{p.name}</Td>
                {[p.carried, p.carried_active, p.participations, p.actions_open].map((v, i) => <Td key={i} className="tabular-nums">{v}</Td>)}
                <Td className={cn("tabular-nums", p.actions_late > 0 && "text-destructive")}>{p.actions_late}</Td>
                <Td className="tabular-nums">{p.alerts_open}</Td>
                <Td className="whitespace-nowrap tabular-nums">{formatHours(p.hours)}</Td>
                <Td className="tabular-nums">{percent(p.occupation)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Section>

      <Section title="Prochaines échéances & actions en retard" count={data.upcoming.length} description="Les 15 premières actions ouvertes, par échéance retenue.">
        {data.upcoming.length === 0 ? <EmptyLine>Aucune action datée.</EmptyLine> : (
          <Table caption="Prochaines échéances" head={["Échéance", "Jours", "Réf.", "Projet / tâche", "Action", "Porteur", "Statut"]} minWidth="min-w-[860px]">
            {data.upcoming.map((u, i) => (
              <tr key={`${u.row_id}-${i}`}>
                <Td className="whitespace-nowrap">{formatDate(u.due)}{u.inherited && <span className="ml-1 text-xs text-muted-foreground">(fin prévue)</span>}</Td>
                <Td><Days value={u.days_left} /></Td>
                <Td className="font-semibold">{u.ref}</Td>
                <Td className="max-w-[12rem]">{u.title}</Td>
                <Td className="max-w-[20rem] break-words">{u.task_id ? <Link to={`/tasks/${u.task_id}`} className="hover:text-brand">{u.action}</Link> : u.action}</Td>
                <Td>{u.owner || "—"}</Td>
                <Td><Pill tone={ACTION_TONE[u.status]}>{u.status_label}</Pill></Td>
              </tr>
            ))}
          </Table>
        )}
      </Section>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Temps : suivi quotidien et analyse
// ---------------------------------------------------------------------------
function Figure({ label, value, hint, tone }: { label: string; value: string | number; hint?: string; tone?: "danger" | "warning" }) {
  return (
    <div className="min-w-0 rounded-2xl border bg-card p-3">
      <p className="truncate text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className={cn("mt-0.5 text-xl font-semibold tabular-nums", tone === "danger" && "text-destructive", tone === "warning" && "text-warning")}>{value}</p>
      {hint && <p className="truncate text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function TimeView({ time }: { time: TrackingBoard["time"] }) {
  const people = time.people;
  return (
    <div className="space-y-4">
      <section aria-label="Indicateurs de saisie" className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Figure label="Jours ouvrés écoulés" value={time.working_days} hint={`${formatDate(time.period.start)} → ${formatDate(time.period.end)}`} />
        <Figure label="Saisies attendues" value={time.expected} hint="jours × collaborateurs" />
        <Figure label="Journées sans saisie" value={time.missing_days} tone={time.missing_days ? "danger" : undefined} />
        <Figure label="Taux de complétude" value={percent(time.completion)} />
        <Figure label="Heures sur la période" value={formatHours(time.hours_total)} hint={`dont ${formatHours(time.hours_outside)} hors suivi`} />
        <Figure label="H / jour / collab." value={time.hours_per_day == null ? "—" : formatHours(time.hours_per_day)} />
        <Figure label="Dernière saisie" value={formatDate(time.last_entry)} />
        <Figure label="Saisies en brouillon" value={time.drafts} tone={time.drafts ? "warning" : undefined} />
      </section>

      <Section title="Heures par collaborateur et par semaine" count={people.length}
        description={`Rouge : jour ouvré passé sans saisie · orange : journée incomplète (< ${time.capacity_day} h). Capacité : ${time.capacity_week} h par semaine.`}>
        {people.length === 0 ? <EmptyLine>Aucune saisie sur la période.</EmptyLine> : (
          <Table caption="Heures par collaborateur et par semaine" minWidth="min-w-[760px]"
            head={["Collaborateur", ...time.weeks.map((w) => w.label), "Total", "Occupation", "Sans saisie", "Incomplètes", "Brouillons"]}>
            {people.map((p) => (
              <tr key={p.user_id}>
                <Td className="font-medium">{p.name}</Td>
                {time.weeks.map((w) => <Td key={w.key} className="whitespace-nowrap tabular-nums">{p.weeks[w.key] ? formatHours(p.weeks[w.key]) : "—"}</Td>)}
                <Td className="whitespace-nowrap font-semibold tabular-nums">{formatHours(p.hours)}</Td>
                <Td className="tabular-nums">{percent(p.occupation)}</Td>
                <Td className={cn("tabular-nums", p.days_missing > 0 && "font-semibold text-destructive")}>{p.days_missing}</Td>
                <Td className={cn("tabular-nums", p.days_partial > 0 && "text-warning")}>{p.days_partial}</Td>
                <Td className={cn("tabular-nums", p.drafts > 0 && "text-warning")}>{p.drafts}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Section>

      {people.length > 0 && time.daily.length > 0 && (
        <Section title="Suivi quotidien" description="Heures saisies par jour (31 derniers jours de la période au plus).">
          <div className="-mx-1 overflow-x-auto px-1">
            <table className="w-full min-w-[640px] text-xs">
              <caption className="sr-only">Heures saisies par jour et par collaborateur</caption>
              <thead>
                <tr className="border-b text-left text-[11px] uppercase tracking-wide text-muted-foreground">
                  <th scope="col" className="px-2 py-2">Date</th>
                  {people.map((p) => <th key={p.user_id} scope="col" className="px-2 py-2 text-center font-semibold">{p.name}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y">
                {time.daily.map((d) => (
                  <tr key={d.date} className={cn(!d.workday && "text-muted-foreground")}>
                    <th scope="row" className="whitespace-nowrap px-2 py-1.5 text-left font-medium">{d.weekday} {formatDate(d.date)}</th>
                    {people.map((p) => {
                      const hours = d.hours[String(p.user_id)] ?? 0;
                      const tone = !d.workday || !d.elapsed ? "" : hours === 0 ? "bg-destructive/10 text-destructive"
                        : hours < time.capacity_day ? "bg-warning/15 text-warning" : "bg-success/15 text-success";
                      return <td key={p.user_id} className={cn("px-2 py-1.5 text-center tabular-nums", tone)}>{hours ? hours.toLocaleString("fr-FR") : "·"}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </div>
  );
}
