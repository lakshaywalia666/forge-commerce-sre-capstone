import {
  cartItems,
  cartProblem,
  definitiveFailure,
  emptySession,
  orderResult,
  parseSession,
  sessionKey,
  fakePayments,
} from "./domain";
import type { Attempt, FakePayment, OrderResult, Product, Session } from "./domain";

export type StorageLike = Pick<Storage, "getItem" | "setItem">;
type State = {
  session: Session;
  busy: boolean;
  storageReady: boolean;
  message: string;
  replayed: boolean;
};
type Transport = (attempt: Attempt) => Promise<OrderResult>;

// Persist the key and exact cart together BEFORE sending a write. An unknown
// outcome freezes that attempt until an explicit retry resolves it.
export class CheckoutSession {
  private state: State = {
    session: emptySession(),
    busy: false,
    storageReady: true,
    message: "",
    replayed: false,
  };
  private listeners = new Set<() => void>();
  constructor(
    private storage: StorageLike | null,
    private transport: Transport,
    private newKey = () => "supply-" + crypto.randomUUID(),
  ) {
    try {
      if (!storage) throw new Error("Session storage unavailable.");
      this.state = {
        ...this.state,
        session: parseSession(storage.getItem(sessionKey)),
      };
    } catch {
      this.state = {
        ...this.state,
        storageReady: false,
        message:
          "Saved session unavailable. Checkout is paused to protect any unfinished order. Enable session storage or restore this tab's saved data before reloading.",
      };
    }
  }
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  private update(patch: Partial<State>) {
    this.state = { ...this.state, ...patch };
    for (const listener of this.listeners) listener();
  }
  private save(session: Session) {
    if (!this.state.storageReady || !this.storage) return false;
    try {
      this.storage.setItem(sessionKey, JSON.stringify(session));
    } catch {
      this.update({
        storageReady: false,
        message:
          "Could not save this checkout in your tab. No new order will be sent. Enable session storage and reload to recover any saved checkout.",
      });
      return false;
    }
    this.update({ session });
    return true;
  }
  setQuantity(id: string, quantity: number) {
    if (
      this.state.busy ||
      this.state.session.attempt ||
      !Number.isInteger(quantity) ||
      quantity < 0 ||
      quantity > 100
    )
      return;
    const cart = this.state.session.cart.filter(
      (item) => item.product_id !== id,
    );
    if (quantity) cart.push({ product_id: id, quantity });
    if (cart.length > 20) {
      this.update({
        message: "A kit can contain up to 20 different products.",
      });
      return;
    }
    try {
      if (this.save({ ...this.state.session, cart: cartItems(cart) }))
        this.update({ message: "" });
    } catch {
      this.update({ message: "This item could not be added." });
    }
  }
  clearCart() {
    if (this.state.busy || this.state.session.attempt) return;
    if (this.save({ ...this.state.session, cart: [] }))
      this.update({ message: "" });
  }
  setFakePayment(value: FakePayment) {
    if (this.state.busy || this.state.session.attempt || !fakePayments.includes(value)) return;
    this.save({ ...this.state.session, fakePayment: value });
  }
  async checkout(products: Product[]) {
    if (this.state.busy || !this.state.storageReady) return;
    let attempt = this.state.session.attempt;
    if (!attempt) {
      const problem = cartProblem(this.state.session.cart, products);
      if (problem) {
        this.update({ message: problem });
        return;
      }
      attempt = {
        key: this.newKey(),
        items: this.state.session.cart.map((item) => ({ ...item })),
        fake_payment: this.state.session.fakePayment ?? "approve",
      };
      if (!this.save({ ...this.state.session, attempt })) return;
    }
    this.update({ busy: true, message: "" });
    try {
      const result = orderResult(
        await this.transport(structuredClone(attempt)),
        attempt.items,
      );
      // If this write fails, the previous saved attempt remains recoverable.
      if (
        this.save({
          ...this.state.session,
          cart: [],
          attempt: null,
          receipt: result.order,
        })
      ) {
        this.update({ replayed: result.idempotency.replayed });
      }
    } catch (error) {
      if (definitiveFailure(error)) {
        if (this.save({ ...this.state.session, attempt: null }))
          this.update({ message: (error as Error).message });
      } else {
        this.update({
          message:
            "We couldn't confirm the result. Your saved checkout is locked. Retry this same checkout to recover your order without reserving twice.",
        });
      }
    } finally {
      this.update({ busy: false });
    }
  }
}
