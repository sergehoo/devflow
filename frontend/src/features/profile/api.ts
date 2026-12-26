import { useMutation, useQueryClient } from "@tanstack/react-query";
import { meQueryKey } from "@/features/auth/api";
import { api } from "@/services/api";
import type { Me } from "@/types/auth";

export type EmailChangeOutcome = "sent" | "throttled" | "changed";

/** Demande un changement d'adresse ; redemander l'adresse en attente renvoie le lien. */
export function useRequestEmailChange() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (email: string) =>
      api<{ me: Me; outcome: EmailChangeOutcome; message: string }>("auth/email/", { method: "POST", body: { email } }),
    onSuccess: ({ me }) => queryClient.setQueryData(meQueryKey, me),
    // Un envoi en échec laisse la demande en attente côté serveur : on relit l'état réel.
    onError: () => queryClient.invalidateQueries({ queryKey: meQueryKey }),
  });
}

export function useCancelEmailChange() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ me: Me }>("auth/email/", { method: "DELETE" }),
    onSuccess: ({ me }) => queryClient.setQueryData(meQueryKey, me),
  });
}
