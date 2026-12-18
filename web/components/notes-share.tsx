"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Button, Card, CardBody, CardHeader, useToast } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import { ago } from "@/lib/format";

/** "supplier, follow up" becomes ["supplier", "follow up"]. */
export function parseTags(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(",")) {
    const tag = raw.trim().toLowerCase().replace(/\s+/g, " ").slice(0, 30);
    if (tag && !out.includes(tag)) out.push(tag);
  }
  return out.slice(0, 10);
}

const FIELD =
  "w-full rounded-control border border-border-control bg-surface px-2.5 py-1.5 text-small text-text placeholder:text-text-subtle";

/**
 * The team's note and tags on an item or a company, and sharing it with a
 * teammate with a comment. Notes and tags belong to the business, so the
 * whole team sees the same ones; a share goes to one person.
 */
export function NotesShare({
  target,
  note: initialNote,
  tags: initialTags,
}: {
  target: { kind: "item"; id: number } | { kind: "company"; id: number };
  note?: string | null;
  tags?: string[];
}) {
  const toast = useToast();
  const client = useQueryClient();
  const [note, setNote] = useState(initialNote ?? "");
  const [tags, setTags] = useState((initialTags ?? []).join(", "));
  const [sharing, setSharing] = useState(false);
  const [to, setTo] = useState("");
  const [comment, setComment] = useState("");

  const save = useMutation({
    mutationFn: () =>
      target.kind === "item"
        ? api.saveItemNote(target.id, note, parseTags(tags))
        : api.saveCompanyNote(target.id, note, parseTags(tags)),
    onSuccess: (saved) => {
      setTags(saved.tags.join(", "));
      toast({ title: "Note saved", tone: "positive" });
      if (target.kind === "item") void client.invalidateQueries({ queryKey: ["event", target.id] });
    },
    onError: () => toast({ title: "That did not save.", tone: "negative" }),
  });
  const people = useQuery({ queryKey: ["team-people"], queryFn: api.teamPeople, enabled: sharing });
  const send = useMutation({
    mutationFn: () =>
      api.share({
        toId: Number(to),
        comment,
        ...(target.kind === "item" ? { articleId: target.id } : { companyId: target.id }),
      }),
    onSuccess: () => {
      setSharing(false);
      setComment("");
      toast({ title: "Shared", tone: "positive" });
    },
    onError: (error) =>
      toast({ title: error instanceof ApiError ? error.message : "That did not send.", tone: "negative" }),
  });
  const teammates = Array.isArray(people.data) ? people.data : [];

  return (
    <div className="space-y-2">
      <label className="block text-small text-text-muted">
        Team note
        <textarea
          value={note}
          onChange={(event) => setNote(event.target.value)}
          rows={2}
          maxLength={2000}
          className={`mt-1 ${FIELD}`}
        />
      </label>
      <label className="block text-small text-text-muted">
        Tags, separated by commas
        <input value={tags} onChange={(event) => setTags(event.target.value)} className={`mt-1 ${FIELD}`} />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => save.mutate()} loading={save.isPending}>
          Save note
        </Button>
        <Button size="sm" variant="ghost" aria-expanded={sharing} onClick={() => setSharing(!sharing)}>
          Share with a teammate
        </Button>
      </div>
      {sharing &&
        (people.isLoading ? null : teammates.length === 0 ? (
          <p className="text-small text-text-subtle">
            Nobody else reads this business yet. Invite a colleague under{" "}
            <Link href="/settings/account" className="underline underline-offset-2">
              Account and devices
            </Link>
            .
          </p>
        ) : (
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              if (to) send.mutate();
            }}
          >
            <label className="block text-small text-text-muted">
              Teammate
              <select value={to} onChange={(event) => setTo(event.target.value)} className={`mt-1 ${FIELD}`}>
                <option value="">Choose</option>
                {teammates.map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.name ? `${person.name} (${person.email})` : person.email}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-small text-text-muted">
              Comment
              <input
                value={comment}
                onChange={(event) => setComment(event.target.value)}
                maxLength={500}
                className={`mt-1 ${FIELD}`}
              />
            </label>
            <Button size="sm" type="submit" variant="primary" disabled={!to} loading={send.isPending}>
              Share
            </Button>
          </form>
        ))}
    </div>
  );
}

/** A company's note card, for its profile page. */
export function CompanyNotesCard({ companyId }: { companyId: number }) {
  const data = useQuery({ queryKey: ["company-note", companyId], queryFn: () => api.companyNote(companyId) });
  if (!data.data) return null;
  return (
    <Card>
      <CardHeader title="Team notes" help="A note and tags your whole team sees, and sharing this company with a teammate." />
      <CardBody>
        <NotesShare target={{ kind: "company", id: companyId }} note={data.data.note} tags={data.data.tags} />
      </CardBody>
    </Card>
  );
}

/** What teammates shared with this person, on Today. Nothing when nothing was. */
export function SharedWithYou() {
  const client = useQueryClient();
  const data = useQuery({ queryKey: ["shares"], queryFn: api.sharedWithMe });
  const read = useMutation({
    mutationFn: api.markShareRead,
    onSuccess: () => client.invalidateQueries({ queryKey: ["shares"] }),
  });
  const rows = Array.isArray(data.data) ? data.data.slice(0, 5) : [];
  if (rows.length === 0) return null;
  return (
    <Card>
      <CardHeader title="Shared with you" />
      <CardBody className="py-1">
        <ul className="divide-y divide-border">
          {rows.map((row) => (
            <li key={row.id} className="space-y-0.5 py-2.5">
              <Link
                href={row.href}
                onClick={() => !row.read && read.mutate(row.id)}
                className={row.read ? "text-text-muted hover:underline" : "font-medium text-text hover:underline"}
              >
                {row.title}
              </Link>
              {row.comment && <p className="text-small text-text-muted">{`“${row.comment}”`}</p>}
              <p className="text-min text-text-subtle">
                {row.fromEmail} · {ago(row.createdAt)}
              </p>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
