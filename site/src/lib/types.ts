export interface Manifest {
  build_id: string;
  generated_at: string | null;
  companies: number;
  published_records: number;
  total_records: number;
  sources: string[];
  methodology_version: string;
  policy_version: string;
}

export interface CompanyIndexEntry {
  slug: string;
  display_name: string;
  industry: string;
  hq_department: string | null;
  published_count: number;
  topics: string[];
  updated_at: string;
}

export interface IndustryEntry {
  slug: string;
  name: string;
  count: number;
  companies: string[];
}

export interface IndustriesData {
  counts: Record<string, number>;
  industries: IndustryEntry[];
}

export interface SourceEntry {
  key: string;
  name: string;
  kind: string;
  policy_status: string | null;
  collection_basis: string | null;
  reuse_basis: string | null;
  robots_url: string | null;
  tos_url: string | null;
  latest_record_date: string | null;
}

export interface PublicSourceBreakdown {
  source_key: string;
  count: number;
}

export interface PublicTopic {
  topic: string;
  n: number;
  sentiment: number | null;
  positive_n: number;
  negative_n: number;
}

export interface PublicExcerpt {
  text: string;
  word_count: number;
  source_key: string;
  url: string | null;
  published_at: string | null;
  record_type: string;
}

export interface RatingBySource {
  source_key: string;
  n: number;
  mean: number;
}

export interface Ratings {
  n?: number;
  mean?: number;
  by_source?: RatingBySource[];
}

export interface PublicCompany {
  slug: string;
  display_name: string;
  legal_name: string | null;
  aliases: string[];
  industry: string;
  hq_department: string | null;
  updated_at: string;
  record_count: number;
  published_count: number;
  source_breakdown: PublicSourceBreakdown[];
  topics: PublicTopic[];
  themes: {
    positive: string[];
    negative: string[];
  };
  excerpts: PublicExcerpt[];
  ratings: Ratings;
  methodology_version: string;
  policy_version: string;
}
