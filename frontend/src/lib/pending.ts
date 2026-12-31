/**
 * Extension 05: submissions waiting for a connection.
 *
 * A confirmed report is first written to this device (localStorage, per user),
 * then sent. If the connection drops, it stays here and is retried when the
 * browser comes back online, every 20 seconds, and whenever a citizen page
 * opens. Every retry sends the SAME draft ID and Idempotency-Key, so the server
 * returns the same complaint: one grievance, one reference number.
 */
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, getToken } from "./api";
import type { Complaint } from "./types";

export interface PendingSubmission {
  draftId: string;
  key: string;
  payload: Record<string, unknown>;
  title: string;
  queuedAt: string;
  attempts: number;
  error?: string | null;
}

const EVENT = "sara-pending";
const storageKey = (user: string) => `sara.pending.${user}`;

export function newId(): string {
  const c: Crypto = globalThis.crypto;
  // Plain-http LAN addresses (phones on the same Wi-Fi) have no randomUUID.
  if (typeof c.randomUUID === "function" && window.isSecureContext) return c.randomUUID();
  const b = c.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

export function listPending(user: string): PendingSubmission[] {
  try {
    return JSON.parse(localStorage.getItem(storageKey(user)) || "[]") as PendingSubmission[];
  } catch {
    return [];
  }
}

function save(user: string, items: PendingSubmission[]) {
  try {
    localStorage.setItem(storageKey(user), JSON.stringify(items));
  } catch {
    /* storage full or blocked: the in-page copy still works until reload */
  }
}

function emit(detail: { draftId: string; complaint?: Complaint }) {
  window.dispatchEvent(new CustomEvent(EVENT, { detail }));
}

export function addPending(user: string, item: PendingSubmission) {
  save(user, [...listPending(user).filter((p) => p.draftId !== item.draftId), item]);
  emit({ draftId: item.draftId });
}

export function removePending(user: string, draftId: string) {
  save(user, listPending(user).filter((p) => p.draftId !== draftId));
  emit({ draftId });
}

function update(user: string, draftId: string, change: Partial<PendingSubmission>) {
  save(user, listPending(user).map((p) => (p.draftId === draftId ? { ...p, ...change } : p)));
}

export const isOffline = (e: unknown) => e instanceof ApiError && e.status === 0;

/** Send one submission. Throws ApiError status 0 when there is still no connection. */
export async function sendPending(user: string, item: PendingSubmission): Promise<Complaint> {
  update(user, item.draftId, { attempts: item.attempts + 1 });
  try {
    // Creating with the same ID is safe to repeat; a draft already submitted is left alone.
    const draft = await api.createDraft(item.draftId, item.payload);
    if (draft.status === "draft") await api.updateDraft(item.draftId, item.payload);
    let complaint: Complaint;
    try {
      complaint = await api.submitDraft(item.draftId, item.key);
    } catch (e) {
      // The chat preview behind this draft is older than 24 hours: make a fresh one and send again.
      if (e instanceof ApiError && e.status === 409 && /expired/i.test(e.message) && typeof item.payload.description === "string") {
        const fresh = await api.extract(item.payload.description);
        item = { ...item, payload: { ...item.payload, report_id: fresh.report_id } };
        await api.updateDraft(item.draftId, item.payload);
        complaint = await api.submitDraft(item.draftId, item.key);
      } else throw e;
    }
    removePending(user, item.draftId);
    emit({ draftId: item.draftId, complaint });
    return complaint;
  } catch (e) {
    if (!isOffline(e)) update(user, item.draftId, { error: (e as Error).message });
    throw e;
  }
}

/** Watches this user's waiting submissions and retries them when the device is online. */
export function usePendingSubmissions(user: string | undefined, legacyName?: string) {
  const [items, setItems] = useState<PendingSubmission[]>(() => (user ? listPending(user) : []));
  const [sent, setSent] = useState<Complaint[]>([]);
  const [busy, setBusy] = useState(false);

  // A previous username may belong to another account now. Recover old queued
  // submissions only when the signed-in account owns the corresponding draft.
  useEffect(() => {
    if (!user || !legacyName || !listPending(legacyName).length) return;
    let active = true;
    api.drafts().then(drafts => {
      if (!active) return;
      const owned = new Set(drafts.map(draft => draft.id));
      for (const item of listPending(legacyName)) {
        if (!owned.has(item.draftId)) continue;
        if (!listPending(user).some(p => p.draftId === item.draftId)) addPending(user, item);
        if (listPending(user).some(p => p.draftId === item.draftId)) removePending(legacyName, item.draftId);
      }
    }).catch(() => { /* Leave unverified items on this device. */ });
    return () => { active = false; };
  }, [user, legacyName]);

  const refresh = useCallback(() => setItems(user ? listPending(user) : []), [user]);

  const sendAll = useCallback(async () => {
    if (!user || busy) return;
    const waiting = listPending(user).filter((p) => !p.error);
    if (!waiting.length) return;
    setBusy(true);
    const token = getToken();
    for (const item of waiting) {
      if (!token || getToken() !== token) break;
      try {
        const complaint = await sendPending(user, item);
        setSent((s) => [...s, complaint]);
      } catch (e) {
        if (isOffline(e)) break; // still offline: try again later
      }
    }
    setBusy(false);
    refresh();
  }, [user, busy, refresh]);

  useEffect(() => {
    refresh();
    const onChange = () => refresh();
    const onOnline = () => void sendAll();
    window.addEventListener(EVENT, onChange);
    window.addEventListener("online", onOnline);
    const timer = window.setInterval(() => { if (navigator.onLine) void sendAll(); }, 20_000);
    void sendAll();
    return () => {
      window.removeEventListener(EVENT, onChange);
      window.removeEventListener("online", onOnline);
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  return { items, sent, busy, sendAll, dismiss: (draftId: string) => user && removePending(user, draftId) };
}

/** Lets the chat page learn that a waiting submission was sent from elsewhere (the banner). */
export function onPendingSent(handler: (draftId: string, complaint: Complaint) => void) {
  const listener = (e: Event) => {
    const { draftId, complaint } = (e as CustomEvent<{ draftId: string; complaint?: Complaint }>).detail;
    if (complaint) handler(draftId, complaint);
  };
  window.addEventListener(EVENT, listener);
  return () => window.removeEventListener(EVENT, listener);
}
