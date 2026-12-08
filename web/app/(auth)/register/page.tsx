"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button, Card, CardBody } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

/**
 * Create an account.
 *
 * Three required answers and two optional ones, which is what the Jinja form
 * asked for and no more: a name to address somebody by, an address to reach
 * them at, and a password. The company name and phone are asked here because
 * it is the natural moment, not because anything needs them yet — everything
 * that shapes the product is asked by onboarding, which is where this lands.
 *
 * Errors are shown against the field they belong to. The server returns them
 * that way, so the page does not have to guess which input a sentence meant.
 */
const MIN_PASSWORD_LENGTH = 12;

export default function RegisterPage() {
  const [values, setValues] = useState({
    fullName: "",
    email: "",
    password: "",
    companyName: "",
    phone: "",
  });

  const set = (key: keyof typeof values) => (value: string) =>
    setValues((previous) => ({ ...previous, [key]: value }));

  const register = useMutation({
    mutationFn: () =>
      api.register({
        fullName: values.fullName,
        email: values.email,
        password: values.password,
        companyName: values.companyName || undefined,
        phone: values.phone || undefined,
      }),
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
        <h1 className="text-sm font-semibold tracking-tight">Create an account</h1>

        <form
          className="mt-4 space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (!register.isPending) register.mutate();
          }}
        >
          <Field
            label="Your name"
            autoComplete="name"
            autoFocus
            required
            value={values.fullName}
            onChange={set("fullName")}
            error={fields?.fullName}
          />
          <Field
            label="Email"
            type="email"
            autoComplete="username"
            required
            value={values.email}
            onChange={set("email")}
            error={fields?.email}
          />
          <Field
            label="Password"
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            hint={`At least ${MIN_PASSWORD_LENGTH} characters. Length is what matters — no symbol required.`}
            value={values.password}
            onChange={set("password")}
            error={fields?.password}
          />
          <Field
            label="Company"
            hint="Optional."
            autoComplete="organization"
            value={values.companyName}
            onChange={set("companyName")}
            error={fields?.companyName}
          />
          <Field
            label="Phone"
            hint="Optional."
            autoComplete="tel"
            value={values.phone}
            onChange={set("phone")}
            error={fields?.phone}
          />

          {message && (
            <p
              role="alert"
              className="rounded-md border border-terracotta/20 bg-terracotta-soft px-3 py-2 text-xs text-terracotta-ink"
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

        <p className="mt-4 text-xs text-ink-subtle">
          Already have one?{" "}
          <Link href="/login" className="text-ink underline underline-offset-2">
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
  ...props
}: {
  label: string;
  hint?: string;
  error?: string;
  value: string;
  onChange: (value: string) => void;
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  return (
    <label className="block">
      <span className="text-xs font-medium text-ink-muted">{label}</span>
      <input
        {...props}
        value={value}
        aria-invalid={error ? true : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={
          "mt-1 w-full rounded-md border bg-paper px-3 py-1.5 text-sm outline-none focus:border-ink-subtle " +
          (error ? "border-terracotta/50" : "border-line")
        }
      />
      {error ? (
        <span className="mt-1 block text-2xs text-terracotta-ink">{error}</span>
      ) : (
        hint && <span className="mt-1 block text-2xs text-ink-subtle">{hint}</span>
      )}
    </label>
  );
}
