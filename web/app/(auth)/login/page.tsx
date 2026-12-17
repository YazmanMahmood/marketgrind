"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Button, Card, CardBody } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

/**
 * Sign in.
 *
 * The page this replaces was Jinja, and it worked — it set the same cookie
 * against the same session row. What it could not do was tell `fetch` what
 * happened: a form post came back as a redirect to a page of HTML, which a
 * JavaScript client cannot read an error out of. So the form posts JSON now
 * and the cookie arrives on the response, unchanged in every other respect.
 *
 * One message for every failure, because the server deliberately does not
 * distinguish a wrong password from an address with no account behind it.
 * Saying which would hand a stranger a way to test whether somebody banks
 * here, and the person who genuinely mistyped is no worse served by "those
 * details were not accepted" than by "no such account".
 */
export default function LoginPage() {
  return (
    // useSearchParams opts the route into client rendering, and Next asks for
    // the boundary explicitly rather than inferring one. Without it the
    // production build fails, which is the correct place to find out.
    <Suspense fallback={<Card><CardBody>Loading…</CardBody></Card>}>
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
      // A full navigation, not a router.push. The session cookie is new and
      // every page behind it is about to ask `/me` who we are; letting the
      // browser start fresh is cheaper than invalidating a cache we are
      // leaving behind anyway.
      // The server already refuses anything but a path of its own; checked
      // again here, because this line is the one that leaves the page.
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
        <h1 className="text-body font-semibold tracking-tight">Sign in</h1>

        <form
          className="mt-4 space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (!signIn.isPending) signIn.mutate();
          }}
        >
          <Field
            label="Email"
            name="email"
            type="email"
            autoComplete="username"
            autoFocus
            value={email}
            onChange={setEmail}
          />
          <Field
            label="Password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={setPassword}
          />

          {message && (
            <p
              role="alert"
              className="rounded-control border border-negative/20 bg-negative-soft px-3 py-2 text-small text-negative-text"
            >
              {message}
            </p>
          )}

          <Button
            type="submit"
            variant="primary"
            className="w-full"
            disabled={signIn.isPending}
          >
            {signIn.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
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

function Field({
  label,
  value,
  onChange,
  ...props
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  return (
    <label className="block">
      <span className="text-small font-medium text-text-muted">{label}</span>
      <input
        {...props}
        required
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="mt-1 w-full rounded-control border border-border bg-surface px-3 py-1.5 text-body outline-none focus:border-border-control"
      />
    </label>
  );
}
