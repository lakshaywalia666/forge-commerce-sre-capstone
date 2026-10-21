import { APIError, orderResult, parseOrder, productsResponse, paymentResponse } from "./domain";
import type { Attempt, Order } from "./domain";

async function request(
  route: string,
  options: RequestInit = {},
): Promise<unknown> {
  const response = await fetch(route, {
    ...options,
    cache: "no-store",
    signal: AbortSignal.timeout(12_000),
  });
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new Error("The service returned an unreadable response.");
  }
  if (!response.ok) {
    const error = body as {
      error?: { code?: unknown; message?: unknown };
    } | null;
    if (
      error?.error &&
      typeof error.error.code === "string" &&
      typeof error.error.message === "string"
    ) {
      throw new APIError(
        response.status,
        error.error.code,
        error.error.message,
      );
    }
    throw new Error("The service is unavailable.");
  }
  return body;
}
export async function getProducts() {
  return productsResponse(await request("/api/v1/products"));
}
export async function createOrder(attempt: Attempt) {
  const value = await request("/api/v1/orders", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": attempt.key,
    },
    body: JSON.stringify({ items: attempt.items, fake_payment: attempt.fake_payment }),
  });
  return orderResult(value, attempt.items);
}
export async function getPayment(id: string) {
  return paymentResponse(await request("/api/v1/orders/"+encodeURIComponent(id)+"/payment"),id);
}
export async function getOrder(id: string): Promise<Order> {
  const value = (await request("/api/v1/orders/" + encodeURIComponent(id))) as {
    order?: unknown;
  };
  const order = parseOrder(value?.order);
  if (order.id.toLowerCase() !== id.toLowerCase())
    throw new Error("The returned order ID does not match.");
  return order;
}
