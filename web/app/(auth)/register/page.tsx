"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { Button, Card, CardBody } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

/**
 * Create an account.
 *
 * Two fields. That is the whole form.
 *
 * It asked for five. Registration is the worst moment to ask anything — the
 * reader has no account, has been shown nothing, and every field is one more
 * reason to close the tab. Everything that was here is asked by onboarding
 * on the very next screen, where it has context and where almost all of it
 * is a list to pick from rather than a box to fill.
 *
 * Errors are shown against the field they belong to. The server returns them
 * that way, so the page does not have to guess which input a sentence meant.
 */
const MIN_PASSWORD_LENGTH = 12;

/**
 * The hint under the password box counts up as the reader types, so the one
 * rule is met visibly rather than discovered on submit. A phrase of a few
 * words is the easiest way to get there, and the hint says so.
 */
function passwordHint(password: string): string {
  const remaining = MIN_PASSWORD_LENGTH - password.length;
  if (password.length === 0) {
    return `At least ${MIN_PASSWORD_LENGTH} characters. A few ordinary words work well — no symbols or numbers required.`;
  }
  if (remaining > 0) {
    return `${remaining} more character${remaining === 1 ? "" : "s"} to go.`;
  }
  return "Long enough.";
}

export default function RegisterPage() {
  const [values, setValues] = useState({ email: "", password: "" });
  const [showPassword, setShowPassword] = useState(false);

  const set = (key: keyof typeof values) => (value: string) =>
    setValues((previous) => ({ ...previous, [key]: value }));

  const register = useMutation({
    mutationFn: () =>
      api.register({ email: values.email, password: values.password }),
    onSuccess: (started) => {
      // Always onboarding for a new account, but the server says so rather
      // than this page assuming it.
      window.location.assign(started.next);
    },
  });

  const error = register.error;
  const fields = error instanceof ApiError ? error.fields : undefined;
  // A sentence worth showing is one that is not already sitting under an
  // input. Repeating "that form needs another look" above three highlighted
  // fields tells the reader nothing they cannot see.
  const message =
    error instanceof ApiError
      ? fields
        ? null
        : error.message
      : error
        ? "Something went wrong creating your account."
        : null;

  return (
    <Card>
      <CardBody className="px-5 py-5">
        <h1 className="text-body font-semibold tracking-tight">Create an account</h1>

        <form
          className="mt-4 space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (!register.isPending) register.mutate();
          }}
        >
          <Field
            label="Email"
            name="email"
            type="email"
            autoComplete="username"
            required
            value={values.email}
            onChange={set("email")}
            error={fields?.email}
          />
          <Field
            label="Password"
            name="password"
            type={showPassword ? "text" : "password"}
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            hint={passwordHint(values.password)}
            value={values.password}
            onChange={set("password")}
            error={fields?.password}
            trailing={
              <button
                type="button"
                onClick={() => setShowPassword((on) => !on)}
                aria-pressed={showPassword}
                className="text-min text-text-subtle hover:text-text"
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            }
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
            disabled={register.isPending}
          >
            {register.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Create account
          </Button>
        </form>

        <p className="mt-4 text-small text-text-subtle">
          Already have one?{" "}
          <Link href="/login" className="text-text underline underline-offset-2">
            Sign in
          </Link>
          .
        </p>
      </CardBody>
    </Card>
  );
}

function Field({
  label,
  hint,
  error,
  value,
  onChange,
  trailing,
  ...props
}: {
  label: string;
  hint?: string;
  error?: string;
  value: string;
  onChange: (value: string) => void;
  /** A small control on the label's right, such as show/hide. */
  trailing?: React.ReactNode;
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  // An explicit id rather than wrapping the input in the label: a button
  // inside a label becomes the label's control (it is the first labelable
  // descendant), and then "the Password field" means the Show button.
  const id = useId();
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <label htmlFor={id} className="text-small font-medium text-text-muted">
          {label}
        </label>
        {trailing}
      </div>
      <input
        {...props}
        id={id}
        value={value}
        aria-invalid={error ? true : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={
          "mt-1 w-full rounded-control border bg-surface px-3 py-1.5 text-body outline-none focus:border-border-control " +
          (error ? "border-negative/50" : "border-border")
        }
      />
      {error ? (
        <span className="mt-1 block text-min text-negative-text">{error}</span>
      ) : (
        hint && <span className="mt-1 block text-min text-text-subtle">{hint}</span>
      )}
    </div>
  );
}
