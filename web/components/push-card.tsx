"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Card, CardBody, CardHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import type { PushStatus } from "@/lib/types";

/** The VAPID public key as the bytes PushManager.subscribe wants. */
export function keyBytes(base64url: string): Uint8Array {
  const padded = base64url.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(base64url.length / 4) * 4, "=");
  const raw = atob(padded);
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

function encode(buffer: ArrayBuffer | null): string {
  if (!buffer) return "";
  return btoa(String.fromCharCode(...new Uint8Array(buffer)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

/**
 * Browser notifications for urgent alerts. Not offered where the
 * installation has no keys, or where this browser cannot do them.
 */
export function PushCard() {
  const client = useQueryClient();
  const status = useQuery({ queryKey: ["push"], queryFn: api.push });
  const [problem, setProblem] = useState<string | null>(null);
  const set = (next: PushStatus) => client.setQueryData(["push"], next);

  const enable = useMutation({
    mutationFn: async () => {
      const key = status.data?.publicKey;
      if (!key) throw new Error("Not available.");
      const permission = await Notification.requestPermission();
      if (permission !== "granted") throw new Error("Notifications were not allowed in this browser.");
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyBytes(key) as BufferSource,
      });
      return api.pushSubscribe({
        endpoint: subscription.endpoint,
        p256dh: encode(subscription.getKey("p256dh")),
        auth: encode(subscription.getKey("auth")),
      });
    },
    onSuccess: (next) => {
      setProblem(null);
      set(next);
    },
    onError: (error) => setProblem(error instanceof Error ? error.message : "That did not work."),
  });
  const disable = useMutation({
    mutationFn: async () => {
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (!subscription) return api.push();
      await subscription.unsubscribe();
      return api.pushUnsubscribe(subscription.endpoint);
    },
    onSuccess: set,
  });

  const data = status.data;
  if (!data || typeof data.available !== "boolean") return null;
  const supported = typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window;

  return (
    <Card>
      <CardHeader title="Browser notifications" hint="Urgent alerts as a notification on this device." />
      <CardBody className="space-y-2">
        {!data.available ? (
          <p className="text-small text-text-muted">Not available on this installation yet.</p>
        ) : !supported ? (
          <p className="text-small text-text-muted">This browser cannot show notifications from a website.</p>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={() => enable.mutate()} loading={enable.isPending}>
              Turn on in this browser
            </Button>
            {data.browsers > 0 && (
              <Button variant="ghost" onClick={() => disable.mutate()} loading={disable.isPending}>
                Turn off in this browser
              </Button>
            )}
          </div>
        )}
        {data.available && data.browsers > 0 && (
          <p className="text-small text-text-subtle">
            On in {data.browsers} browser{data.browsers === 1 ? "" : "s"}.
          </p>
        )}
        {problem && (
          <p role="alert" className="text-small text-negative-text">
            {problem}
          </p>
        )}
      </CardBody>
    </Card>
  );
}
