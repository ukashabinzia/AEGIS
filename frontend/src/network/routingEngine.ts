/**
 * Shared AEGIS-DTN-1.0 Dynamic Gateway-First Routing Engine (TypeScript).
 *
 * Mirrors the exact routing policy implemented in native Android (`NearbyRelayManager.kt`
 * + `BackendSyncClient.kt`):
 *  1. Validate & deduplicate message_id; check TTL/expiry.
 *  2. Dynamically evaluate device connectivity (internetOnline + backendReachable).
 *  3. If internet is ON and backend is reachable -> sync directly to cloud (CLOUD_SYNCED),
 *     deduplicate on cloud, and HALT further peer forwarding.
 *  4. If internet is ON but backend is unreachable -> retain message, record failure, and
 *     fall back to peer forwarding.
 *  5. If offline (or cloud sync failed) -> forward to connected unseen peers (preferring
 *     gateway-capable peers), increment hop_count, update hop_trace, emit RELAY_ACK.
 *  6. If no route exists -> keep queued locally and increment retry_count.
 */

export type EnvelopeStatus =
  | "QUEUED_LOCAL"
  | "RELAYED_ACKED"
  | "CLOUD_SYNCED"
  | "EXPIRED_TTL";

export type DynamicNodeRole = "STANDBY" | "ORIGIN" | "RELAY" | "GATEWAY";

export interface SimEnvelope {
  message_id: string;
  origin_device_id: string;
  message_type: "SOS_REPORT";
  priority: "CRITICAL" | "HIGH";
  created_at_utc: string;
  expires_at_utc: string;
  hop_count: number;
  ttl_hops: number;
  hop_trace: string[];
  status: EnvelopeStatus;
  retry_count: number;
  last_route_reason: string;
  payload: {
    incident_type: string;
    description: string;
    latitude: number;
    longitude: number;
  };
}

export interface SimDevice {
  id: string;
  label: string;
  internetOnline: boolean;
  backendReachable: boolean;
  lastDynamicRole: DynamicNodeRole;
  queue: SimEnvelope[];
  seenIds: string[];
  ackedIds: string[];
}

export interface SimPeerLink {
  id: string;
  from: string;
  to: string;
  connected: boolean;
}

export interface SimEvent {
  id: string;
  timestamp: string;
  scope: "SIMULATION";
  deviceId: string;
  eventType: string;
  detail: string;
  messageId?: string;
}

export interface NetworkSimState {
  devices: SimDevice[];
  links: SimPeerLink[];
  cloudSynced: SimEnvelope[];
  events: SimEvent[];
}

function makeEvent(
  idGen: () => string,
  deviceId: string,
  eventType: string,
  detail: string,
  messageId?: string
): SimEvent {
  return {
    id: idGen(),
    timestamp: new Date().toLocaleTimeString(),
    scope: "SIMULATION",
    deviceId,
    eventType,
    detail,
    messageId,
  };
}

export function createInitialNetworkState(): NetworkSimState {
  return {
    devices: [
      {
        id: "node-a",
        label: "Device A (Citizen)",
        internetOnline: false,
        backendReachable: true,
        lastDynamicRole: "STANDBY",
        queue: [],
        seenIds: [],
        ackedIds: [],
      },
      {
        id: "node-b",
        label: "Device B (Nearby Phone)",
        internetOnline: false,
        backendReachable: true,
        lastDynamicRole: "STANDBY",
        queue: [],
        seenIds: [],
        ackedIds: [],
      },
      {
        id: "node-c",
        label: "Device C (Responder Phone)",
        internetOnline: false,
        backendReachable: true,
        lastDynamicRole: "STANDBY",
        queue: [],
        seenIds: [],
        ackedIds: [],
      },
      {
        id: "node-d",
        label: "Device D (Edge Device)",
        internetOnline: true,
        backendReachable: true,
        lastDynamicRole: "STANDBY",
        queue: [],
        seenIds: [],
        ackedIds: [],
      },
    ],
    links: [
      { id: "link-ab", from: "node-a", to: "node-b", connected: true },
      { id: "link-bc", from: "node-b", to: "node-c", connected: true },
      { id: "link-cd", from: "node-c", to: "node-d", connected: false },
      { id: "link-bd", from: "node-b", to: "node-d", connected: false },
    ],
    cloudSynced: [],
    events: [],
  };
}

