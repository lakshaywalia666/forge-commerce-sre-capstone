import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import net from "node:net";
import {
  baseURL,
  build,
  compose,
  configuration,
  goBinary,
  initialize,
  run,
  startAPI,
  stopAPI,
  waitReady,
} from "./commerce-runtime.mjs";

const mode = process.argv[2] || "start";
if (!["start", "verify", "stop", "status"].includes(mode)) {
  console.log(
    "Usage: commerce.cmd [start|verify|stop|status]\nstart: database + API; Ctrl+C stops API\nverify: real database integration and restart checks\nstop: stop database, preserving its named volume",
  );
  process.exit(mode === "--help" ? 0 : 1);
}

async function requireFreePort() {
  await new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", () =>
      reject(
        new Error(
          "Port 8081 is already in use. Stop the running commerce API before starting or verifying.",
        ),
      ),
    );
    server.listen(8081, "127.0.0.1", () => server.close(resolve));
  });
}

async function request(route, options = {}) {
  const response = await fetch(baseURL + route, {
    ...options,
    signal: AbortSignal.timeout(12000),
  });
  return { status: response.status, body: await response.json() };
}

async function main() {
  const config = configuration();
  if (mode === "stop") {
    await compose(config, ["stop", "db"]);
    console.log(
      "Database stopped. Orders and inventory remain in forge-commerce-pgdata.",
    );
    return;
  }
  if (mode === "status") {
    await compose(config, ["ps"]);
    return;
  }
  await requireFreePort();
  console.log("Starting the local PostgreSQL database…");
  await compose(config, ["up", "-d", "--wait", "--wait-timeout", "90", "db"]);
  console.log("Building commerce API and migration tool…");
  const binaries = await build();
  await initialize(config, binaries);

  let api;
  if (mode === "start") {
    let stopping = false;
    const stop = async () => {
      if (stopping) return;
      stopping = true;
      await stopAPI(api);
    };
    process.on("SIGINT", stop);
    process.on("SIGTERM", stop);
    api = startAPI(config, binaries, randomUUID());
    console.log(
      `\nProducts: ${baseURL}/api/v1/products\nOrders:   ${baseURL}/api/v1/orders\nSynthetic data; orders reserve real local stock. Prices are in paise (INR).\nCtrl+C stops the API. Run commerce.cmd stop to stop PostgreSQL; its data is preserved.\n`,
    );
    const exit = await api.finished;
    process.off("SIGINT", stop);
    process.off("SIGTERM", stop);
    if (!stopping && exit !== 0)
      throw new Error("Commerce API stopped unexpectedly.");
    return;
  }

  let databaseStarted = true;
  const cleanup = async () => {
    await stopAPI(api);
    if (databaseStarted) {
      databaseStarted = false;
      await compose(config, ["stop", "db"]);
    }
  };
  const interrupt = () => {
    cleanup().finally(() => process.exit(130));
  };
  process.once("SIGINT", interrupt);
  process.once("SIGTERM", interrupt);
  try {
    console.log(
      "\nRunning Go unit and real PostgreSQL integration tests in a temporary test database…",
    );
    await run(goBinary(), ["test", "-count=1", "-v", "./..."], {
      env: {
        ...process.env,
        COMMERCE_TEST_ADMIN_DATABASE_URL: config.adminURL,
        COMMERCE_APP_PASSWORD: config.appPassword,
      },
    });

    let instanceID = randomUUID();
    api = startAPI(config, binaries, instanceID);
    await waitReady(api, instanceID);
    const products = await request("/api/v1/products");
    assert.equal(products.status, 200);
    const product = products.body.products.find((item) => item.available > 0);
    assert.ok(
      product,
      "Restart smoke test needs one seeded product in stock. Existing orders are never reset.",
    );
    const key = "restart-" + randomUUID();
    const payload = {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify({
        items: [{ product_id: product.id, quantity: 1 }],
      }),
    };
    const created = await request("/api/v1/orders", payload);
    assert.equal(created.status, 201);
    const order = created.body.order;
    await stopAPI(api);
    instanceID = randomUUID();
    api = startAPI(config, binaries, instanceID);
    await waitReady(api, instanceID);
    const afterAPI = await request("/api/v1/orders/" + order.id);
    assert.deepEqual(afterAPI.body.order, order);
    console.log("PASS: order survives API process restart.");

    // Keep the API process alive during a real dependency outage. Liveness
    // must remain healthy while readiness and order writes report failure.
    await compose(config, ["stop", "db"]);
    assert.equal((await request("/healthz")).status, 200);
    assert.equal((await request("/readyz")).status, 503);
    assert.equal((await request("/api/v1/orders", payload)).status, 503);
    await compose(config, ["up", "-d", "--wait", "--wait-timeout", "90", "db"]);
    await waitReady(api, instanceID);
    const afterOutage = await request("/api/v1/orders", payload);
    assert.equal(afterOutage.status, 200);
    assert.deepEqual(afterOutage.body.order, order);
    console.log(
      "PASS: liveness stays up during a database outage; readiness and writes fail, then recover without an API restart.",
    );

    await stopAPI(api);
    await compose(config, [
      "up",
      "-d",
      "--force-recreate",
      "--wait",
      "--wait-timeout",
      "90",
      "db",
    ]);
    // Rerunning migrations and seed is intentionally safe for existing stock.
    await initialize(config, binaries);
    instanceID = randomUUID();
    api = startAPI(config, binaries, instanceID);
    await waitReady(api, instanceID);
    const afterDatabase = await request("/api/v1/orders/" + order.id);
    assert.deepEqual(afterDatabase.body.order, order);
    const replay = await request("/api/v1/orders", payload);
    assert.equal(replay.status, 200);
    assert.equal(replay.body.idempotency.replayed, true);
    assert.deepEqual(replay.body.order, order);
    const afterProducts = await request("/api/v1/products");
    assert.equal(
      afterProducts.body.products.find((item) => item.id === product.id)
        .available,
      product.available - 1,
    );
    console.log(
      "PASS: order, retry key and stock survive database container replacement.",
    );
    console.log(
      `Verification passed. Synthetic persistence evidence: order ${order.id}`,
    );
  } finally {
    process.off("SIGINT", interrupt);
    process.off("SIGTERM", interrupt);
    await cleanup();
  }
}

main().catch((error) => {
  console.error("Commerce: " + error.message);
  process.exitCode = 1;
});
