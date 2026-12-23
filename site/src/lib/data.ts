import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import type {
  CompanyIndexEntry,
  IndustriesData,
  IndustryEntry,
  Manifest,
  PublicCompany,
  PublicExcerpt,
  PublicSourceBreakdown,
  PublicTopic,
  RatingBySource,
  Ratings,
  SourceEntry,
} from './types';

export type {
  CompanyIndexEntry,
  IndustriesData,
  IndustryEntry,
  Manifest,
  PublicCompany,
  PublicExcerpt,
  PublicSourceBreakdown,
  PublicTopic,
  Ratings,
  SourceEntry,
};

const moduleDir = path.dirname(fileURLToPath(import.meta.url));

const generatedDirCandidates = [
  path.resolve(process.cwd(), 'src', 'content', 'generated'),
  path.resolve(process.cwd(), 'site', 'src', 'content', 'generated'),
  path.resolve(moduleDir, '..', 'content', 'generated'),
  path.resolve(moduleDir, '..', '..', 'src', 'content', 'generated'),
];

function isDirectory(candidate: string): boolean {
  try {
    return fs.statSync(candidate).isDirectory();
  } catch {
    return false;
  }
}

function generatedDir(): string {
  const existing = generatedDirCandidates.find((candidate) => isDirectory(candidate));
  return existing ?? generatedDirCandidates[0];
}

