"use client";

import { useMemo, useState } from "react";
import { useAuth } from "@clerk/nextjs";

type Offer = Record<string, unknown> & { offer_id?: string; kind?: string };

function apiBaseUrl() {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");
}

async function sha256Hex(value: string): Promise<string> {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function money(value: unknown): string {
  if (typeof value === "number" && Number.isFinite(value)) return `$${value.toFixed(2)}`;
  if (typeof value === "string" && value.trim()) return value;
  return "Price unavailable";
}

function flightLabel(offer: Offer): string {
  const airlines = Array.isArray(offer.airlines) ? offer.airlines.filter((x) => typeof x === "string").join(", ") : "";
  const dep = asString(offer.departure) || asString(offer.departure_date);
  const arr = asString(offer.arrival) || asString(offer.return_date) || asString(offer.destination);
  const route = [asString(offer.origin), asString(offer.destination)].filter(Boolean).join(" → ");
  return [airlines || "Flight option", route, dep && arr ? `${dep} to ${arr}` : dep || arr].filter(Boolean).join(" · ");
}

function hotelLabel(offer: Offer): string {
  const name = asString(offer.name) || "Hotel option";
  const dates = [asString(offer.check_in_date), asString(offer.check_out_date)].filter(Boolean).join(" to ");
  return [name, dates].filter(Boolean).join(" · ");
}

function getErrorMessage(payload: unknown, fallback: string) {
  if (payload && typeof payload === "object" && "detail" in payload && typeof (payload as { detail?: unknown }).detail === "string") {
    return ((payload as { detail: string }).detail).slice(0, 300);
  }
  return fallback;
}

type Props = {
  sessionId: string;
  flightOffers?: Offer[];
  hotelOffers?: Offer[];
};

export function BookingPanel({ sessionId, flightOffers = [], hotelOffers = [] }: Props) {
  const { getToken } = useAuth();
  const [travelerName, setTravelerName] = useState("");
  const [email, setEmail] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  const hasOffers = flightOffers.length > 0 || hotelOffers.length > 0;
  const canSubmit = travelerName.trim().length > 1 && /.+@.+\..+/.test(email.trim());

  const items = useMemo(() => {
    const flights = flightOffers
      .filter((o) => typeof o.offer_id === "string" && o.offer_id)
      .slice(0, 3)
      .map((offer) => ({ type: "flight" as const, offer }));
    const hotels = hotelOffers
      .filter((o) => typeof o.offer_id === "string" && o.offer_id)
      .slice(0, 3)
      .map((offer) => ({ type: "hotel" as const, offer }));
    return [...flights, ...hotels];
  }, [flightOffers, hotelOffers]);

  async function book(type: "flight" | "hotel", offer: Offer) {
    const offerId = asString(offer.offer_id);
    if (!offerId) return;
    if (!canSubmit) {
      setMessage({ kind: "error", text: "Enter your full name and a valid email before booking." });
      return;
    }
    setBusyKey(`${type}:${offerId}`);
    setMessage(null);
    try {
      const token = await getToken();
      if (!token) throw new Error("Your session has expired. Sign in again to continue.");
      const idempotencyKey = await sha256Hex(`${sessionId}:${type}:${offerId}`);
      const endpoint = type === "flight" ? "/api/flights/bookings/demo" : "/api/hotels/bookings/demo";
      const payload =
        type === "flight"
          ? {
              session_id: sessionId,
              offer_id: offerId,
              passenger: { full_name: travelerName.trim(), email: email.trim() },
              contact_email: email.trim(),
              offer_snapshot: { ...offer, kind: "flight", offer_id: offerId },
            }
          : {
              session_id: sessionId,
              offer_id: offerId,
              guest: { full_name: travelerName.trim(), email: email.trim() },
              contact_email: email.trim(),
              offer_snapshot: { ...offer, kind: "hotel", offer_id: offerId },
            };

      const response = await fetch(`${apiBaseUrl()}${endpoint}`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
          "Idempotency-Key": idempotencyKey,
        },
        body: JSON.stringify(payload),
      });
      const body: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(getErrorMessage(body, `Booking failed (error ${response.status}).`));
      }
      const ref =
        body && typeof body === "object" && typeof (body as { reference_code?: unknown }).reference_code === "string"
          ? (body as { reference_code: string }).reference_code
          : "confirmed";
      setMessage({
        kind: "success",
        text: `${type === "flight" ? "Flight" : "Hotel"} demo booking confirmed (${ref}). A confirmation email will be sent if email is configured.`,
      });
    } catch (e) {
      setMessage({ kind: "error", text: e instanceof Error ? e.message : "Booking failed. Please try again." });
    } finally {
      setBusyKey(null);
    }
  }

  if (!hasOffers) return null;

  return (
    <div className="liquid-glass rounded-2xl p-5">
      <p className="text-xs font-semibold uppercase tracking-wider text-mist mb-1">Book (demo)</p>
      <p className="text-[11px] text-mist mb-4">Showing top options (up to 3 per category). Demo bookings use verified offer snapshots. No real payment is taken.</p>

      <div className="space-y-3 mb-4">
        <label className="block">
          <span className="text-[11px] text-mist block mb-1">Traveler full name</span>
          <input
            className="w-full rounded-lg glass-input px-3 py-2 text-xs"
            value={travelerName}
            onChange={(e) => setTravelerName(e.target.value)}
            placeholder="Full name"
            autoComplete="name"
          />
        </label>
        <label className="block">
          <span className="text-[11px] text-mist block mb-1">Email</span>
          <input
            className="w-full rounded-lg glass-input px-3 py-2 text-xs"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            autoComplete="email"
            inputMode="email"
          />
        </label>
      </div>

      <div className="space-y-3">
        {items.map(({ type, offer }) => {
          const offerId = asString(offer.offer_id);
          const key = `${type}:${offerId}`;
          const busy = busyKey === key;
          return (
            <div key={key} className="bg-obsidian/60 border border-white/10 rounded-xl p-3">
              <p className="text-xs font-semibold text-chalk mb-1">{type === "flight" ? "Flight" : "Hotel"}</p>
              <p className="text-[11px] text-mist mb-2">{type === "flight" ? flightLabel(offer) : hotelLabel(offer)}</p>
              <div className="flex items-center justify-between gap-3">
                <span className="text-xs text-seaglass font-semibold">
                  {type === "flight" ? money(offer.price) : money(offer.total_rate ?? offer.total_price ?? offer.price_per_night)}
                </span>
                <button
                  type="button"
                  disabled={busy || !canSubmit}
                  onClick={() => void book(type, offer)}
                  className="text-xs font-semibold bg-copper hover:bg-copperdark disabled:opacity-50 text-white px-3 py-1.5 rounded-full transition-colors focus-ring"
                >
                  {busy ? "Booking..." : `Book ${type === "flight" ? "flight" : "hotel"} (demo)`}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {message && (
        <p
          className={`mt-4 text-xs rounded-lg px-3 py-2 border ${message.kind === "success" ? "text-seaglass bg-seaglass/10 border-seaglass/30" : "text-red-200 bg-red-500/15 border-red-400/30"}`}
          role={message.kind === "error" ? "alert" : "status"}
        >
          {message.text}
        </p>
      )}
    </div>
  );
}
