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
 * Two groups, not three. The first is the eight places a reader goes in a
 * normal week, named in one word where one word will do: a sidebar that
 * says "Intelligence Feed", "Facts & Insights" and "Business Impact" reads
 * like a brochure, and a reader scanning for the feed does not need the
 * adjective. The second group is everything else: real pages, still one
 * click away, drawn smaller so the eye lands on the first group.
 *
 * Each item carries `ready`. Anything not ready is shown greyed with a
 * "soon" marker rather than linked, which is honest about the state of the
 * product without pretending the plan does not exist. `ready` is set from
 * what the backend can actually answer today, not from what is designed.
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
    label: "Main",
    items: [
      { href: "/overview", label: "Overview", icon: LayoutDashboard, ready: true },
      { href: "/feed", label: "Feed", icon: Rss, ready: true },
      { href: "/facts", label: "Prices", icon: TrendingUp, ready: true },
      { href: "/impact", label: "Costs", icon: Gauge, ready: true },
      { href: "/competitors", label: "Competitors", icon: Swords, ready: true },
      { href: "/markets", label: "Markets", icon: Globe2, ready: true },
      { href: "/opportunities", label: "Opportunities", icon: Target, ready: true },
      { href: "/ask", label: "Ask", icon: MessageSquare, ready: true },
    ],
  },
  {
    label: "More",
    items: [
      { href: "/companies", label: "Companies", icon: Building2, ready: true },
      { href: "/dependencies", label: "What you buy", icon: BarChart3, ready: true },
      { href: "/analysis/competitive", label: "Competitive analysis", icon: Sparkles, ready: true },
      { href: "/analysis/market", label: "Market analysis", icon: Sparkles, ready: true },
      { href: "/reports", label: "Reports", icon: FileText, ready: true },
      { href: "/alerts", label: "Alerts", icon: AlertTriangle, ready: true },
      { href: "/newsletters", label: "Newsletters", icon: Mail, ready: true },
      { href: "/sources", label: "Sources", icon: Activity, ready: true },
      { href: "/settings", label: "Business profile", icon: UserCircle, ready: true },
      { href: "/monitoring", label: "Monitoring", icon: Settings2, ready: true },
    ],
  },
];

export const READY_ROUTES = NAV.flatMap((group) =>
  group.items.filter((item) => item.ready).map((item) => item.href)
);

export { BarChart3, Flame };
