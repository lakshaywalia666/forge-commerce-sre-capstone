import { describe, expect, it } from "vitest";
import { paymentResponse, parseSession, sessionKey } from "./domain";
import type { Attempt } from "./domain";
import { CheckoutSession } from "./session";

describe("payment workflow contract", () => {
  it("keeps a selected scenario with the exact uncertain checkout across reload", async () => {
    let saved: string | null = null;
    const storage = { getItem: () => saved, setItem: (_: string, value: string) => { saved = value; } };
    const sent: Attempt[] = [];
    const send = async (attempt: Attempt): Promise<never> => { sent.push(attempt); throw new Error("uncertain network"); };
    const id = "11111111-1111-4111-8111-111111111111";
    const product = { id, sku: "NOTE", name: "Note", unit_price_minor: 100, currency: "INR" as const, available: 5 };
    const session = new CheckoutSession(storage, send, () => "payment-retry-001");
    session.setQuantity(id, 1); session.setFakePayment("decline"); await session.checkout([product]);
    session.setFakePayment("approve");
    const reloaded = new CheckoutSession(storage, send); await reloaded.checkout([product]);
    expect(sent[0].fake_payment).toBe("decline"); expect(sent[1]).toEqual(sent[0]);
    const tampered = JSON.parse(saved!); tampered.fakePayment = "approve";
    expect(() => parseSession(JSON.stringify(tampered))).toThrow();
    expect(sessionKey).toBe("forge.supply.session.v1");
  });
  it("rejects mismatched, unknown and unbounded payment results", () => {
    const id = "11111111-1111-4111-8111-111111111111";
    const payment = { id, order_id: id, status: "succeeded", scenario: "approve", attempts: 1, updated_at: "2026-10-20T00:00:00Z" };
    expect(paymentResponse({ payment, simulated: true }, id)).toEqual(payment);
    expect(paymentResponse({ payment: null, simulated: true }, id)).toBeNull();
    for (const patch of [{ attempts: 6 }, { status: "paid" }, { order_id: "different" }, { scenario: "real_card" }]) expect(() => paymentResponse({ payment: { ...payment, ...patch }, simulated: true }, id)).toThrow();
    expect(() => paymentResponse({ payment, simulated: false }, id)).toThrow();
  });
});