export function createSosOnDevice(
  state: NetworkSimState,
  originId: string,
  idGen: () => string,
  options?: { ttlHops?: number; description?: string; messageId?: string }
): { nextState: NetworkSimState; envelope: SimEnvelope; newEvents: SimEvent[] } {
  const now = new Date();
  const expires = new Date(now.getTime() + 72 * 3600 * 1000);
  const msgId = options?.messageId || idGen();
  const ttl = options?.ttlHops ?? 4;

  const envelope: SimEnvelope = {
    message_id: msgId,
    origin_device_id: originId,
    message_type: "SOS_REPORT",
    priority: "CRITICAL",
    created_at_utc: now.toISOString(),
    expires_at_utc: expires.toISOString(),
    hop_count: 0,
    ttl_hops: ttl,
    hop_trace: [originId],
    status: "QUEUED_LOCAL",
    retry_count: 0,
    last_route_reason: "Created locally on origin device; awaiting gateway or peer routing.",
    payload: {
      incident_type: "FLOOD",
      description:
        options?.description || "Simulated offline SOS: flash flood blocking exit road.",
      latitude: 33.6884,
      longitude: 73.0355,
    },
  };

  const newEvents = [
    makeEvent(
      idGen,
      originId,
      "SOS_CREATED",
      `Created AEGIS-DTN-1.0 envelope ${msgId.slice(0, 8)} (TTL=${ttl}) on ${originId}.`,
      msgId
    ),
  ];

  const devices = state.devices.map((d) =>
    d.id === originId
      ? {
          ...d,
          lastDynamicRole: "ORIGIN" as DynamicNodeRole,
          queue: [envelope, ...d.queue],
          seenIds: d.seenIds.includes(msgId) ? d.seenIds : [...d.seenIds, msgId],
        }
      : d
  );

  return {
    nextState: {
      ...state,
      devices,
      events: [...newEvents, ...state.events].slice(0, 80),
    },
    envelope,
    newEvents,
  };
}

/**
 * Execute exactly ONE deterministic routing decision round across currently queued messages.
 * Snapshots pending work before mutating peer queues so messages advance one clear decision
 * per Step-Hop (never bypassing a newly reached device's own gateway check).
 */
