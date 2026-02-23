"use client";

import { useEffect, useMemo, useState } from "react";
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts";

type Profile = {
  id: string;
  name: string;
  role: string;
  company: string;
  location: string;
  skills: string[];
  seniority: string;
  experienceYears: number;
  match: number;
  confidence: string;
  lastActivity: string;
  summary: string;
};

type CountItem = { label: string; count: number };

type SalaryBenchmark = { segment: string; segment_value: string; avg_salary: number; profile_count: number };
type IndustryCountryItem = { industry: string; country: string; count: number };
type SkillClusterItem = { cluster: string; count: number; top_skills: string[] };
type ContactabilitySegment = { segment: string; segment_value: string; total: number; contactable: number; rate_pct: number };

type MarketInsights = {
  profiles_count: number;
  files_scanned: number;
  truncated: boolean;
  top_industries: CountItem[];
  top_countries: CountItem[];
  top_roles: CountItem[];
  top_skills: CountItem[];
  seniority_mix: CountItem[];
  salary_bands: CountItem[];
  salary_benchmarks?: SalaryBenchmark[];
  top_employers?: CountItem[];
  industry_country_matrix?: IndustryCountryItem[];
  skill_clusters?: SkillClusterItem[];
  updated_last_30d_by_industry?: CountItem[];
  contactability_by_industry?: ContactabilitySegment[];
  contactability_by_role?: ContactabilitySegment[];
  active_filters?: Record<string, string>;
};

type DatasetOverview = {
  profiles_count: number;
  files_scanned: number;
  column_count: number;
  truncated: boolean;
  completeness_score: number;
  contactable_rate: number;
  linkedin_coverage_rate: number;
  location_coverage_rate: number;
  company_coverage_rate: number;
  role_coverage_rate: number;
  updated_last_30d: number;
  duplicate_risk_rate: number;
  top_industries: CountItem[];
  top_countries: CountItem[];
  top_seniority: CountItem[];
  top_cities?: CountItem[];
  gender_distribution?: CountItem[];
};

type FilterOptions = {
  countries: CountItem[];
  industries: CountItem[];
  roles: CountItem[];
  skills: CountItem[];
  seniorities: CountItem[];
  cities: CountItem[];
  genders: CountItem[];
  salary_bands: CountItem[];
};

type ProfilesSearchResponse = {
  profiles: Array<{
    id: string;
    name: string;
    role: string;
    company: string;
    location: string;
    skills: string[];
    seniority: string;
    experience_years: number;
    summary: string;
    relevance_score: number;
    confidence: string;
    last_activity: string;
  }>;
  returned: number;
  total_matches: number;
  offset: number;
  scanned_rows: number;
  files_scanned: number;
  truncated: boolean;
};

type ParseQueryResponse = {
  parser_mode: string;
  confidence: number;
  warnings: string[];
  parsed_filters: Record<string, unknown>;
};

type WorkspaceTab = "overview" | "discover" | "market";
type DrilldownFilterKey = "industry" | "country" | "city" | "role" | "skill" | "seniority" | "salary_band";

type ChatMessage = { role: "user" | "assistant"; content: string };

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";
const SHOW_DEBUG = process.env.NEXT_PUBLIC_SHOW_DEBUG === "true";
const UPPERCASE_TOKENS = new Set([
  "ai",
  "ml",
  "nlp",
  "aws",
  "gcp",
  "sql",
  "hpc",
  "ui",
  "ux",
  "qa",
  "vp",
  "svp",
  "cto",
  "ceo",
  "cfo",
  "coo",
  "hr",
  "it",
  "uk",
  "us",
  "usa",
  "uae",
  "dach",
  "cxo",
]);

const AI_MATCH_PLACEHOLDER =
  "Click «Explain Match» to generate an AI explanation of why this profile matches your search based on skills, experience, and location.";

function formatLabel(s: string): string {
  return s
    .split(/\s+/)
    .map((t) => {
      const lower = t.toLowerCase();
      if (UPPERCASE_TOKENS.has(lower)) return lower.toUpperCase();
      return t.charAt(0).toUpperCase() + t.slice(1).toLowerCase();
    })
    .join(" ");
}

function isRawData(value: string): boolean {
  if (!value || value.length < 3) return true;
  if (value.startsWith("[") || value.startsWith("{") || value.startsWith("'")) return true;
  if (/^[\d\s\-\+\(\)]+$/.test(value) && value.length < 25) return true; // phone-like
  return false;
}

function profileToNarrative(p: Record<string, unknown>): string {
  const parts: string[] = [];
  const rawName = [p.full_name, p.first_name, p.last_name].find((x) => x && String(x).trim()) as string | undefined;
  const name = rawName ? formatLabel(String(rawName).trim()) : undefined;
  const role = (p.job_title || p.job_title_role) as string | undefined;
  const company = (p.job_company_name || p.company) as string | undefined;
  const loc = (p.location_name || p.location_country) as string | undefined;
  const industry = (p.industry || p.job_company_industry) as string | undefined;

  if (name) {
    let intro = name;
    if (role || company) {
      intro += " works as " + (role ? formatLabel(String(role)) : "a professional") + (company ? ` at ${formatLabel(String(company))}` : "") + ".";
    } else {
      intro += ".";
    }
    parts.push(intro);
  }

  const locationRaw = [p.location_name, p.location_locality, p.location_region, p.location_country]
    .filter(Boolean)
    .map(String)
    .join(", ");
  const location = locationRaw ? formatLabel(locationRaw) : "";
  if (location) parts.push(`Based in ${location}.`);

  if (industry) parts.push(`Industry: ${formatLabel(String(industry))}.`);

  const contacts: string[] = [];
  const email = (p.work_email || p.emails) as string | undefined;
  const phone = (p.phone_numbers || p.mobile_phone) as string | undefined;
  if (email) contacts.push(String(email).replace(/^\[|\]$/g, "").split(",")[0]?.trim() || String(email));
  if (phone) contacts.push(String(phone).replace(/^\[|\]$/g, "").split(",")[0]?.trim() || String(phone));
  if (contacts.length) parts.push(`Contact: ${contacts.join(" • ")}.`);

  const summary = p.summary as string | undefined;
  if (summary && !isRawData(summary) && summary.length > 20) {
    parts.push(`\n${summary}`);
  }

  const skills = p.skills as string | undefined;
  if (skills) {
    const list = typeof skills === "string" ? skills.replace(/^\[|\]$|'/g, "").split(",").map((s) => s.trim()).filter(Boolean) : [];
    if (list.length) parts.push(`\nSkills: ${list.slice(0, 15).map((s) => formatLabel(s)).join(", ")}${list.length > 15 ? "..." : ""}.`);
  }

  const exp = p.experience;
  if (exp) {
    let arr: unknown[] = [];
    if (Array.isArray(exp)) arr = exp;
    else if (typeof exp === "string" && exp.length > 10) {
      try {
        const parsed = JSON.parse(exp);
        if (Array.isArray(parsed)) arr = parsed;
      } catch {
        if (!isRawData(exp)) parts.push(`\nExperience: ${exp}`);
      }
    }
    if (arr.length) {
      parts.push("\nExperience:");
      arr.slice(0, 5).forEach((e: unknown) => {
        const o = e as { title?: { name?: string }; company?: { name?: string }; start_date?: string; end_date?: string };
        const title = o?.title?.name || (o?.title as string);
        const comp = o?.company?.name || (o?.company as string);
        const period = [o?.start_date, o?.end_date].filter(Boolean).join(" – ");
        const titleStr = title ? formatLabel(String(title)) : "";
        const compStr = comp ? formatLabel(String(comp)) : "";
        if (titleStr || compStr) parts.push(`  • ${[titleStr, compStr].filter(Boolean).join(" at ")}${period ? ` (${period})` : ""}`);
      });
    }
  }

  const edu = p.education;
  if (edu) {
    let arr: unknown[] = [];
    if (Array.isArray(edu)) arr = edu;
    else if (typeof edu === "string" && edu.length > 10) {
      try {
        const parsed = JSON.parse(edu);
        if (Array.isArray(parsed)) arr = parsed;
      } catch {
        if (!isRawData(edu)) parts.push(`\nEducation: ${edu}`);
      }
    }
    if (arr.length) {
      parts.push("\nEducation:");
      arr.slice(0, 3).forEach((e: unknown) => {
        const o = e as { school?: { name?: string }; degree?: string; field?: string };
        const school = o?.school?.name || (o?.school as string);
        const deg = [o?.degree, o?.field].filter(Boolean).join(" in ");
        const schoolStr = school ? formatLabel(String(school)) : "";
        const degStr = deg ? formatLabel(deg) : "";
        if (schoolStr || degStr) parts.push(`  • ${[degStr, schoolStr].filter(Boolean).join(" – ")}`);
      });
    }
  }

  const salary = p.inferred_salary as string | undefined;
  const expYears = p.inferred_years_experience as string | undefined;
  if (salary && !isRawData(salary)) parts.push(`Inferred compensation: ${salary}.`);
  if (expYears) parts.push(`Years of experience: ${expYears}.`);

  const linkedin = p.linkedin_url as string | undefined;
  if (linkedin) parts.push(`LinkedIn: ${linkedin}`);

  return parts.filter(Boolean).join("\n\n") || "No structured data available.";
}

const MOCK_PROFILES: Profile[] = [
  {
    id: "p-1001",
    name: "Dr. Elias Thorne",
    role: "Principal Data Engineer",
    company: "InnovaTech Systems",
    location: "Berlin, DE",
    skills: ["Distributed Systems", "Spark", "AWS", "Python"],
    seniority: "Principal",
    experienceYears: 12,
    match: 98,
    confidence: "High",
    lastActivity: "1h ago",
    summary:
      "Builds petabyte-scale data platforms and leads cloud migration architecture.",
  },
  {
    id: "p-1002",
    name: "Sarah Jenkins",
    role: "Lead Data Architect",
    company: "DataFlow Analytics",
    location: "Zurich, CH",
    skills: ["Data Architecture", "Spark", "Python"],
    seniority: "Principal",
    experienceYears: 12,
    match: 96,
    confidence: "High",
    lastActivity: "2h ago",
    summary:
      "Drives enterprise data strategy and modern data stack adoption for regulated firms.",
  },
  {
    id: "p-1003",
    name: "Aaron Slorth",
    role: "Principal Data Engineer",
    company: "UniSkyerror",
    location: "Berlin, DE",
    skills: ["AWS", "Kubernetes", "Python"],
    seniority: "Principal",
    experienceYears: 12,
    match: 93,
    confidence: "High",
    lastActivity: "2h ago",
    summary:
      "Specializes in resilient streaming pipelines and event-driven architecture.",
  },
  {
    id: "p-1004",
    name: "Mabel Giwany",
    role: "Principal Data Engineer",
    company: "InnovaTech Systems",
    location: "Berlin, DE",
    skills: ["Distributed Systems", "Spark", "Python"],
    seniority: "Principal",
    experienceYears: 11,
    match: 91,
    confidence: "High",
    lastActivity: "3h ago",
    summary:
      "Owns platform reliability roadmap and cost optimization across multi-cloud data products.",
  },
];

function toDisplayProfile(row: {
  id: string;
  name: string;
  role: string;
  company: string;
  location: string;
  skills: string[];
  seniority: string;
  experience_years: number;
  summary: string;
  relevance_score: number;
  confidence: string;
  last_activity: string;
}): Profile {
  const toDisplayCase = (value: string): string =>
    value
      .split(/\s+/)
      .map((token) => {
        const trimmed = token.trim();
        if (!trimmed) return token;
        const lower = trimmed.toLowerCase();
        if (UPPERCASE_TOKENS.has(lower)) return lower.toUpperCase();
        return trimmed.charAt(0).toUpperCase() + trimmed.slice(1).toLowerCase();
      })
      .join(" ");

  return {
    id: row.id || crypto.randomUUID(),
    name: row.name ? toDisplayCase(row.name) : "Unknown",
    role: row.role ? toDisplayCase(row.role) : "Unknown role",
    company: row.company ? toDisplayCase(row.company) : "Unknown company",
    location: row.location ? toDisplayCase(row.location) : "Unknown location",
    skills: row.skills?.length ? row.skills.map((skill) => toDisplayCase(skill)) : ["Unspecified"],
    seniority: row.seniority ? toDisplayCase(row.seniority) : "Unknown",
    experienceYears: row.experience_years || 0,
    match: row.relevance_score || 0,
    confidence: row.confidence ? toDisplayCase(row.confidence) : "Unknown",
    lastActivity: row.last_activity ? toDisplayCase(row.last_activity) : "Unknown",
    summary: row.summary || "No summary available.",
  };
}

async function postJson<T>(path: string, payload: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || "Request failed.");
  }
  return (await response.json()) as T;
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || "Request failed.");
  }
  return (await response.json()) as T;
}

