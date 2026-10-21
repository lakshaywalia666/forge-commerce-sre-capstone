import { describe, expect, it } from "vitest";
import {
  APIError,
  cartItems,
  cartTotal,
  orderResult,
  parseSession,
  sessionKey,
} from "./domain";
import type { Attempt, Order, Product } from "./domain";
import { CheckoutSession } from "./session";
import type { StorageLike } from "./session";

const product: Product = {
  id: "11111111-1111-4111-8111-111111111111",
  sku: "TEST-NOTEBOOK",
  name: "Lab notebook",
  unit_price_minor: 49900,
  currency: "INR",
  available: 20,
};
const products = [product];
const receipt = (attempt: Attempt): Order => ({
  id: "22222222-2222-4222-8222-222222222222",
  status: "reserved",
  currency: "INR",
  created_at: "2026-10-20T00:00:00Z",
  total_minor: attempt.items.reduce(
    (sum, item) => sum + item.quantity * 49900,
    0,
  ),
  items: attempt.items.map((item) => ({
    ...item,
    sku: product.sku,
    name: product.name,
    unit_price_minor: 49900,
    subtotal_minor: item.quantity * 49900,
  })),
});
class MemoryStorage implements StorageLike {
  value: string | null = null;
  writes = 0;
  failAt = Infinity;
  getItem() {
    return this.value;
  }
  setItem(_key: string, value: string) {
    this.writes++;
    if (this.writes >= this.failAt) throw new Error("quota");
    this.value = value;
  }
}

