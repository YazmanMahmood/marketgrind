"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Button, Card, CardBody, Field, Input, SkeletonCard } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

/**
 * Sign in.
 *
 * The form posts JSON and the cookie arrives on the response. One message
 * for every failure, because the server deliberately does not distinguish
 * a wrong password from an address with no account behind it: saying
 * which would hand a stranger a way to test whether somebody banks here.
 */
export default function LoginPage() {
  return (
    // useSearchParams opts the route into client rendering, and Next asks
    // for the boundary explicitly rather than inferring one.
    <Suspense fallback={<SkeletonCard lines={3} />}>
      <SignInForm />
    </Suspense>
  );
}

function SignInForm() {
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const signIn = useMutation({
    mutationFn: () => api.signIn(email, password, params.get("next") ?? undefined),
    onSuccess: (started) => {
      // A full navigation, not a router.push: the session cookie is new and
      // every page behind it is about to ask `/me` who we are. The server
      // already refuses anything but a path of its own; checked again here,
      // because this line is the one that leaves the page.
      const next = started.next;
      const safe = next.startsWith("/") && !next.startsWith("//") && !next.includes("\\");
      window.location.assign(safe ? next : "/overview");
    },
  });

  const error = signIn.error;
  const message =
    error instanceof ApiError
      ? error.message
      : error
        ? "Something went wrong signing you in."
        : null;

  return (
    <Card>
      <CardBody className="px-5 py-5">
        <h1 className="text-h2 font-semibold tracking-tight">Sign in</h1>

        <form
          className="mt-4 space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!signIn.isPending) signIn.mutate();
          }}
        >
          <Field label="Email">
            <Input
              name="email"
              type="email"
              autoComplete="username"
              autoFocus
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </Field>
          <Field label="Password">
            <Input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>

          {message && (
            <p role="alert" className="text-small text-negative-text">
              {message}
            </p>
          )}

          <Button type="submit" variant="primary" className="w-full" loading={signIn.isPending}>
            Sign in
          </Button>
        </form>

        <p className="mt-4 text-small text-text-subtle">
          No account yet?{" "}
          <Link href="/register" className="text-text underline underline-offset-2">
            Create one
          </Link>
          .
        </p>
      </CardBody>
    </Card>
  );
}