type ProfileQueryFilters = {
  q?: string;
  industry?: string;
  country?: string;
  role?: string;
  skill?: string;
  name?: string;
  email?: string;
  phone?: string;
  gender?: string;
  city?: string;
  seniority?: string;
  salary_band?: string;
};

function firstString(input: unknown): string | undefined {
  if (!Array.isArray(input) || input.length === 0) {
    return undefined;
  }
  return typeof input[0] === "string" ? input[0] : undefined;
}

function humanizeApiError(message: string): string {
  if (message.includes("GROQ_API_KEY is not configured")) {
    return "AI features are disabled until GROQ_API_KEY is configured in api/.env.";
  }
  return message;
}

function sanitizeFilterValue(value?: string): string | undefined {
  if (!value) {
    return undefined;
  }
  const cleaned = value.trim();
  if (!cleaned) {
    return undefined;
  }
  const lowered = cleaned.toLowerCase();
  if (["global", "worldwide", "international", "anywhere"].includes(lowered)) {
    return undefined;
  }
  return cleaned;
}

function buildRelaxationPlan(
  base: ProfileQueryFilters,
  strictMode: boolean
): Array<{
  filters: ProfileQueryFilters;
  label: string;
}> {
  if (strictMode) {
    return [{ filters: base, label: "strict-only mode" }];
  }
  if (base.q && base.q.trim()) {
    return [{ filters: { q: base.q.trim() }, label: "strict keyword match" }];
  }

  const normalized: ProfileQueryFilters = {
    industry: sanitizeFilterValue(base.industry),
    country: sanitizeFilterValue(base.country),
    role: sanitizeFilterValue(base.role),
    skill: sanitizeFilterValue(base.skill),
    name: sanitizeFilterValue(base.name),
    email: sanitizeFilterValue(base.email),
    phone: sanitizeFilterValue(base.phone),
    gender: sanitizeFilterValue(base.gender),
    city: sanitizeFilterValue(base.city),
    seniority: sanitizeFilterValue(base.seniority),
    salary_band: sanitizeFilterValue(base.salary_band),
  };
  const plans: Array<{ filters: ProfileQueryFilters; label: string }> = [];
  plans.push({ filters: normalized, label: "strict match" });

  plans.push({
    filters: { role: normalized.role, skill: normalized.skill },
    label: "relaxed: role + skill",
  });
  plans.push({
    filters: { skill: normalized.skill },
    label: "relaxed: skill only",
  });
  plans.push({ filters: {}, label: "fallback: all profiles" });

  const seen = new Set<string>();
  return plans.filter((plan) => {
    const key = JSON.stringify(plan.filters);
    if (seen.has(key)) {
      return false;
    }
    seen.add(key);
    return true;
  });
}

async function loadProfilesFromApi(filters: ProfileQueryFilters = {}): Promise<ProfilesSearchResponse> {
  const params = new URLSearchParams();
  if (filters.industry) params.set("industry", filters.industry);
  if (filters.country) params.set("country", filters.country);
  if (filters.role) params.set("role", filters.role);
  if (filters.skill) params.set("skill", filters.skill);
  if (filters.q) params.set("q", filters.q);
  if (filters.name) params.set("name", filters.name);
  if (filters.email) params.set("email", filters.email);
  if (filters.phone) params.set("phone", filters.phone);
  if (filters.gender) params.set("gender", filters.gender);
  if (filters.city) params.set("city", filters.city);
  if (filters.seniority) params.set("seniority", filters.seniority);
  if (filters.salary_band) params.set("salary_band", filters.salary_band);
  params.set("limit", "60");
  return getJson<ProfilesSearchResponse>(`/api/profiles/search?${params.toString()}`);
}

async function logDashboardEvent(event: string, payload: Record<string, unknown>) {
  try {
    await fetch("/api/dashboard-events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event, payload }),
    });
  } catch {
    // Keep UI responsive even if local logging fails.
  }
}

const PREMIUM_COLORS = [
  "rgba(168, 85, 247, 0.9)",  // fuchsia
  "rgba(236, 72, 153, 0.9)",  // pink
  "rgba(6, 182, 212, 0.9)",   // cyan
  "rgba(139, 92, 246, 0.9)",  // violet
  "rgba(245, 158, 11, 0.9)",  // amber
  "rgba(34, 197, 94, 0.9)",   // green
  "rgba(249, 115, 22, 0.9)",  // orange
  "rgba(99, 102, 241, 0.9)",  // indigo
];

