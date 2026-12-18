"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Field,
  Input,
  useToast,
} from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import { fullDate } from "@/lib/format";

/**
 * The team: who reads this business, invitations, and who changed what.
 *
 * The owner invites by address and gets a link to send however they like;
 * nothing is emailed from here. A member sees whose business they read and
 * can leave. Everyone sees the audit log. Each person's own password,
 * devices and email settings stay on this page above, and stay theirs.
 */
export function TeamCard() {
  const client = useQueryClient();
  const toast = useToast();
  const team = useQuery({ queryKey: ["team"], queryFn: api.team });
  const [email, setEmail] = useState("");
  const [link, setLink] = useState<string | null>(null);

  const refresh = () => client.invalidateQueries({ queryKey: ["team"] });
  const invite = useMutation({
    mutationFn: () => api.inviteMember(email.trim()),
    onSuccess: (made) => {
      setLink(`${window.location.origin}${made.path}`);
      setEmail("");
      return refresh();
    },
  });
  const remove = useMutation({
    mutationFn: api.removeMember,
    onSuccess: () => {
      toast({ title: "Removed from the team", tone: "positive" });
      return refresh();
    },
  });
  const leave = useMutation({
    mutationFn: api.leaveTeam,
    // A full load: every page now reads a different business.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load is the point.
    onSuccess: () => window.location.assign("/overview"),
  });

  const data = team.data;
  if (!data || !Array.isArray(data.members)) return null;
  const owner = data.youAre === "owner";

  return (
    <Card>
      <CardHeader
        title="Team"
        hint={owner ? "Colleagues who read this business with you." : `You read ${data.ownerEmail}'s business.`}
      />
      <CardBody className="space-y-4">
        {owner ? (
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              if (email.trim()) invite.mutate();
            }}
          >
            <Field label="Invite by email" className="min-w-[14rem] flex-1">
              <Input type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
            </Field>
            <Button type="submit" variant="primary" loading={invite.isPending} disabled={!email.trim()}>
              Make an invitation link
            </Button>
          </form>
        ) : (
          <Button variant="destructive" onClick={() => leave.mutate()} loading={leave.isPending}>
            Leave this team
          </Button>
        )}
        {invite.error && (
          <p role="alert" className="text-small text-negative-text">
            {invite.error instanceof ApiError ? invite.error.message : "That did not work."}
          </p>
        )}
        {link && (
          <div className="text-small text-text-muted">
            Send this link to them. It works once, for that address, for seven days:
            <input
              readOnly
              aria-label="Invitation link"
              value={link}
              onFocus={(event) => event.target.select()}
              className="mt-1 w-full rounded-control border border-border-control bg-sunken px-2 py-1 text-small"
            />
          </div>
        )}

        <div>
          <p className="text-overline uppercase text-text-subtle">Members</p>
          {data.members.length === 0 ? (
            <p className="mt-1 text-small text-text-subtle">Nobody yet.</p>
          ) : (
            <ul className="mt-1 divide-y divide-border">
              {data.members.map((member) => (
                <li key={member.id} className="flex items-center justify-between gap-2 py-2 text-small">
                  <span className="min-w-0 truncate">{member.name ? `${member.name} · ` : ""}{member.email}</span>
                  {owner && (
                    <Button size="sm" variant="ghost" onClick={() => remove.mutate(member.id)}>
                      Remove
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        {owner && data.invites.length > 0 && (
          <div>
            <p className="text-overline uppercase text-text-subtle">Waiting to join</p>
            <ul className="mt-1 space-y-1 text-small text-text-muted">
              {data.invites.map((row) => (
                <li key={row.id}>
                  {row.email} · until {fullDate(row.expiresAt)}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <p className="text-overline uppercase text-text-subtle">Changes to the business</p>
          {data.audit.length === 0 ? (
            <p className="mt-1 text-small text-text-subtle">No changes recorded yet.</p>
          ) : (
            <ol className="mt-1 divide-y divide-border">
              {data.audit.map((row, index) => (
                <li key={index} className="py-1.5 text-small">
                  <span className="tabular text-text-subtle">{fullDate(row.at)}</span>{" "}
                  <span className="text-text">{row.who}</span>{" "}
                  <span className="text-text-muted">{row.action}</span>
                  {typeof row.detail?.company === "string" && <span className="text-text-muted">: {row.detail.company}</span>}
                </li>
              ))}
            </ol>
          )}
        </div>
      </CardBody>
    </Card>
  );
}