function readJson(filePath: string): unknown {
  try {
    if (!fs.existsSync(filePath)) return undefined;
    const raw = fs.readFileSync(filePath, 'utf-8');
    return JSON.parse(raw) as unknown;
  } catch (error) {
    console.warn(`[data] No se pudo leer ${filePath}:`, error);
    return undefined;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function asNullableString(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function asNullableNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === 'string');
}

function emptyManifest(): Manifest {
  return {
    build_id: '',
    generated_at: null,
    companies: 0,
    published_records: 0,
    total_records: 0,
    sources: [],
    methodology_version: '',
    policy_version: '',
  };
}

export function getManifest(): Manifest {
  const raw = readJson(path.join(generatedDir(), 'manifest.json'));
  const fallback = emptyManifest();
  if (!isRecord(raw)) return fallback;
  return {
    build_id: asString(raw.build_id),
    generated_at: asNullableString(raw.generated_at),
    companies: Math.max(0, asNumber(raw.companies)),
    published_records: Math.max(0, asNumber(raw.published_records)),
    total_records: Math.max(0, asNumber(raw.total_records)),
    sources: asStringArray(raw.sources),
    methodology_version: asString(raw.methodology_version),
    policy_version: asString(raw.policy_version),
  };
}

export function getCompanyIndex(): CompanyIndexEntry[] {
  const raw = readJson(path.join(generatedDir(), 'companies.index.json'));
  if (!Array.isArray(raw)) return [];
  const entries: CompanyIndexEntry[] = [];
  for (const item of raw) {
    if (!isRecord(item)) continue;
    const slug = asString(item.slug);
    const displayName = asString(item.display_name);
    if (!slug || !displayName) continue;
    entries.push({
      slug,
      display_name: displayName,
      industry: asString(item.industry, 'otros') || 'otros',
      hq_department: asNullableString(item.hq_department),
      published_count: Math.max(0, asNumber(item.published_count)),
      topics: asStringArray(item.topics),
      updated_at: asString(item.updated_at),
    });
  }
  entries.sort((a, b) => a.display_name.localeCompare(b.display_name, 'es'));
  return entries;
}

function deriveIndustries(entries: CompanyIndexEntry[]): IndustriesData {
  const byIndustry = new Map<string, string[]>();
  for (const entry of entries) {
    const list = byIndustry.get(entry.industry) ?? [];
    list.push(entry.slug);
    byIndustry.set(entry.industry, list);
  }
  const industries: IndustryEntry[] = [...byIndustry.entries()]
    .sort(([a], [b]) => a.localeCompare(b, 'es'))
    .map(([slug, companies]) => ({
      slug,
      name: slug,
      count: companies.length,
      companies: [...companies].sort(),
    }));
  return {
    counts: Object.fromEntries(industries.map((item) => [item.slug, item.count])),
    industries,
  };
}

export function getIndustries(): IndustriesData {
  const raw = readJson(path.join(generatedDir(), 'industries.json'));
  const entries: IndustryEntry[] = [];
  if (isRecord(raw) && Array.isArray(raw.industries)) {
    for (const item of raw.industries) {
      if (!isRecord(item)) continue;
      const slug = asString(item.slug);
      if (!slug) continue;
      const companies = asStringArray(item.companies);
      entries.push({
        slug,
        name: asString(item.name, slug) || slug,
        count: Math.max(companies.length, asNumber(item.count, companies.length)),
        companies,
      });
    }
  }
  if (entries.length > 0) {
    entries.sort((a, b) => a.slug.localeCompare(b.slug, 'es'));
    const counts: Record<string, number> = {};
    for (const entry of entries) counts[entry.slug] = entry.count;
    if (isRecord(raw) && isRecord(raw.counts)) {
      for (const entry of entries) {
        const value = raw.counts[entry.slug];
        if (typeof value === 'number' && Number.isFinite(value)) {
          counts[entry.slug] = Math.max(0, value);
        }
      }
    }
    return { counts, industries: entries };
  }
  return deriveIndustries(getCompanyIndex());
}

export function getSources(): SourceEntry[] {
  const raw = readJson(path.join(generatedDir(), 'sources.json'));
  if (!Array.isArray(raw)) return [];
  const entries: SourceEntry[] = [];
  for (const item of raw) {
    if (!isRecord(item)) continue;
    const key = asString(item.key);
    const name = asString(item.name);
    if (!key) continue;
    entries.push({
      key,
      name: name || key,
      kind: asString(item.kind),
      policy_status: asNullableString(item.policy_status),
      collection_basis: asNullableString(item.collection_basis),
      reuse_basis: asNullableString(item.reuse_basis),
      robots_url: asNullableString(item.robots_url),
      tos_url: asNullableString(item.tos_url),
      latest_record_date: asNullableString(item.latest_record_date),
    });
  }
  return entries;
}

export function getCompanySlugs(): string[] {
  const directory = path.join(generatedDir(), 'companies');
  try {
    if (!fs.existsSync(directory)) return [];
    return fs
      .readdirSync(directory, { withFileTypes: true })
      .filter((entry) => entry.isFile() && entry.name.endsWith('.json'))
      .map((entry) => entry.name.slice(0, -'.json'.length))
      .sort((a, b) => a.localeCompare(b, 'es'));
  } catch (error) {
    console.warn(`[data] No se pudo listar ${directory}:`, error);
    return [];
  }
}

function parseSourceBreakdown(value: unknown): PublicSourceBreakdown[] {
  if (!Array.isArray(value)) return [];
  const result: PublicSourceBreakdown[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const sourceKey = asString(item.source_key);
    if (!sourceKey) continue;
    result.push({
      source_key: sourceKey,
      count: Math.max(0, asNumber(item.count)),
    });
  }
  return result;
}

function parseTopics(value: unknown): PublicTopic[] {
  if (!Array.isArray(value)) return [];
  const result: PublicTopic[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const topic = asString(item.topic);
    if (!topic) continue;
    result.push({
      topic,
      n: Math.max(0, asNumber(item.n)),
      sentiment: asNullableNumber(item.sentiment),
      positive_n: Math.max(0, asNumber(item.positive_n)),
      negative_n: Math.max(0, asNumber(item.negative_n)),
    });
  }
  return result;
}

function parseThemes(value: unknown): { positive: string[]; negative: string[] } {
  if (!isRecord(value)) return { positive: [], negative: [] };
  return {
    positive: asStringArray(value.positive),
    negative: asStringArray(value.negative),
  };
}

function parseExcerpts(value: unknown): PublicExcerpt[] {
  if (!Array.isArray(value)) return [];
  const result: PublicExcerpt[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const text = asString(item.text);
    if (!text) continue;
    result.push({
      text,
      word_count: Math.max(0, asNumber(item.word_count, text.split(/\s+/).length)),
      source_key: asString(item.source_key),
      url: asNullableString(item.url),
      published_at: asNullableString(item.published_at),
      record_type: asString(item.record_type, 'unclear') || 'unclear',
    });
  }
  return result;
}

function parseRatings(value: unknown): Ratings {
  if (!isRecord(value)) return {};
  const n = asNullableNumber(value.n);
  const mean = asNullableNumber(value.mean);
  if (n === null || n <= 0) return {};
  const bySource: RatingBySource[] = [];
  if (Array.isArray(value.by_source)) {
    for (const item of value.by_source) {
      if (!isRecord(item)) continue;
      const sourceKey = asString(item.source_key);
      if (!sourceKey) continue;
      bySource.push({
        source_key: sourceKey,
        n: Math.max(0, asNumber(item.n)),
        mean: asNumber(item.mean),
      });
    }
  }
  return { n, mean: mean ?? undefined, by_source: bySource };
}

export function getCompany(slug: string): PublicCompany | null {
  if (!slug || slug.includes('/') || slug.includes('\\') || slug.includes('..')) return null;
  const filePath = path.join(generatedDir(), 'companies', `${slug}.json`);
  const raw = readJson(filePath);
  if (!isRecord(raw)) return null;
  const parsedSlug = asString(raw.slug, slug) || slug;
  const displayName = asString(raw.display_name);
  if (!parsedSlug || !displayName) return null;
  return {
    slug: parsedSlug,
    display_name: displayName,
    legal_name: asNullableString(raw.legal_name),
    aliases: asStringArray(raw.aliases),
    industry: asString(raw.industry, 'otros') || 'otros',
    hq_department: asNullableString(raw.hq_department),
    updated_at: asString(raw.updated_at),
    record_count: Math.max(0, asNumber(raw.record_count)),
    published_count: Math.max(0, asNumber(raw.published_count)),
    source_breakdown: parseSourceBreakdown(raw.source_breakdown),
    topics: parseTopics(raw.topics),
    themes: parseThemes(raw.themes),
    excerpts: parseExcerpts(raw.excerpts),
    ratings: parseRatings(raw.ratings),
    methodology_version: asString(raw.methodology_version),
    policy_version: asString(raw.policy_version),
  };
}

export function getCompanies(): PublicCompany[] {
  const companies: PublicCompany[] = [];
  for (const slug of getCompanySlugs()) {
    const company = getCompany(slug);
    if (company) companies.push(company);
  }
  return companies;
}
