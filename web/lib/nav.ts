import {
  Activity,
  AlertTriangle,
  BarChart3,
  Building2,
  FileText,
  Flame,
  Gauge,
  Globe2,
  LayoutDashboard,
  Lightbulb,
  Mail,
  MessageSquare,
  Rss,
  Settings2,
  Sparkles,
  Swords,
  Target,
  TrendingUp,
  UserCircle,
} from "lucide-react";

/**
 * The navigation.
 *
 * The brief lists nineteen destinations across three groups. Not all of them
 * have working functionality behind them, and a navigation item leading to an
 * empty page promises a feature and disappoints on every visit — so each one
 * carries `ready`. Anything not ready is shown greyed with a "soon" marker
 * rather than linked, which is honest about the state of the product without
 * pretending the plan does not exist.
 *
 * `ready` is set from what the backend can actually answer today, not from
 * what is designed.
 */
export interface NavItem {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  ready: boolean;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    label: "Intelligence",
    items: [
      { href: "/overview", label: "Overview", icon: LayoutDashboard, ready: true },
      { href: "/feed", label: "Intelligence Feed", icon: Rss, ready: true },
      { href: "/facts", label: "Facts & Insights", icon: Sparkles, ready: false },
      { href: "/companies", label: "Companies", icon: Building2, ready: false },
      { href: "/competitors", label: "Competitors", icon: Swords, ready: true },
      { href: "/dependencies", label: "What You Depend On", icon: BarChart3, ready: true },
      { href: "/markets", label: "Markets & Industries", icon: Globe2, ready: false },
      { href: "/opportunities", label: "Opportunities", icon: Target, ready: false },
    ],
  },
  {
    label: "Analysis",
    items: [
      { href: "/analysis/competitive", label: "Competitive Analysis", icon: Swords, ready: false },
      { href: "/analysis/market", label: "Market Analysis", icon: TrendingUp, ready: false },
      { href: "/impact", label: "Business Impact", icon: Gauge, ready: true },
      { href: "/evaluate", label: "Evaluate an Idea", icon: Lightbulb, ready: true },
      { href: "/ask", label: "Ask AI", icon: MessageSquare, ready: true },
      { href: "/reports", label: "Reports", icon: FileText, ready: false },
    ],
  },
  {
    label: "Workspace",
    items: [
      { href: "/alerts", label: "Alerts", icon: AlertTriangle, ready: false },
      { href: "/newsletters", label: "Newsletters", icon: Mail, ready: false },
      { href: "/sources", label: "Sources", icon: Activity, ready: false },
      { href: "/settings", label: "Business Profile", icon: UserCircle, ready: true },
      { href: "/monitoring", label: "Monitoring Settings", icon: Settings2, ready: false },
    ],
  },
];

export const READY_ROUTES = NAV.flatMap((group) =>
  group.items.filter((item) => item.ready).map((item) => item.href)
);

export { BarChart3, Flame, Lightbulb };
