import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProfilePage } from "@/features/profile/ProfilePage";
import { ME, mockApi, renderPage } from "./utils";

const NEW = "alice.nouvelle@a.test";
const FORMS = { "forms/profile/": { fields: [] }, "forms/password/": { fields: [] } };
const calls = (spy: ReturnType<typeof mockApi>, method: string) => spy.mock.calls.filter(([, init]) => init?.method === method);

afterEach(() => vi.restoreAllMocks());

describe("Profil — changement d'adresse e-mail", () => {
  it("shows the pending confirmation while the current address stays displayed", async () => {
    const spy = mockApi({
      ...FORMS, "auth/me/": ME,
      "POST auth/email/": { me: { ...ME, pending_email: NEW }, outcome: "sent", message: "Lien envoyé." },
    });
    renderPage(<ProfilePage />, "/profile");
    expect(screen.queryByText("Confirmation en attente")).not.toBeInTheDocument();
    await userEvent.type(await screen.findByLabelText("Nouvelle adresse"), NEW);
    await userEvent.click(screen.getByRole("button", { name: "Envoyer le lien" }));

    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("Confirmation en attente");
    expect(status).toHaveTextContent(NEW);
    expect(screen.getByText(`Confirmation en attente : ${NEW}`)).toBeInTheDocument(); // rappel en haut de page
    expect(screen.getAllByText(ME.email).length).toBeGreaterThan(0);
    expect(screen.queryByLabelText("Nouvelle adresse")).not.toBeInTheDocument();
    expect(calls(spy, "POST")[0]![1]!.body).toBe(JSON.stringify({ email: NEW }));
  });

  it("resends the link or cancels the request", async () => {
    const spy = mockApi({
      ...FORMS, "auth/me/": { ...ME, pending_email: NEW },
      "POST auth/email/": { me: { ...ME, pending_email: NEW }, outcome: "throttled", message: "Attendez 3 minutes." },
      "DELETE auth/email/": { me: ME },
    });
    renderPage(<ProfilePage />, "/profile");
    await userEvent.click(await screen.findByRole("button", { name: "Renvoyer le lien" }));
    await waitFor(() => expect(calls(spy, "POST")).toHaveLength(1));
    expect(calls(spy, "POST")[0]![1]!.body).toBe(JSON.stringify({ email: NEW }));
    await userEvent.click(screen.getByRole("button", { name: "Annuler la demande" }));
    expect(await screen.findByLabelText("Nouvelle adresse")).toBeInTheDocument();
    expect(screen.queryByText("Confirmation en attente")).not.toBeInTheDocument();
  });

  it("shows why an address is refused", async () => {
    const message = "Cette adresse e-mail n'est pas disponible. Choisissez-en une autre.";
    const spy = mockApi({ ...FORMS, "auth/me/": ME });
    const fallback = spy.getMockImplementation()!;
    spy.mockImplementation(async (input, init) => init?.method === "POST"
      ? new Response(JSON.stringify({ email: [message] }), { status: 400, headers: { "content-type": "application/json" } })
      : fallback(input, init));
    renderPage(<ProfilePage />, "/profile");
    const input = await screen.findByLabelText("Nouvelle adresse");
    await userEvent.type(input, "bob");
    await userEvent.click(screen.getByRole("button", { name: "Envoyer le lien" }));
    expect(screen.getByText("Adresse e-mail invalide.")).toBeInTheDocument();
    expect(calls(spy, "POST")).toHaveLength(0);
    await userEvent.type(input, "@a.test");
    await userEvent.click(screen.getByRole("button", { name: "Envoyer le lien" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
  });

  it("reports the outcome of the confirmation link and refreshes on focus", async () => {
    mockApi({ ...FORMS, "auth/me/": { ...ME, email: NEW } });
    const { unmount } = renderPage(<ProfilePage />, "/profile?email=confirmed");
    expect(await screen.findByRole("status")).toHaveTextContent(`Votre adresse e-mail est confirmée : ${NEW}.`);
    unmount();
    renderPage(<ProfilePage />, "/profile?email=failed");
    expect(await screen.findByRole("alert")).toHaveTextContent("n'a pas pu être confirmée");
    vi.restoreAllMocks();

    let confirmed = false;
    mockApi({ ...FORMS, "auth/me/": () => (confirmed ? { ...ME, email: NEW } : { ...ME, pending_email: NEW }) });
    renderPage(<ProfilePage />, "/profile");
    await screen.findByText("Confirmation en attente");
    confirmed = true;
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(screen.queryByText("Confirmation en attente")).not.toBeInTheDocument());
  });
});