export function stepNetworkRouting(
  state: NetworkSimState,
  idGen: () => string,
  options?: { syncOnly?: boolean }
): { nextState: NetworkSimState; newEvents: SimEvent[]; lastTouched: SimEnvelope | null } {
  const nextMap = new Map<string, SimDevice>(
    state.devices.map((d) => [
      d.id,
      {
        ...d,
        queue: d.queue.map((m) => ({ ...m, hop_trace: [...m.hop_trace] })),
        seenIds: [...d.seenIds],
        ackedIds: [...d.ackedIds],
      },
    ])
  );

  const nextCloud = [...state.cloudSynced];
  const cloudIds = new Set(nextCloud.map((m) => m.message_id));
  const newEvents: SimEvent[] = [];
  let lastTouched: SimEnvelope | null = null;

  // Snapshot work items existing at the START of this step
  const workItems: Array<{ deviceId: string; messageId: string }> = [];
  for (const dev of state.devices) {
    for (const msg of dev.queue) {
      if (msg.status === "QUEUED_LOCAL") {
        workItems.push({ deviceId: dev.id, messageId: msg.message_id });
      }
    }
  }

  const activeLinks = state.links.filter((l) => l.connected);

  for (const item of workItems) {
    const dev = nextMap.get(item.deviceId);
    if (!dev) continue;
    const msgIdx = dev.queue.findIndex((m) => m.message_id === item.messageId);
    if (msgIdx === -1) continue;

    const msg = dev.queue[msgIdx];
    if (msg.status !== "QUEUED_LOCAL") continue;

    // 1. Dynamic Gateway Check FIRST: if device has internet, attempt direct cloud sync!
    if (dev.internetOnline) {
      if (dev.backendReachable) {
        const isDuplicateOnCloud = cloudIds.has(msg.message_id);
        const syncedMsg: SimEnvelope = {
          ...msg,
          status: "CLOUD_SYNCED",
          last_route_reason: isDuplicateOnCloud
            ? `Direct cloud sync from ${dev.label}: backend deduplicated already-accepted UUID (SERVER_ACK). Halted further forwarding.`
            : `Direct cloud sync succeeded from ${dev.label} (internet=ON, backend=REACHABLE) after ${msg.hop_count} hop(s). Halted further peer forwarding.`,
        };
        dev.queue[msgIdx] = syncedMsg;
        dev.lastDynamicRole = "GATEWAY";
        if (!dev.ackedIds.includes(msg.message_id)) {
          dev.ackedIds.push(msg.message_id);
        }

        if (!isDuplicateOnCloud) {
          cloudIds.add(msg.message_id);
          nextCloud.unshift(syncedMsg);
          newEvents.push(
            makeEvent(
              idGen,
              dev.id,
              "CLOUD_SYNC_SUCCESS",
              syncedMsg.last_route_reason,
              msg.message_id
            )
          );
        } else {
          newEvents.push(
            makeEvent(
              idGen,
              dev.id,
              "CLOUD_DEDUPLICATED",
              syncedMsg.last_route_reason,
              msg.message_id
            )
          );
        }
        lastTouched = syncedMsg;
        // CRITICAL: Never forward an already cloud-synced message to another relay!
        continue;
      } else {
        // Internet is ON, but AEGIS backend is unreachable -> record failure and fall back to peer forwarding
        msg.retry_count += 1;
        msg.last_route_reason = `${dev.label} has internet ON, but AEGIS backend is UNREACHABLE; retaining message and attempting peer fallback.`;
        newEvents.push(
          makeEvent(
            idGen,
            dev.id,
            "CLOUD_SYNC_FAILED_FALLBACK",
            msg.last_route_reason,
            msg.message_id
          )
        );
      }
    }

    if (options?.syncOnly) {
      continue;
    }

    // 2. Check TTL before peer forwarding
    if (msg.hop_count >= msg.ttl_hops) {
      const expired: SimEnvelope = {
        ...msg,
        status: "EXPIRED_TTL",
        last_route_reason: `TTL exhausted (${msg.hop_count}/${msg.ttl_hops}) on ${dev.label}; forwarding halted.`,
      };
      dev.queue[msgIdx] = expired;
      newEvents.push(
        makeEvent(idGen, dev.id, "TTL_EXPIRED", expired.last_route_reason, msg.message_id)
      );
      lastTouched = expired;
      continue;
    }

    // 3. Peer Forwarding Fallback (preferring gateway-capable connected peers first)
    const neighborIds = activeLinks
      .filter((l) => l.from === dev.id || l.to === dev.id)
      .map((l) => (l.from === dev.id ? l.to : l.from));

    const eligiblePeers = neighborIds
      .map((id) => nextMap.get(id))
      .filter((p): p is SimDevice => Boolean(p))
      .filter(
        (p) => !p.seenIds.includes(msg.message_id) && !msg.hop_trace.includes(p.id)
      )
      .sort((a, b) => Number(b.internetOnline) - Number(a.internetOnline));

    if (eligiblePeers.length > 0) {
      // Forward to the highest-priority eligible peer (gateway-capable first)
      const targetPeer = eligiblePeers[0];
      const reason = dev.internetOnline
        ? `Fallback forwarded from ${dev.label} (backend unreachable) → ${targetPeer.label} (hop ${msg.hop_count + 1}/${msg.ttl_hops}).`
        : `Forwarded from offline ${dev.label} → ${targetPeer.label} (hop ${msg.hop_count + 1}/${msg.ttl_hops}${targetPeer.internetOnline ? ", gateway-capable peer preferred" : ""}).`;

      const relayed: SimEnvelope = {
        ...msg,
        hop_count: msg.hop_count + 1,
        hop_trace: [...msg.hop_trace, targetPeer.id],
        status: "QUEUED_LOCAL",
        last_route_reason: reason,
      };
      targetPeer.queue.unshift(relayed);
      targetPeer.seenIds.push(msg.message_id);
      targetPeer.lastDynamicRole = targetPeer.internetOnline ? "GATEWAY" : "RELAY";

      dev.queue[msgIdx] = {
        ...msg,
        status: "RELAYED_ACKED",
        last_route_reason: `${reason} RELAY_ACK received from ${targetPeer.label}.`,
      };
      if (dev.lastDynamicRole === "STANDBY") {
        dev.lastDynamicRole = "RELAY";
      }

      newEvents.push(
        makeEvent(
          idGen,
          dev.id,
          "PEER_FORWARD_RELAY_ACK",
          `${reason} RELAY_ACK confirmed.`,
          msg.message_id
        )
      );
      lastTouched = relayed;
    } else {
      // 4. Store-and-Wait
      const waiting: SimEnvelope = {
        ...msg,
        retry_count: msg.retry_count + 1,
        last_route_reason: `No reachable gateway or eligible unseen peer for ${dev.label}; retained in local queue (retry #${msg.retry_count + 1}).`,
      };
      dev.queue[msgIdx] = waiting;
      newEvents.push(
        makeEvent(
          idGen,
          dev.id,
          "QUEUED_AWAITING_ROUTE",
          waiting.last_route_reason,
          msg.message_id
        )
      );
      lastTouched = waiting;
    }
  }

  return {
    nextState: {
      devices: Array.from(nextMap.values()),
      links: state.links,
      cloudSynced: nextCloud,
      events: [...newEvents, ...state.events].slice(0, 80),
    },
    newEvents,
    lastTouched,
  };
}
