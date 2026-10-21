export type Product = {
  id: string;
  sku: string;
  name: string;
  unit_price_minor: number;
  currency: "INR";
  available: number;
};
export type CartItem = { product_id: string; quantity: number };
export type OrderItem = Pick<Product, "sku" | "name" | "unit_price_minor"> &
  CartItem & { subtotal_minor: number };
export type Order = {
  id: string;
  status: "reserved" | "confirmed" | "payment_failed";
  currency: "INR";
  total_minor: number;
  created_at: string;
  items: OrderItem[];
};
export type FakePayment = "approve" | "decline" | "retry_once" | "always_fail";
export const fakePayments = ["approve", "decline", "retry_once", "always_fail"] as const;
export type Payment = { id: string; order_id: string; status: "pending" | "succeeded" | "declined" | "failed"; scenario: FakePayment; attempts: number; updated_at: string };
export type Attempt = { key: string; items: CartItem[]; fake_payment?: FakePayment };
export type Session = {
  version: 1;
  cart: CartItem[];
  attempt: Attempt | null;
  receipt: Order | null;
  fakePayment?: FakePayment;
};
export type OrderResult = { order: Order; idempotency: { replayed: boolean } };

export const sessionKey = "forge.supply.session.v1";
export const uuid =
  /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
const integer = (
  value: unknown,
  maximum = Number.MAX_SAFE_INTEGER,
): value is number =>
  typeof value === "number" &&
  Number.isSafeInteger(value) &&
  value >= 0 &&
  value <= maximum;
const record = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === "object" && !Array.isArray(value);
export const emptySession = (): Session => ({
  version: 1,
  cart: [],
  attempt: null,
  receipt: null,
});

export function cartItems(value: unknown): CartItem[] {
  if (!Array.isArray(value) || value.length > 20)
    throw new Error("Invalid saved cart.");
  const ids = new Set<string>();
  const items: CartItem[] = value.map((item: unknown) => {
    if (
      !record(item) ||
      typeof item.product_id !== "string" ||
      !uuid.test(item.product_id) ||
      !integer(item.quantity, 100) ||
      item.quantity === 0 ||
      ids.has(item.product_id.toLowerCase())
    ) {
      throw new Error("Invalid saved cart.");
    }
    ids.add(item.product_id.toLowerCase());
    return {
      product_id: item.product_id.toLowerCase(),
      quantity: item.quantity,
    };
  });
  return items.sort((a, b) => a.product_id.localeCompare(b.product_id));
}

export function productsResponse(value: unknown): Product[] {
  if (!record(value) || !Array.isArray(value.products))
    throw new Error("Invalid catalogue response.");
  const seen = new Set<string>();
  return value.products.map((product: unknown) => {
    if (
      !record(product) ||
      typeof product.id !== "string" ||
      !uuid.test(product.id) ||
      seen.has(product.id) ||
      typeof product.sku !== "string" ||
      typeof product.name !== "string" ||
      !integer(product.unit_price_minor, 1_000_000_000) ||
      product.currency !== "INR" ||
      !integer(product.available, 2_147_483_647)
    ) {
      throw new Error("Invalid catalogue response.");
    }
    seen.add(product.id);
    return product as Product;
  });
}

export function parseOrder(value: unknown): Order {
  if (
    !record(value) ||
    typeof value.id !== "string" ||
    !uuid.test(value.id) ||
    !["reserved", "confirmed", "payment_failed"].includes(String(value.status)) ||
    value.currency !== "INR" ||
    !integer(value.total_minor) ||
    typeof value.created_at !== "string" ||
    !Number.isFinite(Date.parse(value.created_at)) ||
    !Array.isArray(value.items) ||
    !value.items.length
  ) {
    throw new Error("Invalid order response.");
  }
  cartItems(value.items);
  let total = 0;
  for (const item of value.items) {
    if (
      !record(item) ||
      typeof item.sku !== "string" ||
      typeof item.name !== "string" ||
      item.currency !== undefined ||
      !integer(item.unit_price_minor, 1_000_000_000) ||
      !integer(item.subtotal_minor) ||
      item.subtotal_minor !== Number(item.quantity) * item.unit_price_minor
    )
      throw new Error("Invalid order line.");
    total += item.subtotal_minor;
  }
  if (total !== value.total_minor) throw new Error("Invalid order total.");
  return value as Order;
}

