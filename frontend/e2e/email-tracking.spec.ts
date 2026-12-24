import { mkdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { inboundMail, login, openTicket, rawMail, reply, sentMails } from "./helpers";

/**
 * Suivi public d'une demande reçue par e-mail : accusé de réception → page /support/suivi/
 * → échanges, pièces jointes et réponse sans compte → fiche de l'agent.
 */
test.describe.configure({ mode: "serial" });

const SHOTS = process.env.E2E_SHOTS ?? path.resolve(path.dirname(fileURLToPath(import.meta.url)), ".state", "shots");
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
const access = { url: "", reference: "", code: "", path: "" };
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });

async function consult(page: Page, code: string) {
  await page.getByLabel("Référence").fill(access.reference);
  await page.getByLabel("Code de suivi").fill(code);
  await page.getByRole("button", { name: "Consulter" }).click();
}

test("l'accusé de réception donne la référence, le lien et le code", async ({ page, request }) => {
  mkdirSync(SHOTS, { recursive: true });
  const received = await inboundMail(request, rawMail({ from: "suivi@acme.test", subject: "Imprimante du hall en panne", body: "Plus rien ne sort depuis ce matin." }));
  expect(received.status()).toBe(202);
  const ack = sentMails().find((m) => m.includes("suivi@acme.test") && m.includes("/support/suivi/"))!;
  access.url = /https?:\S+\/support\/suivi\//.exec(ack)![0];
  access.code = /Code de suivi : (\S+)/.exec(ack)![1]!;
  access.reference = /\[(TCK-\d+)\]/.exec(ack)![1]!;

  await login(page, "pm");
  access.path = await openTicket(page, "Imprimante du hall", "Imprimante du hall en panne");
  await reply(page, "Un technicien passe a 14 h.");
  await reply(page, "Prevoir un remplacement complet", true);
});

test("le déclarant suit sa demande et répond sans compte", async ({ browser, page }) => {
  const visitor = await (await browser.newContext()).newPage();
  await visitor.goto(access.url);
  await shot(visitor, "suivi-1-acces");
  await consult(visitor, "mauvais-code");
  await expect(visitor.getByRole("alert")).toContainText("incorrect");
  await shot(visitor, "suivi-2-refus");
  await consult(visitor, access.code);
  await expect(visitor.getByRole("heading", { name: /Imprimante du hall en panne/ })).toBeVisible();
  await expect(visitor.getByText("Un technicien passe a 14 h.")).toBeVisible();
  await expect(visitor.getByText("remplacement complet")).toHaveCount(0);  // note interne
  expect(visitor.url()).toBe(access.url);  // ni référence ni code dans l'adresse

  await visitor.getByLabel("Votre réponse").fill("Merci, voici la photo.");
  await visitor.getByLabel(/Pièces jointes/).setInputFiles({ name: "photo du hall.png", mimeType: "image/png", buffer: PNG });
  await visitor.getByRole("button", { name: "Envoyer ma réponse" }).click();
  await expect(visitor.getByRole("status")).toContainText("Votre réponse a été envoyée");
  await expect(visitor.getByText("Merci, voici la photo.")).toBeVisible();
  const download = visitor.waitForEvent("download");
  await visitor.getByRole("button", { name: /Télécharger photo du hall\.png/ }).click();
  expect((await download).suggestedFilename()).toBe("photo du hall.png");
  await shot(visitor, "suivi-3-echanges");
  await visitor.setViewportSize({ width: 375, height: 812 });
  await shot(visitor, "suivi-4-mobile");
  expect(await visitor.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await visitor.context().close();

  await login(page, "pm");
  await page.goto(access.path);
  await expect(page.getByText("Merci, voici la photo.")).toBeVisible();
  await expect(page.getByText("photo du hall.png").first()).toBeVisible();
  await shot(page, "suivi-5-fiche-agent");
});