describe("durable checkout", () => {
  it("saves the exact key/cart before sending, blocks double clicks and cart edits in flight", async () => {
    const storage = new MemoryStorage();
    let calls = 0;
    let resolve!: (value: {
      order: Order;
      idempotency: { replayed: boolean };
    }) => void;
    const session = new CheckoutSession(
      storage,
      (attempt) => {
        calls++;
        expect(parseSession(storage.value).attempt).toEqual(attempt);
        return new Promise((done) => {
          resolve = done;
        });
      },
      () => "checkout-0001",
    );
    session.setQuantity(product.id, 2);
    const pending = session.checkout(products);
    session.setQuantity(product.id, 5);
    session.clearCart();
    await session.checkout(products);
    expect(calls).toBe(1);
    expect(session.getSnapshot().session.cart[0].quantity).toBe(2);
    resolve({
      order: receipt(session.getSnapshot().session.attempt!),
      idempotency: { replayed: false },
    });
    await pending;
    expect(session.getSnapshot().session.attempt).toBeNull();
    expect(session.getSnapshot().session.receipt?.total_minor).toBe(99800);
    expect(parseSession(storage.value).cart).toEqual([]);
  });

  it("recovers a committed order after a lost response and reload, with no second reservation", async () => {
    const storage = new MemoryStorage();
    const orders = new Map<string, Order>();
    let deductions = 0;
    const sent: Attempt[] = [];
    const transport = async (attempt: Attempt) => {
      sent.push(attempt);
      const existing = orders.get(attempt.key);
      if (existing) return { order: existing, idempotency: { replayed: true } };
      const order = receipt(attempt);
      orders.set(attempt.key, order);
      deductions++;
      throw new TypeError("response lost after commit");
    };
    const first = new CheckoutSession(
      storage,
      transport,
      () => "checkout-0002",
    );
    first.setQuantity(product.id, 1);
    await first.checkout(products);
    expect(first.getSnapshot().session.attempt?.key).toBe("checkout-0002");
    const reloaded = new CheckoutSession(
      storage,
      transport,
      () => "must-not-create-a-key",
    );
    expect(sent).toHaveLength(1); // Reload never auto-submits.
    reloaded.setQuantity(product.id, 3);
    await reloaded.checkout([{ ...product, available: 0 }]); // A replay must ignore current stock.
    expect(sent[1]).toEqual(sent[0]);
    expect(deductions).toBe(1);
    expect(reloaded.getSnapshot().replayed).toBe(true);
    expect(reloaded.getSnapshot().session.receipt?.id).toBe(
      orders.get("checkout-0002")?.id,
    );
    expect(reloaded.getSnapshot().session.cart).toEqual([]);
  });

  it("retains a key through outages but releases it after a definitive stock rejection", async () => {
    const storage = new MemoryStorage();
    let key = 0,
      mode = "outage";
    const sent: Attempt[] = [];
    const session = new CheckoutSession(
      storage,
      async (attempt) => {
        sent.push(attempt);
        if (mode === "outage")
          throw new APIError(503, "temporarily_unavailable", "Retry");
        if (mode === "stock")
          throw new APIError(409, "out_of_stock", "Only one available");
        return { order: receipt(attempt), idempotency: { replayed: false } };
      },
      () => `checkout-${++key}`,
    );
    session.setQuantity(product.id, 2);
    await session.checkout(products);
    mode = "stock";
    await session.checkout(products);
    expect(sent[0].key).toBe(sent[1].key);
    expect(session.getSnapshot().session.attempt).toBeNull();
    expect(session.getSnapshot().session.cart[0].quantity).toBe(2);
    session.setQuantity(product.id, 1);
    mode = "success";
    await session.checkout(products);
    expect(sent[2].key).not.toBe(sent[1].key);
  });

  it("sends no request if saving the initial attempt fails", async () => {
    const storage = new MemoryStorage();
    let calls = 0;
    const session = new CheckoutSession(storage, async (attempt) => {
      calls++;
      return { order: receipt(attempt), idempotency: { replayed: false } };
    });
    session.setQuantity(product.id, 1);
    storage.failAt = storage.writes + 1;
    await session.checkout(products);
    expect(calls).toBe(0);
    expect(session.getSnapshot().storageReady).toBe(false);
  });

  it("leaves the saved attempt recoverable if confirmation persistence fails", async () => {
    const storage = new MemoryStorage();
    const transport = async (attempt: Attempt) => ({
      order: receipt(attempt),
      idempotency: { replayed: true },
    });
    const session = new CheckoutSession(
      storage,
      transport,
      () => "checkout-0003",
    );
    session.setQuantity(product.id, 1);
    storage.failAt = storage.writes + 2; // Initial attempt saves, confirmation fails.
    await session.checkout(products);
    expect(parseSession(storage.value).attempt?.key).toBe("checkout-0003");
    storage.failAt = Infinity;
    const reloaded = new CheckoutSession(storage, transport);
    await reloaded.checkout(products);
    expect(reloaded.getSnapshot().session.attempt).toBeNull();
    expect(reloaded.getSnapshot().session.receipt).not.toBeNull();
  });

  it("keeps an attempt for malformed or mismatched success responses", async () => {
    const storage = new MemoryStorage();
    const session = new CheckoutSession(storage, async (attempt) => ({
      order: { ...receipt(attempt), total_minor: 1 },
      idempotency: { replayed: false },
    }));
    session.setQuantity(product.id, 1);
    await session.checkout(products);
    expect(session.getSnapshot().session.attempt).not.toBeNull();
    expect(session.getSnapshot().session.receipt).toBeNull();
  });

  it("pauses checkout on corrupted saved data instead of silently losing an attempt", async () => {
    const storage = new MemoryStorage();
    storage.value = '{"version":1,"attempt":';
    let calls = 0;
    const session = new CheckoutSession(storage, async (attempt) => {
      calls++;
      return { order: receipt(attempt), idempotency: { replayed: false } };
    });
    session.setQuantity(product.id, 1);
    await session.checkout(products);
    expect(calls).toBe(0);
    expect(session.getSnapshot().storageReady).toBe(false);
    expect(storage.value).toBe('{"version":1,"attempt":');
  });
});

describe("contract and cart rules", () => {
  it("uses integer paise and rejects invalid or inconsistent saved lines", () => {
    expect(cartTotal([{ product_id: product.id, quantity: 3 }], products)).toBe(
      149700,
    );
    expect(() =>
      cartItems([{ product_id: product.id, quantity: 101 }]),
    ).toThrow();
    expect(() =>
      cartItems([{ product_id: product.id, quantity: 1.5 }]),
    ).toThrow();
    expect(() =>
      cartItems([
        { product_id: product.id, quantity: 1 },
        { product_id: product.id, quantity: 1 },
      ]),
    ).toThrow();
    const attempt = {
      key: "checkout-0004",
      items: [{ product_id: product.id, quantity: 1 }],
    };
    expect(() =>
      orderResult(
        {
          order: { ...receipt(attempt), items: [] },
          idempotency: { replayed: false },
        },
        attempt.items,
      ),
    ).toThrow();
    const storage = new MemoryStorage();
    storage.setItem(
      sessionKey,
      JSON.stringify({
        version: 1,
        cart: attempt.items,
        attempt: {
          ...attempt,
          items: [{ product_id: product.id, quantity: 2 }],
        },
        receipt: null,
      }),
    );
    expect(() => parseSession(storage.value)).toThrow();
  });
});