export function orderResult(value: unknown, items: CartItem[]): OrderResult {
  if (
    !record(value) ||
    !record(value.idempotency) ||
    typeof value.idempotency.replayed !== "boolean"
  )
    throw new Error("Invalid checkout response.");
  const order = parseOrder(value.order);
  if (order.status !== "reserved") throw new Error("Invalid reservation receipt.");
  if (
    JSON.stringify(cartItems(order.items)) !== JSON.stringify(cartItems(items))
  )
    throw new Error("Order does not match saved checkout.");
  return { order, idempotency: { replayed: value.idempotency.replayed } };
}

export function parseSession(raw: string | null): Session {
  if (raw === null) return emptySession();
  if (raw.length > 64_000) throw new Error("Saved session is too large.");
  const value: unknown = JSON.parse(raw);
  if (!record(value) || value.version !== 1)
    throw new Error("Unknown saved session.");
  const cart = cartItems(value.cart);
  const fakePayment = value.fakePayment ?? "approve";
  if (!fakePayments.includes(fakePayment as FakePayment)) throw new Error("Invalid saved payment scenario.");
  let attempt: Attempt | null = null;
  if (value.attempt !== null) {
    if (
      !record(value.attempt) ||
      typeof value.attempt.key !== "string" ||
      !/^[a-zA-Z0-9_-]{8,128}$/.test(value.attempt.key)
    )
      throw new Error("Invalid saved checkout.");
    attempt = { key: value.attempt.key, items: cartItems(value.attempt.items) };
    if (value.attempt.fake_payment !== undefined) {
      if (!fakePayments.includes(value.attempt.fake_payment as FakePayment) || value.attempt.fake_payment !== fakePayment) throw new Error("Saved payment scenario does not match checkout.");
      attempt.fake_payment = value.attempt.fake_payment as FakePayment;
    } else if (fakePayment !== "approve") throw new Error("Saved checkout has no matching payment scenario.");
    if (!cart.length || JSON.stringify(attempt.items) !== JSON.stringify(cart))
      throw new Error("Saved checkout does not match cart.");
  }
  return {
    version: 1,
    cart,
    attempt,
    receipt: value.receipt === null ? null : parseOrder(value.receipt),
    fakePayment: fakePayment as FakePayment,
  };
}

export function paymentResponse(value: unknown, orderId: string): Payment | null {
  if (!record(value) || value.simulated !== true || !("payment" in value)) throw new Error("Invalid payment response.");
  if (value.payment === null) return null;
  const p = value.payment;
  if (!record(p) || typeof p.id !== "string" || !uuid.test(p.id) || p.order_id !== orderId || !["pending","succeeded","declined","failed"].includes(String(p.status)) || !fakePayments.includes(p.scenario as FakePayment) || !integer(p.attempts,5) || typeof p.updated_at !== "string" || !Number.isFinite(Date.parse(p.updated_at))) throw new Error("Invalid payment response.");
  return p as Payment;
}

export function cartProblem(
  items: CartItem[],
  products: Product[],
): string | null {
  if (!items.length) return "Add something to your kit first.";
  for (const item of items) {
    const product = products.find((product) => product.id === item.product_id);
    if (!product)
      return "A saved item is no longer in the catalogue. Remove it before ordering.";
    if (item.quantity > product.available)
      return `${product.name}: only ${product.available} available. Update your quantity.`;
  }
  return null;
}

export function cartTotal(
  items: CartItem[],
  products: Product[],
): number | null {
  let total = 0;
  for (const item of items) {
    const product = products.find((product) => product.id === item.product_id);
    if (!product) return null;
    total += product.unit_price_minor * item.quantity;
  }
  return total;
}

export const money = (minor: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: minor % 100 ? 2 : 0,
  }).format(minor / 100);

export class APIError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}
export const definitiveFailure = (error: unknown) =>
  error instanceof APIError &&
  error.status >= 400 &&
  error.status < 500 &&
  [
    "out_of_stock",
    "not_found",
    "invalid_order",
    "invalid_key",
    "invalid_json",
    "json_required",
    "origin_rejected",
    "idempotency_conflict",
  ].includes(error.code);