function DonutChart({
  title,
  items,
  onSelect,
}: {
  title: string;
  items: CountItem[];
  onSelect?: (label: string) => void;
}) {
  const raw = items.slice(0, 8);
  const total = raw.reduce((s, d) => s + d.count, 0);
  const data = raw.map((item, i) => ({
    name: item.label,
    value: item.count,
    pct: total ? ((item.count / total) * 100).toFixed(1) : "0",
    color: PREMIUM_COLORS[i % PREMIUM_COLORS.length],
  }));

  return (
    <section className="overflow-hidden rounded-2xl border border-fuchsia-500/20 bg-black/70 p-6 backdrop-blur">
      <h3 className="font-heading mb-4 text-xl font-semibold text-slate-100">{title}</h3>
      <div className="flex items-center gap-6">
        <div className="h-40 w-40 shrink-0">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                cx="50%"
                cy="50%"
                innerRadius={48}
                outerRadius={68}
                paddingAngle={1}
                dataKey="value"
                stroke="rgba(15,23,42,0.6)"
                strokeWidth={2}
                onClick={(e) => onSelect?.(e.name)}
              >
                {data.map((entry, i) => (
                  <Cell key={i} fill={entry.color} />
                ))}
                <Tooltip
                  contentStyle={{
                    background: "rgba(0,0,0,0.95)",
                    border: "1px solid rgba(236,72,251,0.3)",
                    borderRadius: "12px",
                    boxShadow: "0 25px 50px -12px rgba(0,0,0,0.5)",
                  }}
                  labelFormatter={(label) => formatLabel(String(label ?? ""))}
                  formatter={(v) =>
                    `${Number(v ?? 0).toLocaleString()} (${total ? ((Number(v ?? 0) / total) * 100).toFixed(1) : 0}%)`
                  }
                />
              </Pie>
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          {data.map((d, i) => (
            <button
              key={d.name}
              onClick={() => onSelect?.(d.name)}
              className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left transition hover:bg-white/5"
            >
              <span className="h-2.5 w-2.5 shrink-0 rounded-full ring-2 ring-white/10" style={{ background: d.color }} />
              <span className="min-w-0 flex-1 truncate text-base text-slate-200">{formatLabel(d.name)}</span>
              <span className="shrink-0 text-base font-semibold tabular-nums text-white">{d.value.toLocaleString()} <span className="font-normal text-fuchsia-400">({d.pct}%)</span></span>
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

function TopList({
  title,
  items,
  tone = "cyan",
  onSelect,
  variant = "bar",
}: {
  title: string;
  items: CountItem[];
  tone?: "cyan" | "indigo" | "emerald";
  onSelect?: (label: string) => void;
  variant?: "bar" | "donut";
}) {
  if (variant === "donut") return <DonutChart title={title} items={items} onSelect={onSelect} />;

  const max = items[0]?.count ?? 1;

  const total = items.slice(0, 8).reduce((s, d) => s + d.count, 0);
  return (
    <section className="overflow-hidden rounded-2xl border border-fuchsia-500/20 bg-black/70 p-6 backdrop-blur">
      <h3 className="font-heading mb-4 text-xl font-semibold text-slate-100">{title}</h3>
      <div className="space-y-3">
        {items.slice(0, 8).map((item) => {
          const pct = max ? (item.count / max) * 100 : 0;
          const pctOfTotal = total ? ((item.count / total) * 100).toFixed(1) : "0";
          const accent =
            tone === "indigo"
              ? "bg-fuchsia-500"
              : tone === "emerald"
                ? "bg-pink-500"
                : "bg-cyan-400";
          return (
            <button
              key={item.label}
              onClick={() => onSelect?.(item.label)}
              className="group w-full rounded-lg px-2 py-2.5 text-left transition hover:bg-white/[0.04]"
            >
              <div className="mb-1.5 flex items-center justify-between gap-3">
                <span className="truncate text-base text-slate-200">
                  {item.label
                    .split(" ")
                    .map((token) => {
                      const lower = token.toLowerCase();
                      if (UPPERCASE_TOKENS.has(lower)) return lower.toUpperCase();
                      return token.charAt(0).toUpperCase() + token.slice(1).toLowerCase();
                    })
                    .join(" ")}
                </span>
                <span className="shrink-0 text-base font-semibold tabular-nums text-white">{item.count.toLocaleString()} <span className="font-normal text-fuchsia-400">({pctOfTotal}%)</span></span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-slate-800/80">
                <div
                  className={`h-full rounded-full ${accent} transition-all duration-500 ease-out`}
                  style={{ width: `${Math.max(4, pct)}%` }}
                />
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export default function Home() {
  const [tab, setTab] = useState<WorkspaceTab>("overview");
  const [query, setQuery] = useState(
    "Find principal data engineers in DACH with distributed systems + Spark + AWS"
  );
  const [selected, setSelected] = useState<Profile>(MOCK_PROFILES[0]);
  const [parsedFilters, setParsedFilters] = useState<string>("");
  const [aiSummary, setAiSummary] = useState<string>(selected.summary);
  const [isParsing, setIsParsing] = useState(false);
  const [isSummarizing, setIsSummarizing] = useState(false);
  const [isInsightsLoading, setIsInsightsLoading] = useState(false);
  const [isOverviewLoading, setIsOverviewLoading] = useState(false);
  const [isProfilesLoading, setIsProfilesLoading] = useState(false);
  const [aiError, setAiError] = useState<string>("");
  const [profilesError, setProfilesError] = useState<string>("");
  const [insightsError, setInsightsError] = useState<string>("");
  const [overviewError, setOverviewError] = useState<string>("");
  const [insights, setInsights] = useState<MarketInsights | null>(null);
  const [overview, setOverview] = useState<DatasetOverview | null>(null);
  const [profiles, setProfiles] = useState<Profile[]>(MOCK_PROFILES);
  const [activeDrilldown, setActiveDrilldown] = useState<string>("Recommended results");
  const [searchMeta, setSearchMeta] = useState<{ returned: number; totalMatches: number; scannedRows: number } | null>(
    null
  );
  const [relaxationNote, setRelaxationNote] = useState<string>("");
  const [strictMode, setStrictMode] = useState(false);
  const [parseMeta, setParseMeta] = useState<{ mode: string; confidence: number; warnings: string[] } | null>(
    null
  );
  const [filterOptionsFromApi, setFilterOptionsFromApi] = useState<FilterOptions | null>(null);
  const [searchFields, setSearchFields] = useState<ProfileQueryFilters>({});
  const [fullProfile, setFullProfile] = useState<Record<string, unknown> | null>(null);
  const [isFullProfileLoading, setIsFullProfileLoading] = useState(false);
  const [fullProfileError, setFullProfileError] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);

  const filterOptions = useMemo(() => {
    const api = filterOptionsFromApi;
    const hasApiData = api && (
      (api.countries?.length ?? 0) > 0 ||
      (api.industries?.length ?? 0) > 0 ||
      (api.roles?.length ?? 0) > 0
    );
    if (hasApiData) return api;
    const merged: FilterOptions = {
      countries: overview?.top_countries ?? insights?.top_countries ?? [],
      industries: overview?.top_industries ?? insights?.top_industries ?? [],
      roles: insights?.top_roles ?? [],
      skills: insights?.top_skills ?? [],
      seniorities: overview?.top_seniority ?? insights?.seniority_mix ?? [],
      cities: overview?.top_cities ?? [],
      genders: overview?.gender_distribution ?? [],
      salary_bands: insights?.salary_bands ?? [],
    };
    const hasMerged = (merged.countries?.length ?? 0) > 0 || (merged.industries?.length ?? 0) > 0;
    return hasMerged ? merged : api ?? merged;
  }, [filterOptionsFromApi, overview, insights]);

  const kpis = useMemo(() => {
    const total = overview?.profiles_count ?? 0;
    const matches = searchMeta?.totalMatches ?? 0;
    const matchPct = total ? ((matches / total) * 100).toFixed(1) : "--";
    return [
      { label: "Total Profiles", value: overview ? overview.profiles_count.toLocaleString() : "--", delta: "100% corpus" },
      { label: "Query Matches", value: searchMeta ? searchMeta.totalMatches.toLocaleString() : "--", delta: `${matchPct}% of corpus · real-time` },
      { label: "Updated Last 30d", value: overview ? overview.updated_last_30d.toLocaleString() : "--", delta: total ? `${((overview?.updated_last_30d ?? 0) / total * 100).toFixed(1)}% freshness` : "freshness" },
      { label: "Completeness Score", value: overview ? `${overview.completeness_score}%` : "--", delta: "quality" },
      { label: "Duplicate Risk", value: overview ? `${overview.duplicate_risk_rate}%` : "--", delta: "linkedin_id" },
      { label: "Contactability", value: overview ? `${overview.contactable_rate}%` : "--", delta: "contact coverage" },
    ];
  }, [overview, searchMeta]);

  async function handleParseQuery() {
    setAiError("");
    setIsParsing(true);
    void logDashboardEvent("ai_parse_started", { query });
    try {
      const data = await postJson<ParseQueryResponse>(
        "/api/ai/parse-query",
        { query }
      );
      setParsedFilters(JSON.stringify(data.parsed_filters, null, 2));
      setParseMeta({
        mode: data.parser_mode,
        confidence: data.confidence,
        warnings: data.warnings ?? [],
      });
      const parsed: Record<string, unknown> = data.parsed_filters ?? {};
      const keywordTerms = Array.isArray(parsed["keywords"])
        ? parsed["keywords"].filter((item): item is string => typeof item === "string")
        : [];
      const parsedQuery =
        typeof parsed["q"] === "string"
          ? parsed["q"]
          : keywordTerms.slice(0, 2).join(" ").trim() || undefined;
      const filters: ProfileQueryFilters = {
        industry: firstString(parsed["industries"]),
        country: firstString(parsed["locations"]),
        role: typeof parsed["role"] === "string" ? parsed["role"] : undefined,
        skill: firstString(parsed["skills_all"]) ?? firstString(parsed["skills_any"]),
        q: parsedQuery,
      };
      void fetchProfiles(filters, "Smart search");
      void logDashboardEvent("ai_parse_succeeded", {
        query,
        filters,
        parser_mode: data.parser_mode,
        confidence: data.confidence,
        strict_mode: strictMode,
      });
      setTab("discover");
    } catch (err) {
      setParsedFilters("");
      const message = err instanceof Error ? err.message : "Unable to parse query.";
      setAiError(humanizeApiError(message));
      void logDashboardEvent("ai_parse_failed", { query, message: humanizeApiError(message) });
    } finally {
      setIsParsing(false);
    }
  }

  async function handleChatSend() {
    const trimmed = chatInput.trim();
    if (!trimmed || chatLoading) return;
    const userMsg: ChatMessage = { role: "user", content: trimmed };
    setChatMessages((prev) => [...prev, userMsg]);
    setChatInput("");
    setChatLoading(true);
    try {
      const messages = [...chatMessages, userMsg].map((m) => ({ role: m.role, content: m.content }));
      const data = await postJson<{ content: string; tool_calls_used?: number }>("/api/ai/chat", {
        messages,
      });
      setChatMessages((prev) => [...prev, { role: "assistant", content: data.content }]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Chat request failed.";
      setChatMessages((prev) => [...prev, { role: "assistant", content: `Error: ${msg}` }]);
    } finally {
      setChatLoading(false);
    }
  }

  async function handleSummarizeProfile(profile: Profile) {
    setAiError("");
    setIsSummarizing(true);
      setSelected(profile);
    void logDashboardEvent("ai_summarize_started", {
      profile_id: profile.id,
      profile_name: profile.name,
    });
    try {
      const data = await postJson<{ summary: string }>("/api/ai/summarize-profile", {
        profile: {
          full_name: profile.name,
          job_title: profile.role,
          job_company_name: profile.company,
          location_name: profile.location,
          skills: profile.skills,
          summary: profile.summary,
          inferred_years_experience: profile.experienceYears,
        },
      });
      setAiSummary(data.summary || "No summary returned.");
      void logDashboardEvent("ai_summarize_succeeded", {
        profile_id: profile.id,
        profile_name: profile.name,
      });
    } catch (err) {
      setAiSummary(profile.summary);
      const message = err instanceof Error ? err.message : "Unable to summarize profile.";
      setAiError(humanizeApiError(message));
      void logDashboardEvent("ai_summarize_failed", {
        profile_id: profile.id,
        profile_name: profile.name,
        message: humanizeApiError(message),
      });
    } finally {
      setIsSummarizing(false);
    }
  }

  async function fetchProfiles(filters: ProfileQueryFilters, drilldownLabel: string) {
    setProfilesError("");
    setRelaxationNote("");
    setIsProfilesLoading(true);
    try {
      const fallbackPlan = buildRelaxationPlan(filters, strictMode);
      let chosenData: ProfilesSearchResponse | null = null;
      let chosenPlanLabel = "strict match";
      let chosenPlanIndex = -1;
      let lastData: ProfilesSearchResponse | null = null;

      for (let idx = 0; idx < fallbackPlan.length; idx += 1) {
        const plan = fallbackPlan[idx];
        const data = await loadProfilesFromApi(plan.filters);
        lastData = data;
        if (data.returned > 0) {
          chosenData = data;
          chosenPlanLabel = plan.label;
          chosenPlanIndex = idx;
          break;
        }
      }

      const data = chosenData ?? lastData;
      const nextProfiles = (data?.profiles ?? []).map(toDisplayProfile);
      setProfiles(nextProfiles);
      const nextSelected = nextProfiles[0] ?? selected;
      setSelected(nextSelected);
      setAiSummary(isRawData(nextSelected.summary) ? AI_MATCH_PLACEHOLDER : nextSelected.summary);
      setSearchMeta(
        data
          ? { returned: data.returned, totalMatches: data.total_matches, scannedRows: data.scanned_rows }
          : { returned: 0, totalMatches: 0, scannedRows: 0 }
      );
      const usedFallback = chosenPlanIndex > 0;
      if (usedFallback) {
        setRelaxationNote("Showing closest matching profiles.");
      } else if ((data?.returned ?? 0) === 0) {
        setRelaxationNote("No matches found.");
      }
      setActiveDrilldown(drilldownLabel);
      void logDashboardEvent("profiles_loaded", {
        drilldown: drilldownLabel,
        returned: data?.returned ?? 0,
        scanned_rows: data?.scanned_rows ?? 0,
        relaxation: chosenPlanLabel,
        filters,
        strict_mode: strictMode,
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to load profiles.";
      setProfilesError(humanizeApiError(message));
      void logDashboardEvent("profiles_load_failed", {
        drilldown: drilldownLabel,
        message: humanizeApiError(message),
        filters,
        strict_mode: strictMode,
      });
    } finally {
      setIsProfilesLoading(false);
    }
  }

  function applyDrilldown(kind: DrilldownFilterKey, label: string) {
    const filters: ProfileQueryFilters = {};
    if (kind === "industry") filters.industry = label;
    if (kind === "country") filters.country = label;
    if (kind === "role") filters.role = label;
    if (kind === "skill") filters.skill = label;
    if (kind === "city") filters.city = label;
    if (kind === "seniority") filters.seniority = label;
    if (kind === "salary_band") filters.salary_band = label;
    setTab("discover");
    setSearchFields((f) => ({ ...f, ...filters }));
    void fetchProfiles(filters, `${kind}: ${label}`);
  }

  useEffect(() => {
    let cancelled = false;
    async function loadOverview() {
      setOverviewError("");
      setIsOverviewLoading(true);
      try {
        const data = await getJson<DatasetOverview>("/api/insights/dataset-overview");
        if (!cancelled) {
          setOverview(data);
          void logDashboardEvent("dataset_overview_loaded", {
            profiles_count: data.profiles_count,
            files_scanned: data.files_scanned,
            column_count: data.column_count,
            truncated: data.truncated,
          });
        }
      } catch (err) {
        if (!cancelled) {
          const message = err instanceof Error ? err.message : "Unable to load dataset overview.";
          setOverviewError(humanizeApiError(message));
        }
      } finally {
        if (!cancelled) {
          setIsOverviewLoading(false);
        }
      }
    }
    void loadOverview();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (tab !== "market") return;
    let cancelled = false;
    const params = new URLSearchParams();
    const f = searchFields;
    if (f.q) params.set("q", f.q);
    if (f.industry) params.set("industry", f.industry);
    if (f.country) params.set("country", f.country);
    if (f.role) params.set("role", f.role);
    if (f.skill) params.set("skill", f.skill);
    if (f.city) params.set("city", f.city);
    if (f.seniority) params.set("seniority", f.seniority);
    if (f.salary_band) params.set("salary_band", f.salary_band);
    const query = params.toString();
    async function loadInsights() {
      setInsightsError("");
      setIsInsightsLoading(true);
      try {
        const url = `/api/insights/market${query ? `?${query}` : ""}`;
        const data = await getJson<MarketInsights>(url);
        if (!cancelled) {
          setInsights(data);
          void logDashboardEvent("market_insights_loaded", {
            profiles_count: data.profiles_count,
            has_filters: !!query,
            truncated: data.truncated,
          });
        }
      } catch (err) {
        if (!cancelled) {
          const message = err instanceof Error ? err.message : "Unable to load market insights.";
          setInsightsError(humanizeApiError(message));
          void logDashboardEvent("market_insights_failed", { message: humanizeApiError(message) });
        }
      } finally {
        if (!cancelled) setIsInsightsLoading(false);
      }
    }
    void loadInsights();
    return () => {
      cancelled = true;
    };
  }, [tab, searchFields]);

  useEffect(() => {
    void fetchProfiles({}, "Recommended results");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const data = await getJson<FilterOptions>("/api/filters/options");
        if (!cancelled) setFilterOptionsFromApi(data);
      } catch {
        // Fallback: filterOptions will use overview + insights data
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  function applySearchFields(fields: ProfileQueryFilters, label: string) {
    const hasAny = Object.values(fields).some((v) => v && String(v).trim());
    void fetchProfiles(hasAny ? fields : {}, label || "Recommended results");
  }

  function getExportUrl(format: "csv" | "xlsx"): string {
    const params = new URLSearchParams();
    params.set("format", format);
    const f = searchFields;
    if (f.q) params.set("q", f.q);
    if (f.industry) params.set("industry", f.industry);
    if (f.country) params.set("country", f.country);
    if (f.role) params.set("role", f.role);
    if (f.skill) params.set("skill", f.skill);
    if (f.name) params.set("name", f.name);
    if (f.email) params.set("email", f.email);
    if (f.phone) params.set("phone", f.phone);
    if (f.gender) params.set("gender", f.gender);
    if (f.city) params.set("city", f.city);
    if (f.seniority) params.set("seniority", f.seniority);
    if (f.salary_band) params.set("salary_band", f.salary_band);
    return `${API_BASE_URL}/api/profiles/export?${params.toString()}`;
  }

  function handleDownload(format: "csv" | "xlsx") {
    const url = getExportUrl(format);
    const a = document.createElement("a");
    a.href = url;
    a.download = `profiles_export.${format}`;
    a.rel = "noopener noreferrer";
    a.target = "_blank";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  useEffect(() => {
    if (!selected?.id) {
      setFullProfile(null);
      setFullProfileError(false);
      return;
    }
    let cancelled = false;
    setIsFullProfileLoading(true);
    setFullProfile(null);
    setFullProfileError(false);
    getJson<Record<string, unknown>>(`/api/profiles/${encodeURIComponent(selected.id)}`)
      .then((data) => {
        if (!cancelled) {
          setFullProfile(data);
          setFullProfileError(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setFullProfile(null);
          setFullProfileError(true);
        }
      })
      .finally(() => {
        if (!cancelled) setIsFullProfileLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selected?.id]);

  return (
    <>
      <style>{`
        @keyframes grid-pulse {
          0%, 100% { opacity: 0.12; }
          50% { opacity: 0.22; }
        }
        @keyframes scanline-move {
          0% { background-position: 0 0; }
          100% { background-position: 0 8px; }
        }
        .cyber-grid { animation: grid-pulse 6s ease-in-out infinite; }
        .cyber-scanline { animation: scanline-move 8s linear infinite; }
      `}</style>
      <div className="relative min-h-screen overflow-hidden bg-black text-slate-100">
        <div
          className="cyber-scanline pointer-events-none absolute inset-0 z-[1] opacity-[0.03]"
          style={{
            backgroundImage: "repeating-linear-gradient(0deg, transparent, transparent 2px, rgba(255,255,255,0.1) 2px, rgba(255,255,255,0.1) 4px)",
            backgroundSize: "100% 8px",
          }}
        />
        <div
          className="cyber-grid pointer-events-none absolute inset-0 z-[1]"
          style={{
            backgroundImage: "linear-gradient(rgba(236,72,251,0.2) 1px, transparent 1px), linear-gradient(90deg, rgba(236,72,251,0.2) 1px, transparent 1px)",
            backgroundSize: "32px 32px",
          }}
        />
        <div className="pointer-events-none absolute left-0 top-0 z-[1] h-20 w-20 border-l-2 border-t-2 border-fuchsia-500/40" />
        <div className="pointer-events-none absolute right-0 top-0 z-[1] h-20 w-20 border-r-2 border-t-2 border-fuchsia-500/40" />
        <div className="pointer-events-none absolute -right-32 top-0 h-[400px] w-[400px] rounded-full bg-fuchsia-500/10 blur-[150px]" />
        <div className="pointer-events-none absolute bottom-0 -left-32 h-[320px] w-[320px] rounded-full bg-pink-500/8 blur-[120px]" />
        <div className="relative z-10 mx-auto w-full max-w-[1750px] p-4 lg:p-6">
        <header className="mb-4 flex flex-wrap items-center gap-3 rounded-2xl border border-fuchsia-500/30 bg-black/80 p-4 backdrop-blur"
          style={{ boxShadow: "0 0 30px rgba(236,72,251,0.1), inset 0 0 60px rgba(236,72,251,0.02)" }}>
          <div className="min-w-52">
            <p className="font-heading text-base font-medium uppercase tracking-[0.2em] text-fuchsia-400">Profile Intelligence Pro</p>
            <h1 className="font-heading text-3xl font-bold tracking-tight text-white md:text-4xl"
              style={{ textShadow: "0 0 20px rgba(236,72,251,0.3)" }}>
              {tab === "overview" ? "Dataset Overview" : tab === "discover" ? "Discover Workspace" : "Market Insights"}
            </h1>
          </div>
          {tab === "discover" ? (
            <div className="flex flex-1 flex-wrap items-center gap-2">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="h-10 flex-1 min-w-[200px] rounded-lg border border-fuchsia-500/40 bg-black/60 px-3 text-base text-white outline-none ring-fuchsia-400 transition focus:ring-2 placeholder-slate-500"
                placeholder="Or use natural language: e.g. data engineers in Berlin..."
              />
              <button
                onClick={handleParseQuery}
                disabled={isParsing}
                className="h-10 rounded-lg bg-gradient-to-r from-fuchsia-500 to-pink-600 px-3 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isParsing ? "..." : "AI Search"}
              </button>
              <button
                onClick={() => setStrictMode((prev) => !prev)}
                className={`h-10 rounded-lg px-3 text-sm ring-1 ${
                  strictMode
                    ? "bg-amber-500/20 text-amber-200 ring-amber-400/50"
                    : "bg-black/60 text-slate-200 ring-fuchsia-500/20"
                }`}
              >
                {strictMode ? "Strict" : "Relaxed"}
              </button>
            </div>
          ) : (
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="h-11 flex-1 rounded-xl border border-fuchsia-500/40 bg-black/60 px-4 text-base text-white outline-none ring-fuchsia-400 transition focus:ring-2 placeholder-slate-500"
              placeholder="Ask or search anything..."
            />
          )}
          {tab !== "discover" && (
            <>
              <button
                onClick={handleParseQuery}
                disabled={isParsing}
                className="h-11 rounded-xl bg-gradient-to-r from-fuchsia-500 to-pink-600 px-4 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isParsing ? "Searching..." : "Search"}
              </button>
              <button
                onClick={() => setStrictMode((prev) => !prev)}
                className={`h-11 rounded-xl px-4 text-sm ring-1 ${
                  strictMode
                    ? "bg-amber-500/20 text-amber-200 ring-amber-400/50"
                    : "bg-black/60 text-slate-200 ring-fuchsia-500/20"
                }`}
              >
                Precision Mode: {strictMode ? "On" : "Off"}
              </button>
            </>
          )}
        </header>
        {aiError && tab === "discover" && (
          <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-950/30 p-3 text-sm text-amber-200">
            {aiError}
          </div>
        )}

        <div className="mb-4 flex flex-wrap gap-2">
          <button
            onClick={() => {
              setTab("overview");
              void logDashboardEvent("tab_changed", { tab: "overview" });
            }}
            className={`rounded-lg px-4 py-2.5 text-base font-medium ${
              tab === "overview"
                ? "bg-fuchsia-500/20 text-fuchsia-200 ring-1 ring-fuchsia-400/50"
                : "bg-black/60 text-slate-400 ring-1 ring-fuchsia-500/20 hover:text-slate-200"
            }`}
          >
            Dataset Overview
          </button>
          <button
            onClick={() => {
              setTab("discover");
              void logDashboardEvent("tab_changed", { tab: "discover" });
            }}
            className={`rounded-lg px-4 py-2.5 text-base font-medium ${
              tab === "discover"
                ? "bg-fuchsia-500/20 text-fuchsia-200 ring-1 ring-fuchsia-400/50"
                : "bg-black/60 text-slate-400 ring-1 ring-fuchsia-500/20 hover:text-slate-200"
            }`}
          >
            Discover
          </button>
          <button
            onClick={() => {
              setTab("market");
              void logDashboardEvent("tab_changed", { tab: "market" });
            }}
            className={`rounded-lg px-4 py-2.5 text-base font-medium ${
              tab === "market"
                ? "bg-fuchsia-500/20 text-fuchsia-200 ring-1 ring-fuchsia-400/50"
                : "bg-black/60 text-slate-400 ring-1 ring-fuchsia-500/20 hover:text-slate-200"
            }`}
          >
            Market Insights
          </button>
        </div>

        {tab === "overview" && (
          <div className="space-y-4">
            <p className="text-base text-slate-400">
              Data inventory &amp; quality—completeness, coverage, and schema metrics for your profile corpus.
            </p>
            <section className="grid grid-cols-1 gap-4 md:grid-cols-3 xl:grid-cols-6">
              {[
                { label: "Profiles", value: overview?.profiles_count.toLocaleString() ?? "--", pct: overview ? "100% of corpus" : null },
                { label: "Files", value: overview?.files_scanned.toLocaleString() ?? "--", pct: "indexed" },
                { label: "Schema Fields", value: overview?.column_count.toLocaleString() ?? "--", pct: null },
                { label: "Completeness", value: overview ? `${overview.completeness_score}%` : "--", pct: "quality" },
                { label: "Contactability", value: overview ? `${overview.contactable_rate}%` : "--", pct: "coverage" },
                { label: "Processing Mode", value: overview ? (overview.truncated ? "Sampled" : "Full") : "--", pct: null },
              ].map((m) => (
                <article key={m.label} className="min-w-0 overflow-visible rounded-2xl border border-fuchsia-500/20 bg-black/70 p-6 backdrop-blur">
                  <p className="font-heading text-base font-medium text-slate-300">{m.label}</p>
                  <p className="mt-2 min-w-0 overflow-visible font-heading text-2xl font-bold tabular-nums tracking-tight text-white md:text-3xl xl:text-4xl">{m.value}</p>
                  {m.pct && <p className="mt-1.5 text-base text-fuchsia-400/90">{m.pct}</p>}
                </article>
              ))}
            </section>

            {isOverviewLoading && (
              <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-6 text-sm text-slate-300">
                Loading dataset overview...
              </section>
            )}

            {!isOverviewLoading && overview && (
              <>
                <section className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
                  {[
                    { label: "LinkedIn Coverage", value: `${overview.linkedin_coverage_rate}%`, pct: "of profiles" },
                    { label: "Location Coverage", value: `${overview.location_coverage_rate}%`, pct: "of profiles" },
                    { label: "Company Coverage", value: `${overview.company_coverage_rate}%`, pct: "of profiles" },
                    { label: "Role Coverage", value: `${overview.role_coverage_rate}%`, pct: "of profiles" },
                  ].map((m) => (
                    <article key={m.label} className="min-w-0 overflow-visible rounded-2xl border border-fuchsia-500/20 bg-black/70 p-6 backdrop-blur">
                      <p className="font-heading text-base font-medium text-slate-300">{m.label}</p>
                      <p className="mt-2 min-w-0 overflow-visible font-heading text-2xl font-bold tabular-nums tracking-tight text-white md:text-3xl xl:text-4xl">{m.value}</p>
                      <p className="mt-1.5 text-base text-fuchsia-400/90">{m.pct}</p>
                    </article>
                  ))}
                </section>

                <section className="grid grid-cols-1 gap-4 xl:grid-cols-3">
                  <TopList title="Top Countries" items={overview.top_countries} tone="indigo" onSelect={(l) => applyDrilldown("country", l)} />
                  <TopList title="Top Industries" items={overview.top_industries} tone="cyan" onSelect={(l) => applyDrilldown("industry", l)} />
                  <TopList title="Seniority Mix" items={overview.top_seniority} variant="donut" onSelect={(l) => applyDrilldown("seniority", l)} />
                </section>
                {(overview.top_cities?.length ?? 0) > 0 && (
                  <section className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                    <TopList title="Top Cities" items={overview.top_cities ?? []} tone="indigo" onSelect={(l) => applyDrilldown("city", l)} />
                    <TopList title="Gender Distribution" items={overview.gender_distribution ?? []} variant="donut" />
                  </section>
                )}
              </>
            )}

            {overviewError && (
              <section className="rounded-2xl border border-red-500/40 bg-red-950/40 p-3 text-sm text-red-200">
                {overviewError}
              </section>
            )}
          </div>
        )}

        {tab === "discover" && (
          <div className="space-y-4">
          <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 p-5 backdrop-blur">
            <h2 className="font-heading mb-4 text-xl font-semibold text-slate-100">Multi-Field Search</h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
              <div>
                <label className="mb-1 block text-base text-slate-300">Name</label>
                <input
                  value={searchFields.name ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, name: e.target.value || undefined }))}
                  placeholder="Full name"
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-base text-slate-200 placeholder-slate-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Email</label>
                <input
                  value={searchFields.email ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, email: e.target.value || undefined }))}
                  placeholder="Email"
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-base text-slate-200 placeholder-slate-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Phone</label>
                <input
                  value={searchFields.phone ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, phone: e.target.value || undefined }))}
                  placeholder="Phone"
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-base text-slate-200 placeholder-slate-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Country</label>
                <select
                  value={searchFields.country ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, country: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All countries</option>
                  {(filterOptions?.countries ?? []).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)} ({o.count.toLocaleString()})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">City</label>
                <select
                  value={searchFields.city ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, city: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All cities</option>
                  {(filterOptions?.cities ?? []).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)} ({o.count.toLocaleString()})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Gender</label>
                <select
                  value={searchFields.gender ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, gender: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All</option>
                  {(filterOptions?.genders ?? []).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)} ({o.count.toLocaleString()})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Role / Job Title</label>
                <select
                  value={searchFields.role ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, role: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All roles</option>
                  {(filterOptions?.roles ?? []).slice(0, 50).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Industry</label>
                <select
                  value={searchFields.industry ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, industry: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All industries</option>
                  {(filterOptions?.industries ?? []).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)} ({o.count.toLocaleString()})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Seniority</label>
                <select
                  value={searchFields.seniority ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, seniority: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All</option>
                  {(filterOptions?.seniorities ?? []).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)} ({o.count.toLocaleString()})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-base text-slate-300">Compensation</label>
                <select
                  value={searchFields.salary_band ?? ""}
                  onChange={(e) => setSearchFields((f) => ({ ...f, salary_band: e.target.value || undefined }))}
                  className="w-full rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-slate-200"
                >
                  <option value="">All</option>
                  {(filterOptions?.salary_bands ?? []).map((o) => (
                    <option key={o.label} value={o.label}>
                      {formatLabel(o.label)} ({o.count.toLocaleString()})
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="mt-3 flex gap-2">
              <button
                onClick={() => applySearchFields(searchFields, "Field search")}
                className="rounded-lg bg-gradient-to-r from-fuchsia-500 to-pink-600 px-4 py-2 text-sm font-medium text-white hover:opacity-90"
              >
                Apply Filters
              </button>
              <button
                onClick={() => {
                  setSearchFields({});
                  applySearchFields({}, "Recommended results");
                }}
                className="rounded-lg border border-fuchsia-500/30 px-4 py-2 text-sm text-slate-300 hover:bg-fuchsia-500/10"
              >
                Clear
              </button>
            </div>
          </section>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_340px]">
          <main className="space-y-4">
            <section className="overflow-visible grid grid-cols-1 gap-3 md:grid-cols-2 2xl:grid-cols-6">
              {kpis.map((kpi) => (
                <article key={kpi.label} className="min-w-0 overflow-visible rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-6">
                  <p className="font-heading text-base font-medium text-slate-300">{kpi.label}</p>
                  <p className="mt-2 min-w-0 overflow-visible font-heading text-2xl font-bold tabular-nums tracking-tight text-white md:text-3xl xl:text-4xl">{kpi.value}</p>
                  <p className="mt-2 text-base text-fuchsia-400">{kpi.delta}</p>
                </article>
              ))}
            </section>

            <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-heading text-xl font-semibold">Advanced Results</h2>
                <div className="flex items-center gap-2">
                  <span className="text-base text-slate-300">
                    {isProfilesLoading
                      ? "Loading..."
                      : `Showing ${profiles.length} of ${searchMeta?.totalMatches ?? 0} profiles`}
                  </span>
                  <button
                    onClick={() => handleDownload("csv")}
                    className="rounded-md border border-fuchsia-500/50 bg-fuchsia-500/20 px-2 py-1 text-xs font-medium text-fuchsia-200 hover:bg-fuchsia-500/30"
                  >
                    Download CSV
                  </button>
                  <button
                    onClick={() => handleDownload("xlsx")}
                    className="rounded-md border border-fuchsia-500/50 bg-fuchsia-500/20 px-2 py-1 text-xs font-medium text-fuchsia-200 hover:bg-fuchsia-500/30"
                  >
                    Download Excel
                  </button>
                </div>
              </div>
              <div className="mb-3 flex flex-wrap gap-2 text-base text-slate-300">
                <span className="rounded-md border border-fuchsia-500/20 px-2 py-1">
                  {activeDrilldown}
                </span>
                {searchMeta && SHOW_DEBUG && (
                  <span className="rounded-md border border-fuchsia-500/20 px-2 py-1">
                    scanned {searchMeta.scannedRows.toLocaleString()} rows
                  </span>
                )}
              </div>
              {relaxationNote && (
                <div className="mb-2 rounded-md border border-amber-500/40 bg-amber-950/30 px-2 py-1 text-xs text-amber-200">
                  {relaxationNote}
                </div>
              )}
              <div className="overflow-auto">
                <table className="min-w-full text-left text-xs">
                  <thead className="text-slate-400">
                    <tr>
                      <th className="px-2 py-2">Name</th>
                      <th className="px-2 py-2">Role</th>
                      <th className="px-2 py-2">Company</th>
                      <th className="px-2 py-2">Location</th>
                      <th className="px-2 py-2">Skills</th>
                      <th className="px-2 py-2">Seniority</th>
                      <th className="px-2 py-2">Exp</th>
                      <th className="px-2 py-2">Match</th>
                      <th className="px-2 py-2">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profiles.map((profile) => (
                      <tr
                        key={profile.id}
                        className={`border-t border-white/10 ${selected.id === profile.id ? "bg-fuchsia-500/10" : ""}`}
                      >
                        <td className="px-2 py-2 font-medium">{profile.name}</td>
                        <td className="px-2 py-2">{profile.role}</td>
                        <td className="px-2 py-2">{profile.company}</td>
                        <td className="px-2 py-2">{profile.location}</td>
                        <td className="px-2 py-2">{profile.skills.join(", ")}</td>
                        <td className="px-2 py-2">{profile.seniority}</td>
                        <td className="px-2 py-2">{profile.experienceYears}y</td>
                        <td className="px-2 py-2">{profile.match}%</td>
                        <td className="px-2 py-2">
                          <div className="flex gap-2">
                            <button
                              onClick={() => {
                                setSelected(profile);
                                setAiSummary(isRawData(profile.summary) ? AI_MATCH_PLACEHOLDER : profile.summary);
                              }}
                              className="rounded-md border border-white/20 px-2 py-1"
                            >
                              Open 360
                            </button>
                            <button
                              onClick={() => handleSummarizeProfile(profile)}
                              disabled={isSummarizing}
                              className="rounded-md bg-indigo-500/80 px-2 py-1 disabled:opacity-60"
                            >
                              {isSummarizing && selected.id === profile.id ? "Summarizing..." : "Explain Match"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                    {!isProfilesLoading && profiles.length === 0 && (
                      <tr className="border-t border-white/10">
                        <td className="px-2 py-4 text-slate-400" colSpan={9}>
                          No profiles found for the current drill-down.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
            {profilesError && (
              <section className="rounded-2xl border border-red-500/40 bg-red-950/40 p-3 text-sm text-red-200">
                {profilesError}
              </section>
            )}

            {parsedFilters && SHOW_DEBUG && (
              <section className="rounded-2xl border border-fuchsia-500/30 bg-black/70 p-3">
                <h3 className="mb-2 text-sm font-semibold text-cyan-300">Parsed Filters (Groq)</h3>
                {parseMeta && (
                  <div className="mb-2 flex flex-wrap gap-2 text-xs">
                    <span className="rounded-md border border-cyan-400/30 px-2 py-1 text-cyan-200">
                      mode: {parseMeta.mode}
                    </span>
                    <span
                      className={`rounded-md border px-2 py-1 ${
                        parseMeta.confidence < 0.6
                          ? "border-amber-400/40 text-amber-200"
                          : "border-fuchsia-400/40 text-fuchsia-200"
                      }`}
                    >
                      confidence: {(parseMeta.confidence * 100).toFixed(0)}%
                    </span>
                  </div>
                )}
                {parseMeta?.warnings?.length ? (
                  <div className="mb-2 rounded-md border border-amber-500/40 bg-amber-950/30 p-2 text-xs text-amber-200">
                    {parseMeta.warnings.join(" ")}
                  </div>
                ) : null}
                <pre className="overflow-auto text-xs whitespace-pre-wrap text-cyan-100">{parsedFilters}</pre>
              </section>
            )}
          </main>

          <aside className="flex max-h-[calc(100vh-12rem)] flex-col rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
            <h2 className="font-heading text-lg font-semibold">Selected Profile 360</h2>
            <p className="mt-3 font-heading text-xl font-semibold">{selected.name}</p>
            <p className="text-base text-slate-300">
              {selected.role} at {selected.company}
            </p>
            <p className="text-base text-slate-300">{selected.location}</p>

            <div className="mt-4 rounded-xl border border-fuchsia-500/20 bg-black/60 p-4">
              <p className="text-sm font-medium text-slate-400" title="Why this profile matches your search—generated by AI based on skills, experience, and location">
                AI Match Rationale
              </p>
              <p className="mt-2 text-base leading-relaxed text-slate-200">
                {isRawData(aiSummary) ? AI_MATCH_PLACEHOLDER : aiSummary}
              </p>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3">
              <div className="rounded-lg border border-fuchsia-500/20 bg-black/60 p-3">
                <p className="text-sm font-medium text-slate-400">Confidence</p>
                <p className="mt-1 text-lg font-semibold text-fuchsia-400">{selected.confidence}</p>
              </div>
              <div className="rounded-lg border border-fuchsia-500/20 bg-black/60 p-3">
                <p className="text-sm font-medium text-slate-400">Last Activity</p>
                <p className="mt-1 text-lg font-semibold">{selected.lastActivity}</p>
              </div>
            </div>

            <div className="mt-4 flex-1 overflow-auto rounded-xl border border-fuchsia-500/20 bg-black/60">
              <p className="sticky top-0 border-b border-fuchsia-500/20 bg-black/80 px-4 py-2.5 text-sm font-medium text-slate-400">
                Full Profile
              </p>
              <div className="max-h-[36rem] overflow-y-auto p-4">
                {isFullProfileLoading ? (
                  <p className="text-sm text-slate-400">Loading full profile...</p>
                ) : fullProfileError ? (
                  <p className="text-sm text-amber-400">Full profile not found.</p>
                ) : fullProfile ? (
                  <div className="whitespace-pre-wrap text-base leading-relaxed text-slate-200">
                    {profileToNarrative(fullProfile)}
                  </div>
                ) : (
                  <p className="text-sm text-slate-500">Select a profile to view full data.</p>
                )}
              </div>
            </div>
          </aside>
          </div>
          </div>
        )}

        {tab === "market" && (
          <div className="space-y-4">
            <p className="text-base text-slate-400">
              Talent market intelligence—roles, skills, salary bands, and talent pool composition. Apply filters in Discover to see insights for that subset.
            </p>
            {insights?.active_filters && Object.keys(insights.active_filters).length > 0 && (
              <div className="rounded-lg border border-fuchsia-500/30 bg-fuchsia-950/20 px-3 py-2 text-xs text-fuchsia-200">
                <span className="font-medium">Active filters:</span>{" "}
                {Object.entries(insights.active_filters)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" • ")}
              </div>
            )}
            <section className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <article className="min-w-0 overflow-visible rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                <p className="font-heading text-base font-medium text-slate-300">Profiles Processed</p>
                <p className="mt-2 min-w-0 overflow-visible font-heading text-2xl font-bold tabular-nums tracking-tight text-white md:text-3xl xl:text-4xl">
                  {insights ? insights.profiles_count.toLocaleString() : "--"}
                </p>
                <p className="mt-1.5 text-base text-fuchsia-400/90">100% of corpus</p>
              </article>
              <article className="min-w-0 overflow-visible rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                <p className="font-heading text-base font-medium text-slate-300">Files Scanned</p>
                <p className="mt-2 min-w-0 overflow-visible font-heading text-2xl font-bold tabular-nums tracking-tight text-white md:text-3xl xl:text-4xl">
                  {insights ? insights.files_scanned.toLocaleString() : "--"}
                </p>
                <p className="mt-1.5 text-base text-fuchsia-400/90">indexed</p>
              </article>
              <article className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                <p className="font-heading text-base font-medium text-slate-300">Processing Mode</p>
                <p className="mt-2 font-heading text-2xl font-bold text-white">
                  {insights ? (insights.truncated ? "Sampled" : "Full") : "--"}
                </p>
              </article>
            </section>

            {isInsightsLoading && (
              <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-6 text-sm text-slate-300">
                Loading market insights from profile corpus...
              </section>
            )}

            {!isInsightsLoading && insights && (
              <>
                <section className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                  <TopList
                    title="Top Industries"
                    items={insights.top_industries}
                    tone="cyan"
                    onSelect={(label) => applyDrilldown("industry", label)}
                  />
                  <TopList
                    title="Top Countries"
                    items={insights.top_countries}
                    tone="indigo"
                    onSelect={(label) => applyDrilldown("country", label)}
                  />
                  <TopList
                    title="Top Roles"
                    items={insights.top_roles}
                    tone="emerald"
                    onSelect={(label) => applyDrilldown("role", label)}
                  />
                  <TopList
                    title="Top Skills"
                    items={insights.top_skills}
                    tone="cyan"
                    onSelect={(label) => applyDrilldown("skill", label)}
                  />
<TopList title="Seniority Mix" items={insights.seniority_mix} variant="donut" onSelect={(l) => applyDrilldown("seniority", l)} />
                <TopList title="Salary Band Distribution" items={insights.salary_bands} variant="donut" onSelect={(l) => applyDrilldown("salary_band", l)} />
                </section>

                {(insights.salary_benchmarks?.length ?? 0) > 0 && (
                  <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                    <h3 className="font-heading mb-4 text-xl font-semibold">Salary Benchmarks (avg inferred)</h3>
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      {(() => {
                        const benchTotal = insights.salary_benchmarks!.reduce((s, x) => s + x.profile_count, 0);
                        return insights.salary_benchmarks!.slice(0, 8).map((b, i) => {
                          const pct = benchTotal ? ((b.profile_count / benchTotal) * 100).toFixed(1) : "0";
                          return (
                        <div key={i} className="rounded-lg border border-fuchsia-500/20 bg-black/60 p-3">
                          <p className="text-base text-slate-300">{formatLabel(b.segment_value)}</p>
                          <p className="mt-1 text-xl font-bold text-fuchsia-400">${(b.avg_salary / 1000).toFixed(0)}k</p>
                          <p className="mt-1 text-sm text-slate-500">{b.profile_count.toLocaleString()} ({pct}%)</p>
                        </div>
                      );});
                      })()}
                    </div>
                  </section>
                )}

                {(insights.top_employers?.length ?? 0) > 0 && (
                  <TopList title="Top Employers" items={insights.top_employers!} tone="emerald" />
                )}

                {(insights.industry_country_matrix?.length ?? 0) > 0 && (
                  <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                    <h3 className="font-heading mb-4 text-xl font-semibold">Industry × Country</h3>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                      {(() => {
                        const matrixTotal = insights.industry_country_matrix!.slice(0, 12).reduce((s, x) => s + x.count, 0);
                        return insights.industry_country_matrix!.slice(0, 12).map((m, i) => {
                          const pct = matrixTotal ? ((m.count / matrixTotal) * 100).toFixed(1) : "0";
                          return (
                        <div key={i} className="rounded-lg border border-fuchsia-500/20 bg-black/60 px-4 py-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-base text-slate-300">{formatLabel(m.industry)}</span>
                            <span className="shrink-0 text-base font-semibold text-fuchsia-400">{m.count.toLocaleString()} ({pct}%)</span>
                          </div>
                          <p className="mt-1 truncate text-sm text-slate-500">{formatLabel(m.country)}</p>
                        </div>
                      );});
                      })()}
                    </div>
                  </section>
                )}

                {(insights.skill_clusters?.length ?? 0) > 0 && (
                  <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                    <h3 className="font-heading mb-4 text-xl font-semibold">Skill Clusters</h3>
                    <div className="flex flex-wrap gap-3">
                      {(() => {
                        const clusterTotal = insights.skill_clusters!.reduce((s, x) => s + x.count, 0);
                        return insights.skill_clusters!.map((c, i) => {
                          const pct = clusterTotal ? ((c.count / clusterTotal) * 100).toFixed(1) : "0";
                          return (
                        <div key={i} className="rounded-lg border border-fuchsia-500/30 bg-fuchsia-950/20 px-4 py-2.5">
                          <span className="text-base font-medium text-fuchsia-200">{formatLabel(c.cluster)}</span>
                          <span className="ml-2 text-base text-slate-400">{c.count.toLocaleString()} ({pct}%)</span>
                        </div>
                      );});
                      })()}
                    </div>
                  </section>
                )}

                {(insights.updated_last_30d_by_industry?.length ?? 0) > 0 && (
                  <TopList title="Recently Updated (30d) by Industry" items={insights.updated_last_30d_by_industry!} tone="indigo" />
                )}

                {((insights.contactability_by_industry?.length ?? 0) > 0 || (insights.contactability_by_role?.length ?? 0) > 0) && (
                  <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {(insights.contactability_by_industry?.length ?? 0) > 0 && (
                      <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                        <h3 className="font-heading mb-4 text-xl font-semibold">Contactability by Industry</h3>
                        <div className="space-y-3">
                          {insights.contactability_by_industry!.slice(0, 6).map((c, i) => (
                            <div key={i} className="flex items-center justify-between text-base">
                              <span className="truncate text-slate-300">{formatLabel(c.segment_value)}</span>
                              <span className="ml-2 text-fuchsia-400">{c.rate_pct}%</span>
                              <span className="ml-2 text-slate-500">({c.contactable}/{c.total})</span>
                            </div>
                          ))}
                        </div>
                      </section>
                    )}
                    {(insights.contactability_by_role?.length ?? 0) > 0 && (
                      <section className="rounded-2xl border border-fuchsia-500/20 bg-black/70 backdrop-blur p-5">
                        <h3 className="font-heading mb-4 text-xl font-semibold">Contactability by Role</h3>
                        <div className="space-y-3">
                          {insights.contactability_by_role!.slice(0, 6).map((c, i) => (
                            <div key={i} className="flex items-center justify-between text-base">
                              <span className="truncate text-slate-300">{formatLabel(c.segment_value)}</span>
                              <span className="ml-2 text-fuchsia-400">{c.rate_pct}%</span>
                              <span className="ml-2 text-slate-500">({c.contactable}/{c.total})</span>
                            </div>
                          ))}
                        </div>
                      </section>
                    )}
                  </section>
                )}
              </>
            )}
            {insightsError && (
              <section className="rounded-2xl border border-red-500/40 bg-red-950/40 p-3 text-sm text-red-200">
                {insightsError}
              </section>
            )}
          </div>
        )}
      </div>

        {/* Chat assistant */}
        <div className="fixed bottom-6 right-6 z-50 flex flex-col items-end gap-2">
          {chatOpen && (
            <div
              className="flex h-[420px] w-[380px] flex-col overflow-hidden rounded-2xl border border-fuchsia-500/30 bg-black/95 shadow-xl backdrop-blur"
              style={{ boxShadow: "0 0 40px rgba(236,72,251,0.15)" }}
            >
              <div className="flex items-center justify-between border-b border-fuchsia-500/20 px-4 py-3">
                <span className="font-heading text-base font-semibold text-fuchsia-200">Data Assistant</span>
                <button
                  onClick={() => setChatOpen(false)}
                  className="rounded p-1 text-slate-400 hover:bg-white/10 hover:text-white"
                  aria-label="Close chat"
                >
                  ✕
                </button>
              </div>
              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {chatMessages.length === 0 && (
                  <p className="text-sm text-slate-500">
                    Ask questions about your profile corpus. Try: &quot;How many data engineers in Berlin?&quot; or &quot;What are the top industries?&quot;
                  </p>
                )}
                {chatMessages.map((m, i) => (
                  <div
                    key={i}
                    className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${
                        m.role === "user"
                          ? "bg-fuchsia-500/20 text-fuchsia-100"
                          : "bg-slate-800/80 text-slate-200"
                      }`}
                    >
                      {m.content}
                    </div>
                  </div>
                ))}
                {chatLoading && (
                  <div className="flex justify-start">
                    <div className="rounded-xl bg-slate-800/80 px-3 py-2 text-sm text-slate-400">
                      Thinking…
                    </div>
                  </div>
                )}
              </div>
              <div className="border-t border-fuchsia-500/20 p-3">
                <div className="flex gap-2">
                  <input
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && handleChatSend()}
                    placeholder="Ask about your data..."
                    className="flex-1 rounded-lg border border-fuchsia-500/30 bg-black/60 px-3 py-2 text-sm text-white placeholder-slate-500 outline-none focus:ring-2 focus:ring-fuchsia-400"
                  />
                  <button
                    onClick={handleChatSend}
                    disabled={chatLoading || !chatInput.trim()}
                    className="rounded-lg bg-gradient-to-r from-fuchsia-500 to-pink-600 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Send
                  </button>
                </div>
              </div>
            </div>
          )}
          <button
            onClick={() => setChatOpen((o) => !o)}
            className="flex h-14 w-14 items-center justify-center rounded-full bg-gradient-to-r from-fuchsia-500 to-pink-600 text-white shadow-lg transition hover:opacity-90"
            style={{ boxShadow: "0 0 24px rgba(236,72,251,0.4)" }}
            aria-label={chatOpen ? "Close assistant" : "Open data assistant"}
          >
            {chatOpen ? "✕" : "💬"}
          </button>
        </div>
    </div>
    </>
  );
}
