import { ThemeToggle } from "@/components/theme-toggle";

/**
 * The two pages you can reach without being signed in.
 *
 * A route group of its own rather than a branch inside the app layout,
 * because that layout's whole job is to call `/api/v1/me` and bounce a 401
 * to sign-in. Rendering the sign-in page underneath it would have the page
 * redirect to itself, and the loop would be the first thing a new user met.
 *
 * No navigation either: there is nothing yet to navigate to, and a sidebar
 * of links that all answer 401 is worse than no sidebar.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative grid min-h-screen place-items-center bg-ivory px-4 py-10">
      <ThemeToggle className="absolute top-4 right-4" />
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <p className="font-serif text-xl tracking-tight">MarketGrind</p>
          <p className="mt-1 text-xs text-ink-subtle">
            What moved in your market, and what it costs you.
          </p>
        </div>
        {children}
      </div>
    </div>
  );
}
