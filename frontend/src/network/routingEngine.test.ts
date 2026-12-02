import assert from "node:assert/strict";
import test from "node:test";
import {
  createInitialNetworkState,
  createSosOnDevice,
  stepNetworkRouting,
} from "./routingEngine.ts";

let seq = 0;
const nextId = () => `test-id-${++seq}`;

test("Scenario A: Citizen A offline -> Relay B online -> direct cloud sync from B; Relay C receives nothing", () => {
  let state = createInitialNetworkState();
  // Set Device B internet ON and backend reachable
  state.devices = state.devices.map((d) =>
    d.id === "node-b" ? { ...d, internetOnline: true, backendReachable: true } : d
  );

  state = createSosOnDevice(state, "node-a", nextId).nextState;

  // Step 1: Offline A forwards to B
  state = stepNetworkRouting(state, nextId).nextState;
  const nodeB1 = state.devices.find((d) => d.id === "node-b")!;
  const nodeC1 = state.devices.find((d) => d.id === "node-c")!;
  assert.equal(nodeB1.queue.length, 1);
  assert.equal(nodeC1.queue.length, 0);

  // Step 2: Online B syncs directly to cloud and MUST NOT forward to C
  state = stepNetworkRouting(state, nextId).nextState;
  const nodeB2 = state.devices.find((d) => d.id === "node-b")!;
  const nodeC2 = state.devices.find((d) => d.id === "node-c")!;
  assert.equal(state.cloudSynced.length, 1);
  assert.equal(nodeB2.queue[0].status, "CLOUD_SYNCED");
  assert.equal(nodeB2.lastDynamicRole, "GATEWAY");
  assert.equal(nodeC2.queue.length, 0);

  // Step 3: Additional Step-Hop still does NOT forward already cloud-synced message to C
  state = stepNetworkRouting(state, nextId).nextState;
  assert.equal(state.devices.find((d) => d.id === "node-c")!.queue.length, 0);
});

test("Scenario B: Citizen A offline -> Relay B has internet ON but backend unreachable -> fallback forwarding to Relay C", () => {
  let state = createInitialNetworkState();
  state.devices = state.devices.map((d) =>
    d.id === "node-b" ? { ...d, internetOnline: true, backendReachable: false } : d
  );

  state = createSosOnDevice(state, "node-a", nextId).nextState;
  state = stepNetworkRouting(state, nextId).nextState; // A -> B
  state = stepNetworkRouting(state, nextId).nextState; // B tries cloud (fails) -> falls back to C

  const nodeC = state.devices.find((d) => d.id === "node-c")!;
  assert.equal(state.cloudSynced.length, 0);
  assert.equal(nodeC.queue.length, 1);
  assert.equal(nodeC.queue[0].hop_count, 2);
  assert.ok(
    state.events.some((e) => e.eventType === "CLOUD_SYNC_FAILED_FALLBACK")
  );
});

test("Scenario C: Citizen A offline -> Relay B offline -> forwarding to Relay C", () => {
  let state = createInitialNetworkState();
  state = createSosOnDevice(state, "node-a", nextId).nextState;
  state = stepNetworkRouting(state, nextId).nextState; // A -> B
  state = stepNetworkRouting(state, nextId).nextState; // B -> C

  const nodeC = state.devices.find((d) => d.id === "node-c")!;
  assert.equal(nodeC.queue.length, 1);
  assert.deepEqual(nodeC.queue[0].hop_trace, ["node-a", "node-b", "node-c"]);
});

test("Scenario D: Relay B initially offline -> later gets internet -> queued message syncs to cloud", () => {
  let state = createInitialNetworkState();
  // Sever link B<->C so B holds the message locally while offline
  state.links = state.links.map((l) =>
    l.id === "link-bc" ? { ...l, connected: false } : l
  );

  state = createSosOnDevice(state, "node-a", nextId).nextState;
  state = stepNetworkRouting(state, nextId).nextState; // A -> B
  state = stepNetworkRouting(state, nextId).nextState; // B waits (offline, no peer)
  assert.equal(state.cloudSynced.length, 0);
  assert.equal(state.devices.find((d) => d.id === "node-b")!.queue[0].status, "QUEUED_LOCAL");

  // Later: Relay B regains internet
  state.devices = state.devices.map((d) =>
    d.id === "node-b" ? { ...d, internetOnline: true, backendReachable: true } : d
  );
  state = stepNetworkRouting(state, nextId, { syncOnly: true }).nextState;

  assert.equal(state.cloudSynced.length, 1);
  assert.equal(state.devices.find((d) => d.id === "node-b")!.queue[0].status, "CLOUD_SYNCED");
});

test("Scenario E: Duplicate message_id synced by two separate online peers -> cloud accepts only once", () => {
  let state = createInitialNetworkState();
  state.devices = state.devices.map((d) =>
    d.id === "node-b" || d.id === "node-d"
      ? { ...d, internetOnline: true, backendReachable: true }
      : d
  );
  const sharedUuid = "dup-uuid-1234";
  state = createSosOnDevice(state, "node-b", nextId, { messageId: sharedUuid }).nextState;
  state = createSosOnDevice(state, "node-d", nextId, { messageId: sharedUuid }).nextState;

  state = stepNetworkRouting(state, nextId, { syncOnly: true }).nextState;
  assert.equal(state.cloudSynced.length, 1);
  assert.ok(state.events.some((e) => e.eventType === "CLOUD_DEDUPLICATED"));
});

test("Scenario F: TTL exhausted -> forwarding stops cleanly", () => {
  let state = createInitialNetworkState();
  // ttlHops = 1: A -> B reaches hop 1/1; B cannot forward to C
  state = createSosOnDevice(state, "node-a", nextId, { ttlHops: 1 }).nextState;
  state = stepNetworkRouting(state, nextId).nextState; // A -> B (hop 1/1)
  state = stepNetworkRouting(state, nextId).nextState; // B checks TTL -> EXPIRED_TTL

  const nodeB = state.devices.find((d) => d.id === "node-b")!;
  const nodeC = state.devices.find((d) => d.id === "node-c")!;
  assert.equal(nodeB.queue[0].status, "EXPIRED_TTL");
  assert.equal(nodeC.queue.length, 0);
  assert.ok(state.events.some((e) => e.eventType === "TTL_EXPIRED"));
});
