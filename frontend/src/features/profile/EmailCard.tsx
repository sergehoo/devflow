import { useQueryClient } from "@tanstack/react-query";
import { Clock, Mail } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";
import { meQueryKey } from "@/features/auth/api";
import { WidgetHeader } from "@/features/dashboard/widgets";
import { ApiError } from "@/services/api";
import type { Me } from "@/types/auth";
import { useCancelEmailChange, useRequestEmailChange } from "./api";

/** Message de l'API : `{ email: [...] }` (refus) ou `{ detail }`. */
function errorText(error: Error): string {
  const messages = error instanceof ApiError ? (error.data as { email?: string[] } | null)?.email : undefined;
  return messages?.join(" ") ?? error.message;
}

/** Résultat du lien de confirmation (`?email=`, posé par Django), en haut de page pour rester visible. */
export function EmailChangeResult({ me }: { me: Me }) {
  const result = useSearchParams()[0].get("email");
  if (result === "failed") {
    return (
      <p role="alert" className="rounded-2xl border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
        La nouvelle adresse n'a pas pu être confirmée, car elle n'est plus disponible. Votre adresse reste {me.email}.
      </p>
    );
  }
  if (result === "confirmed" && !me.pending_email) {
    return <p role="status" className="rounded-2xl border border-success/30 bg-success/5 p-4 text-sm">Votre adresse e-mail est confirmée : {me.email}.</p>;
  }
  return null;
}

/** Adresse e-mail du compte : une nouvelle adresse n'est effective qu'après confirmation par lien. */
export function EmailCard({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const request = useRequestEmailChange();
  const cancel = useCancelEmailChange();
  const pending = me.pending_email;
  const busy = request.isPending || cancel.isPending;

  // Le lien s'ouvre souvent dans un autre onglet : l'état est relu au retour sur celui-ci.
  useEffect(() => {
    if (!pending) return;
    const refresh = () => void qc.invalidateQueries({ queryKey: meQueryKey });
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [pending, qc]);

  const send = (address: string) => {
    setError("");
    if (params.has("email")) setParams({}, { replace: true }); // résultat d'une demande précédente
    request.mutate(address, {
      onSuccess: ({ outcome, message }) => {
        setEmail("");
        if (outcome === "throttled") toast.warning(message);
        else toast.success(message);
      },
      onError: (e) => setError(errorText(e)),
    });
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) send(email.trim());
    else setError("Adresse e-mail invalide.");
  };

  const onCancel = () => {
    setError("");
    cancel.mutate(undefined, {
      onSuccess: () => toast.success("Demande annulée : votre adresse ne change pas."),
      onError: (e) => setError(errorText(e)),
    });
  };

  return (
    <Card className="p-5 sm:p-6">
      <WidgetHeader title={<span className="inline-flex items-center gap-2"><Mail className="size-4" aria-hidden="true" />Adresse e-mail</span>} />
      <p className="mt-4 text-xs font-semibold text-muted-foreground">Adresse actuelle</p>
      <p className="break-all text-sm font-medium">{me.email || "—"}</p>

      {pending ? (
        <div className="mt-4 rounded-2xl border border-warning/40 bg-warning/5 p-4">
          <div role="status">
            <p className="flex items-center gap-2 text-sm font-semibold text-warning"><Clock className="size-4 shrink-0" aria-hidden="true" />Confirmation en attente</p>
            <p className="mt-1.5 text-sm">
              Ouvrez le lien envoyé à <strong className="break-all">{pending}</strong> pour confirmer cette adresse.
              D'ici là, votre adresse actuelle reste utilisée pour la connexion et les notifications.
            </p>
          </div>
          {error && <p role="alert" className="mt-2 text-xs text-destructive">{error}</p>}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => send(pending)}>Renvoyer le lien</Button>
            <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={onCancel}>Annuler la demande</Button>
          </div>
        </div>
      ) : (
        <form onSubmit={onSubmit} noValidate className="mt-4 space-y-3">
          <Field id="new-email" label="Nouvelle adresse" error={error} hint="Un lien de confirmation sera envoyé à cette adresse.">
            <Input id="new-email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
                   aria-invalid={Boolean(error)} aria-describedby={error ? "new-email-error" : undefined} />
          </Field>
          <div className="flex justify-end">
            <Button type="submit" disabled={busy}>{request.isPending ? "Envoi…" : "Envoyer le lien"}</Button>
          </div>
        </form>
      )}
    </Card>
  );
}
