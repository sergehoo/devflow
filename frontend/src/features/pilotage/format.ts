/** Correspondances d'affichage du suivi (statuts du classeur, santé, actions, alertes) → couleurs du thème. */
import { severityTone, type Tone } from "@/features/projet/format";
import type { ActionStatusKey, HealthKey, StatusKey, TrackingAlert } from "./api";

export const STATUS_TONE: Record<StatusKey, Tone> = { en_cours: "info", suspendu: "warning", realise: "success", annule: "muted" };

/** Mêmes couleurs que la colonne « Santé » du classeur (vert, bleu, jaune, orange, rouge, gris). */
export const HEALTH_TONE: Record<HealthKey, Tone> = {
  done: "success", on_track: "info", soon: "warning", blocked: "warning", late: "danger", suspended: "muted", cancelled: "muted",
};
export const HEALTH_BAR: Record<HealthKey, string> = {
  done: "bg-success", on_track: "bg-info", soon: "bg-warning/70", blocked: "bg-warning", late: "bg-destructive",
  suspended: "bg-muted-foreground/50", cancelled: "bg-muted-foreground/25",
};

export const ACTION_TONE: Record<ActionStatusKey, Tone> = { done: "success", planned: "info", soon: "warning", late: "danger", unplanned: "muted" };

export const alertTone = (a: Pick<TrackingAlert, "kind" | "severity">): Tone =>
  a.kind === "DECISION" ? "primary" : a.kind === "BLOCKER" ? "danger" : a.kind === "DEPENDENCY" ? "warning" : severityTone(a.severity ?? "");

/** 0,82 → « 82 % » ; valeur absente → « — ». */
export const percent = (value: number | null | undefined) => (value == null ? "—" : `${Math.round(value * 100)} %`);
