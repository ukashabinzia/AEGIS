import { Link } from "react-router-dom";
import {
  ArrowRight,
  Lock,
  Monitor,
  Network,
  ShieldAlert,
  Smartphone,
} from "lucide-react";

export function LandingPage() {
  return (
    <div className="min-h-screen text-slate-100">
      {/* Header */}
      <header className="border-b border-slate-800/70 bg-navy-950/75 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-red-500/40 bg-red-500/15 text-red-400">
              <ShieldAlert className="h-5 w-5" />
            </div>
            <div>
              <span className="text-base font-bold tracking-wider text-white">AEGIS</span>
              <span className="ml-2 hidden text-xs text-slate-400 sm:inline">
                Autonomous Emergency Grid &amp; Intelligence System
              </span>
            </div>
          </div>
          <nav className="flex items-center gap-2.5">
            <Link
              to="/network-lab"
              className="rounded-xl border border-slate-700/80 px-3 py-2 text-xs font-semibold text-slate-200 transition hover:border-sky-500/50 hover:bg-slate-800/60"
            >
              Network Lab
            </Link>
            <Link
              to="/citizen"
              className="rounded-xl border border-slate-700/80 px-3 py-2 text-xs font-semibold text-slate-200 transition hover:border-red-500/50 hover:bg-slate-800/60"
            >
              Citizen Portal
            </Link>
            <Link
              to="/admin"
              className="rounded-xl bg-red-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-red-500"
            >
              Command Centre
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-16 sm:py-24">
        {/* Hero */}
        <section className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-widest text-red-400">
            Autonomous Emergency Grid &amp; Intelligence System
          </p>
          <h1 className="mt-3 text-4xl font-extrabold tracking-tight text-white sm:text-5xl">
            When Networks Fail, <span className="text-red-400">We Don&apos;t.</span>
          </h1>
          <p className="mt-5 text-base leading-relaxed text-slate-300 sm:text-lg">
            AEGIS connects offline-resilient emergency reporting, automated multi-agent triage and
            reconciliation, and human-supervised rescue coordination across desktop command,
            mobile citizen, and peer-to-peer network environments.
          </p>
        </section>

        {/* Three Distinct Destinations */}
        <section className="mt-14 grid gap-6 lg:grid-cols-3">
          {/* 1. Admin Command Centre */}
          <div className="glass-panel flex flex-col justify-between rounded-2xl p-6 transition hover:border-slate-500/50">
            <div>
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-[11px] font-semibold text-sky-300">
                  <Monitor className="h-3.5 w-3.5" /> Desktop Operations
                </span>
                <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                  <Lock className="h-3 w-3" /> Auth Required
                </span>
              </div>
              <h2 className="mt-4 text-xl font-bold text-white">Admin Command Centre</h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-300">
                Live operational map, automated five-agent triage &amp; escalation overview,
                weather monitoring, and human-approved rescue team assignments.
              </p>
            </div>
            <Link
              to="/admin"
              className="mt-7 inline-flex items-center justify-center gap-2 rounded-xl bg-slate-100 px-4 py-3 text-sm font-bold text-navy-950 transition hover:bg-white"
            >
              Open Command Centre <ArrowRight className="h-4 w-4" />
            </Link>
          </div>

          {/* 2. Citizen Emergency Portal */}
          <div className="glass-panel flex flex-col justify-between rounded-2xl border-red-500/25 p-6 transition hover:border-red-500/50">
            <div>
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/30 bg-red-500/10 px-2.5 py-1 text-[11px] font-semibold text-red-300">
                  <Smartphone className="h-3.5 w-3.5" /> Mobile PWA
                </span>
                <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                  <Lock className="h-3 w-3" /> Auth + SOS Fallback
                </span>
              </div>
              <h2 className="mt-4 text-xl font-bold text-white">Citizen Emergency Portal</h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-300">
                High-contrast mobile SOS and incident reporting, local safety alerts, private report
                status tracking, and automatic offline synchronization.
              </p>
            </div>
            <Link
              to="/citizen"
              className="mt-7 inline-flex items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-3 text-sm font-bold text-white transition hover:bg-red-500"
            >
              Open Citizen Portal <ArrowRight className="h-4 w-4" />
            </Link>
          </div>

          {/* 3. Public AEGIS Network Lab */}
          <div className="glass-panel flex flex-col justify-between rounded-2xl border-emerald-500/20 p-6 transition hover:border-emerald-500/45">
            <div>
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300">
                  <Network className="h-3.5 w-3.5" /> Interactive Simulator
                </span>
                <span className="text-[11px] font-semibold text-emerald-300">Public Access</span>
              </div>
              <h2 className="mt-4 text-xl font-bold text-white">AEGIS Network Lab</h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-300">
                Test offline store-and-forward delivery, hop TTL, deduplication, ACKs, and gateway
                recovery across virtual nodes — no login required.
              </p>
            </div>
            <Link
              to="/network-lab"
              className="mt-7 inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-4 py-3 text-sm font-bold text-emerald-200 transition hover:bg-emerald-500/25"
            >
              Launch Network Lab <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </section>
      </main>
    </div>
  );
}
