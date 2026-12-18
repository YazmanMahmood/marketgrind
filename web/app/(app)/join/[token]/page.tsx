"use client";

import { useMutation } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { Button, Card, CardBody, PageHeader } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

/**
 * Accepting a team invitation. Signed in first (the app gate sends a
 * stranger to sign in and back here); then one button, because joining
 * changes which business every page reads and should not happen on a
 * page load.
 */
export default function JoinTeamPage() {
  const params = useParams<{ token: string }>();
  const join = useMutation({
    mutationFn: () => api.joinTeam(params.token),
    // A full load: every page now reads the team's business.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load is the point.
    onSuccess: () => window.location.assign("/overview"),
  });
  return (
    <div className="mx-auto max-w-xl space-y-5">
      <PageHeader
        title="Join a team"
        lede="You will read and help keep the team's business profile. Your password, devices and email settings stay your own, and you can leave at any time."
      />
      <Card>
        <CardBody className="space-y-3">
          <Button variant="primary" onClick={() => join.mutate()} loading={join.isPending}>
            Join the team
          </Button>
          {join.error && (
            <p role="alert" className="text-small text-negative-text">
              {join.error instanceof ApiError ? join.error.message : "That did not work."}
            </p>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
