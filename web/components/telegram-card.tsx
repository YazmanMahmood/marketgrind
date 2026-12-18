"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button, Card, CardBody, CardHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate } from "@/lib/format";
import type { TelegramStatus } from "@/lib/types";

/**
 * Urgent alerts on Telegram. Where the installation has no bot, the card
 * says so and offers nothing. Otherwise: ask for a code, send it to the
 * bot, and urgent alerts arrive there as well as by email.
 */
export function TelegramCard() {
  const client = useQueryClient();
  const status = useQuery({ queryKey: ["telegram"], queryFn: api.telegram });
  const set = (next: TelegramStatus) => client.setQueryData(["telegram"], next);
  const connect = useMutation({ mutationFn: api.connectTelegram, onSuccess: set });
  const disconnect = useMutation({ mutationFn: api.disconnectTelegram, onSuccess: set });
  const data = connect.data ?? status.data;
  if (!data || typeof data.available !== "boolean") return null;

  return (
    <Card>
      <CardHeader title="Telegram" hint="Urgent alerts on your phone, as well as by email." />
      <CardBody className="space-y-2">
        {!data.available ? (
          <p className="text-small text-text-muted">Not available on this installation yet.</p>
        ) : data.connected ? (
          <>
            <p className="text-small text-positive-text">Connected. Urgent alerts also go to your Telegram.</p>
            <Button variant="ghost" onClick={() => disconnect.mutate()} loading={disconnect.isPending}>
              Disconnect
            </Button>
          </>
        ) : data.code ? (
          <p className="text-small text-text-muted">
            Send the bot this message:{" "}
            <code className="rounded-control bg-sunken px-1.5 py-0.5 font-mono text-text">/start {data.code}</code>
            {data.botLink && (
              <>
                {" "}at{" "}
                <a href={data.botLink} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                  {data.botLink}
                </a>
              </>
            )}
            {data.codeExpiresAt ? `. The code works until ${fullDate(data.codeExpiresAt)}.` : "."}
          </p>
        ) : (
          <Button onClick={() => connect.mutate()} loading={connect.isPending}>
            Connect Telegram
          </Button>
        )}
      </CardBody>
    </Card>
  );
}
