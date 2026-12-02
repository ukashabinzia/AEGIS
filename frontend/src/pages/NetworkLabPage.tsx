import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  CloudOff,
  CloudUpload,
  Link2,
  Link2Off,
  Network,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  Server,
  ShieldAlert,
  StepForward,
  Wifi,
  WifiOff,
} from "lucide-react";
import { aegisApi } from "../api/aegisApi";
import type { NetworkTelemetryItem } from "../api/types";
import { generateUuid } from "../offline/db";
import {
  createInitialNetworkState,
  createSosOnDevice,
  stepNetworkRouting,
  type NetworkSimState,
  type SimEnvelope,
} from "../network/routingEngine";

export function NetworkLabPage() {
  const [sim, setSim] = useState<NetworkSimState>(createInitialNetworkState);
  const [inspectedMsg, setInspectedMsg] = useState<SimEnvelope | null>(null);
  const [autoStep, setAutoStep] = useState(false);

  const [telemetryTab, setTelemetryTab] = useState<"SIMULATION" | "LIVE_DEVICE">("SIMULATION");
  const [liveEvents, setLiveEvents] = useState<NetworkTelemetryItem[]>([]);

  function postSimTelemetry(
    deviceId: string,
    eventType: string,
    detail: string,
    messageId?: string
  ) {
    aegisApi
      .postNetworkTelemetry({
        event_scope: "SIMULATION",
        device_id: deviceId,
        message_id: messageId || "",
        event_type: eventType,
        detail,
      })
      .catch(() => {});
  }

  useEffect(() => {
    aegisApi
      .listNetworkTelemetry("LIVE_DEVICE")
      .then((res) => setLiveEvents(res.results))
      .catch(() => {});
  }, [telemetryTab]);

  function toggleInternet(deviceId: string) {
    setSim((prev) => {
      const target = prev.devices.find((d) => d.id === deviceId);
      const nextOnline = target ? !target.internetOnline : false;
      const detail = `${target?.label || deviceId} internet set to ${nextOnline ? "ONLINE" : "OFFLINE"}.`;
      const evType = nextOnline ? "INTERNET_RESTORED" : "INTERNET_LOST";
      postSimTelemetry(deviceId, evType, detail);
      return {
        ...prev,
        devices: prev.devices.map((d) =>
          d.id === deviceId ? { ...d, internetOnline: nextOnline } : d
        ),
        events: [
          {
            id: generateUuid(),
            timestamp: new Date().toLocaleTimeString(),
            scope: "SIMULATION" as const,
            deviceId,
            eventType: evType,
            detail,
          },
          ...prev.events,
        ].slice(0, 80),
      };
    });
  }

  function toggleBackendReachable(deviceId: string) {
    setSim((prev) => {
      const target = prev.devices.find((d) => d.id === deviceId);
      const nextReachable = target ? !target.backendReachable : true;
      const detail = `${target?.label || deviceId} AEGIS backend reachability set to ${nextReachable ? "REACHABLE" : "UNREACHABLE"}.`;
      const evType = nextReachable ? "BACKEND_REACHABLE" : "BACKEND_UNREACHABLE";
      postSimTelemetry(deviceId, evType, detail);
      return {
        ...prev,
        devices: prev.devices.map((d) =>
          d.id === deviceId ? { ...d, backendReachable: nextReachable } : d
        ),
        events: [
          {
            id: generateUuid(),
            timestamp: new Date().toLocaleTimeString(),
            scope: "SIMULATION" as const,
            deviceId,
            eventType: evType,
            detail,
          },
          ...prev.events,
        ].slice(0, 80),
      };
    });
  }

  function toggleLink(linkId: string) {
    setSim((prev) => {
      const target = prev.links.find((l) => l.id === linkId);
      const nextConn = target ? !target.connected : true;
      const evType = nextConn ? "PEER_LINK_CONNECTED" : "PEER_LINK_SEVERED";
      const detail = `P2P link ${target?.from} ↔ ${target?.to} ${nextConn ? "CONNECTED" : "SEVERED"}.`;
      if (target) postSimTelemetry(target.from, evType, detail);
      return {
        ...prev,
        links: prev.links.map((l) => (l.id === linkId ? { ...l, connected: nextConn } : l)),
        events: [
          {
            id: generateUuid(),
            timestamp: new Date().toLocaleTimeString(),
            scope: "SIMULATION" as const,
            deviceId: target?.from || "link",
            eventType: evType,
            detail,
          },
          ...prev.events,
        ].slice(0, 80),
      };
    });
  }

  function handleSendSos(originId: string) {
    setSim((prev) => {
      const { nextState, envelope, newEvents } = createSosOnDevice(
        prev,
        originId,
        generateUuid
      );
      setInspectedMsg(envelope);
      newEvents.forEach((ev) =>
        postSimTelemetry(ev.deviceId, ev.eventType, ev.detail, ev.messageId)
      );
      return nextState;
    });
  }

  function handleStep(syncOnly = false) {
    setSim((prev) => {
      const { nextState, newEvents, lastTouched } = stepNetworkRouting(
        prev,
        generateUuid,
        { syncOnly }
      );
      if (lastTouched) setInspectedMsg(lastTouched);
      newEvents.forEach((ev) =>
        postSimTelemetry(ev.deviceId, ev.eventType, ev.detail, ev.messageId)
      );
      return nextState;
    });
  }

  useEffect(() => {
    if (!autoStep) return;
    const id = window.setInterval(() => handleStep(false), 1400);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStep]);

  function resetLab() {
    setAutoStep(false);
    setSim(createInitialNetworkState());
    setInspectedMsg(null);
  }

  return (
    <div className="min-h-screen text-slate-100">
      {/* Header */}
      <header className="border-b border-slate-800/70 bg-navy-950/75 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div className="flex items-center gap-3">
            <Link
              to="/"
              className="rounded-lg border border-slate-700 p-2 text-slate-400 hover:text-white"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-emerald-500/40 bg-emerald-500/15 text-emerald-300">
              <Network className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold text-white">
                AEGIS Network Lab — Dynamic Gateway &amp; DTN Simulator
              </h1>
              <p className="text-xs text-slate-400">
                Every node dynamically evaluates Internet + Backend reachability before forwarding ·
                SIMULATION isolated from live incidents
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => handleStep(false)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-sky-500"
            >
              <StepForward className="h-3.5 w-3.5" /> Step Routing
            </button>
            <button
              onClick={() => handleStep(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-xs font-bold text-emerald-200 hover:bg-emerald-500/25"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Sync Online Nodes
            </button>
            <button
              onClick={() => setAutoStep((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-bold ${
                autoStep
                  ? "border-sky-400 bg-sky-500/20 text-sky-200"
                  : "border-slate-700 bg-navy-900 text-slate-200"
              }`}
            >
              <Play className="h-3.5 w-3.5" /> {autoStep ? "Running..." : "Auto"}
            </button>
            <button
              onClick={resetLab}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-navy-900 px-3 py-2 text-xs font-semibold text-slate-300 hover:text-white"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-6 py-6">
        {/* Dynamic Virtual Nodes Grid */}
        <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {sim.devices.map((dev) => (
            <div key={dev.id} className="glass-panel flex flex-col justify-between rounded-2xl p-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-white">{dev.label}</span>
                  <span
                    className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                      dev.lastDynamicRole === "GATEWAY"
                        ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                        : dev.lastDynamicRole === "ORIGIN"
                        ? "border-red-500/40 bg-red-500/15 text-red-300"
                        : dev.lastDynamicRole === "RELAY"
                        ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                        : "border-slate-700 text-slate-400"
                    }`}
                  >
                    {dev.lastDynamicRole}
                  </span>
                </div>

                {/* Connectivity Controls */}
                <div className="mt-3 space-y-2">
                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      onClick={() => toggleInternet(dev.id)}
                      className={`inline-flex items-center justify-center gap-1 rounded-lg border px-2 py-1.5 text-[11px] font-bold transition ${
                        dev.internetOnline
                          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                          : "border-red-500/40 bg-red-500/15 text-red-300"
                      }`}
                    >
                      {dev.internetOnline ? (
                        <Wifi className="h-3.5 w-3.5" />
                      ) : (
                        <WifiOff className="h-3.5 w-3.5" />
                      )}
                      Net: {dev.internetOnline ? "ON" : "OFF"}
                    </button>

                    <button
                      onClick={() => toggleBackendReachable(dev.id)}
                      className={`inline-flex items-center justify-center gap-1 rounded-lg border px-2 py-1.5 text-[11px] font-bold transition ${
                        dev.backendReachable
                          ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                          : "border-amber-500/40 bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {dev.backendReachable ? (
                        <Server className="h-3.5 w-3.5" />
                      ) : (
                        <CloudOff className="h-3.5 w-3.5" />
                      )}
                      API: {dev.backendReachable ? "OK" : "DOWN"}
                    </button>
                  </div>

                  <button
                    onClick={() => handleSendSos(dev.id)}
                    className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-red-600 py-1.5 text-[11px] font-bold text-white hover:bg-red-500"
                  >
                    <AlertTriangle className="h-3 w-3" /> Trigger SOS on {dev.id}
                  </button>
                </div>

                {/* Device Queue */}
                <div className="mt-3 border-t border-slate-800 pt-2.5">
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Local Queue ({dev.queue.length})</span>
                    <span>Seen: {dev.seenIds.length}</span>
                  </div>
                  <div className="mt-2 space-y-1.5">
                    {dev.queue.length === 0 ? (
                      <p className="text-[11px] text-slate-500">Queue empty</p>
                    ) : (
                      dev.queue.slice(0, 4).map((m) => (
                        <button
                          key={m.message_id}
                          onClick={() => setInspectedMsg(m)}
                          className="w-full rounded-lg border border-slate-800 bg-navy-950/80 p-2 text-left text-[11px] hover:border-sky-500/50"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-mono text-sky-300">
                              {m.message_id.slice(0, 8)}
                            </span>
                            <span
                              className={`font-semibold ${
                                m.status === "CLOUD_SYNCED"
                                  ? "text-emerald-300"
                                  : m.status === "EXPIRED_TTL"
                                  ? "text-red-300"
                                  : "text-amber-300"
                              }`}
                            >
                              {m.status}
                            </span>
                          </div>
                          <div className="mt-0.5 text-[10px] text-slate-400">
                            Hops: {m.hop_count}/{m.ttl_hops} · Retries: {m.retry_count}
                          </div>
                        </button>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </section>

        {/* Peer Links + Cloud Synced Deliveries */}
        <section className="grid gap-6 lg:grid-cols-12">
          <div className="glass-panel rounded-2xl p-4 lg:col-span-7">
            <h2 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-300">
              <Radio className="h-4 w-4 text-sky-400" /> Peer-to-Peer Links (Click to Interrupt /
              Restore)
            </h2>
            <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
              {sim.links.map((l) => (
                <button
                  key={l.id}
                  onClick={() => toggleLink(l.id)}
                  className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-xs font-semibold transition ${
                    l.connected
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                      : "border-slate-700 bg-navy-950/70 text-slate-400"
                  }`}
                >
                  <span className="font-mono text-[11px]">
                    {l.from} ↔ {l.to}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    {l.connected ? (
                      <Link2 className="h-3.5 w-3.5" />
                    ) : (
                      <Link2Off className="h-3.5 w-3.5" />
                    )}
                    {l.connected ? "Connected" : "Severed"}
                  </span>
                </button>
              ))}
            </div>
          </div>

          <div className="glass-panel rounded-2xl p-4 lg:col-span-5">
            <h2 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-300">
              <CloudUpload className="h-4 w-4" /> Simulated Cloud Deliveries ({sim.cloudSynced.length})
            </h2>
            <p className="mt-1 text-[11px] text-slate-400">
              Any internet-connected node with reachable backend syncs directly and stops forwarding.
            </p>
            <div className="mt-2.5 space-y-1.5">
              {sim.cloudSynced.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No messages synced yet. Try turning Device B&apos;s Net ON, triggering SOS on
                  Device A, and clicking &ldquo;Step Routing&rdquo; twice!
                </p>
              ) : (
                sim.cloudSynced.slice(0, 4).map((m) => (
                  <button
                    key={m.message_id}
                    onClick={() => setInspectedMsg(m)}
                    className="flex w-full items-center justify-between rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200"
                  >
                    <span className="font-mono">{m.message_id.slice(0, 8)}</span>
                    <span>
                      Gateway: {m.hop_trace[m.hop_trace.length - 1]} ({m.hop_count} hop)
                    </span>
                  </button>
                ))
              )}
            </div>
          </div>
        </section>

        {/* Message Inspector + Event Timeline */}
        <section className="grid gap-6 lg:grid-cols-12">
          <div className="glass-panel rounded-2xl p-4 lg:col-span-5">
            <h2 className="border-b border-slate-800 pb-2.5 text-xs font-bold uppercase tracking-wider text-slate-300">
              Envelope Inspector (Route Rationale &amp; Protocol)
            </h2>
            {inspectedMsg ? (
              <div className="mt-3 space-y-2.5">
                <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-2.5 text-xs text-sky-200">
                  <strong>Why this route was chosen:</strong> {inspectedMsg.last_route_reason}
                </div>
                <pre className="max-h-60 overflow-auto rounded-xl border border-slate-800 bg-navy-950 p-3 font-mono text-[11px] text-slate-200">
                  {JSON.stringify(inspectedMsg, null, 2)}
                </pre>
              </div>
            ) : (
              <p className="py-10 text-center text-xs text-slate-500">
                Click any queued or synced envelope to inspect its JSON protocol fields and routing
                decision rationale.
              </p>
            )}
          </div>

          <div className="glass-panel rounded-2xl p-4 lg:col-span-7">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Routing Event Timeline
              </h2>
              <div className="flex gap-1.5 text-[11px]">
                <button
                  onClick={() => setTelemetryTab("SIMULATION")}
                  className={`rounded-lg px-2.5 py-1 font-semibold ${
                    telemetryTab === "SIMULATION"
                      ? "bg-sky-600 text-white"
                      : "bg-navy-950 text-slate-400"
                  }`}
                >
                  SIMULATION ({sim.events.length})
                </button>
                <button
                  onClick={() => setTelemetryTab("LIVE_DEVICE")}
                  className={`rounded-lg px-2.5 py-1 font-semibold ${
                    telemetryTab === "LIVE_DEVICE"
                      ? "bg-emerald-600 text-white"
                      : "bg-navy-950 text-slate-400"
                  }`}
                >
                  LIVE_DEVICE ({liveEvents.length})
                </button>
              </div>
            </div>

            <div className="mt-3 max-h-72 space-y-1.5 overflow-y-auto pr-1 text-xs">
              {telemetryTab === "SIMULATION" ? (
                sim.events.length === 0 ? (
                  <p className="py-8 text-center text-slate-500">
                    Trigger an SOS on Device A and click &ldquo;Step Routing&rdquo; to observe
                    dynamic gateway selection and peer fallback.
                  </p>
                ) : (
                  sim.events.map((ev) => (
                    <div
                      key={ev.id}
                      className="flex items-start justify-between gap-2 rounded-lg border border-slate-800 bg-navy-950/70 px-3 py-2"
                    >
                      <div>
                        <span className="font-mono text-[11px] font-bold text-sky-300">
                          [{ev.eventType}]
                        </span>{" "}
                        <span className="text-slate-200">{ev.detail}</span>
                      </div>
                      <span className="shrink-0 font-mono text-[10px] text-slate-500">
                        {ev.timestamp}
                      </span>
                    </div>
                  ))
                )
              ) : liveEvents.length === 0 ? (
                <p className="py-8 text-center text-slate-500">
                  No LIVE_DEVICE telemetry events received from physical Android devices yet.
                </p>
              ) : (
                liveEvents.map((ev) => (
                  <div
                    key={ev.id}
                    className="flex items-start justify-between gap-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-3 py-2"
                  >
                    <div>
                      <span className="font-mono text-[11px] font-bold text-emerald-300">
                        [LIVE · {ev.device_id}] {ev.event_type}
                      </span>{" "}
                      <span className="text-slate-200">{ev.detail}</span>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-slate-400">
                      {new Date(ev.created_at).toLocaleTimeString()}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>

        <div className="flex items-center justify-center gap-2 text-xs text-slate-500">
          <ShieldAlert className="h-3.5 w-3.5 text-red-400" />
          AEGIS-DTN-1.0 · Dynamic Gateway-First Routing Policy shared with native Android app
        </div>
      </main>
    </div>
  );
}
