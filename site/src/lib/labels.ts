export const TOPIC_LABELS: Record<string, string> = {
  salario: 'Salario',
  bonificaciones: 'Bonificaciones',
  comisiones: 'Comisiones',
  bono_14: 'Bono 14',
  aguinaldo: 'Aguinaldo',
  igss: 'IGSS',
  prestaciones: 'Prestaciones',
  liquidacion: 'Liquidación',
  horas_extras: 'Horas extras',
  horarios: 'Horarios',
  turnos: 'Turnos',
  ambiente_laboral: 'Ambiente laboral',
  jefaturas: 'Jefaturas',
  supervisores: 'Supervisores',
  ascensos: 'Ascensos',
  capacitacion: 'Capacitación',
  despidos: 'Despidos',
  contratacion: 'Contratación',
  trabajo_remoto: 'Trabajo remoto',
  acoso_laboral: 'Acoso laboral',
  beneficios: 'Beneficios',
};

export const INDUSTRY_LABELS: Record<string, string> = {
  banca: 'Banca',
  telecomunicaciones: 'Telecomunicaciones',
  bpo_call_centers: 'BPO y call centers',
  retail: 'Retail',
  manufactura: 'Manufactura',
  logistica: 'Logística',
  tecnologia: 'Tecnología',
  alimentos_bebidas: 'Alimentos y bebidas',
  seguros: 'Seguros',
  energia: 'Energía',
  construccion: 'Construcción',
  salud: 'Salud',
  educacion: 'Educación',
  otros: 'Otros',
};

export const SOURCE_KIND_LABELS: Record<string, string> = {
  job_board: 'Portal de empleo',
  social: 'Red social',
  news_feed: 'Medio de noticias',
  curated: 'Datos curados',
  registry: 'Registro',
};

export const POLICY_STATUS_LABELS: Record<string, string> = {
  approved: 'Aprobada',
  pending: 'Pendiente',
  prohibited: 'Prohibida',
  blocked: 'Bloqueada',
};

export const RECORD_TYPE_LABELS: Record<string, string> = {
  employee_review: 'Reseña de empleado/a actual',
  former_employee_review: 'Reseña de ex-empleado/a',
  social_discussion: 'Discusión en red social',
  news_article: 'Artículo de noticias',
  job_ad: 'Oferta de empleo',
  customer_complaint: 'Queja de cliente',
  interview_experience: 'Experiencia de entrevista',
  salary_report: 'Reporte de salario',
  other: 'Otro',
  unclear: 'Tipo no determinado',
};

function humanizeKey(key: string): string {
  if (!key) return 'Sin categoría';
  const words = key.replace(/[_-]+/g, ' ').trim();
  if (!words) return 'Sin categoría';
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function topicLabel(topic: string): string {
  return TOPIC_LABELS[topic] ?? humanizeKey(topic);
}

export function industryLabel(slug: string): string {
  return INDUSTRY_LABELS[slug] ?? humanizeKey(slug);
}

export function sourceKindLabel(kind: string | null | undefined): string {
  if (!kind) return 'Sin clasificar';
  return SOURCE_KIND_LABELS[kind] ?? humanizeKey(kind);
}

export function policyStatusLabel(status: string | null | undefined): string {
  if (!status) return 'Sin estado';
  return POLICY_STATUS_LABELS[status] ?? humanizeKey(status);
}

export function recordTypeLabel(recordType: string | null | undefined): string {
  if (!recordType) return 'Tipo no determinado';
  return RECORD_TYPE_LABELS[recordType] ?? humanizeKey(recordType);
}

export function sourceName(
  key: string,
  sources: Array<{ key: string; name: string }> = [],
): string {
  const match = sources.find((source) => source.key === key);
  return match?.name ?? humanizeKey(key);
}

export const COMPENSATION_TOPICS = new Set([
  'salario',
  'bonificaciones',
  'comisiones',
  'bono_14',
  'aguinaldo',
  'igss',
  'prestaciones',
  'liquidacion',
  'horas_extras',
  'beneficios',
]);

export type SentimentTone = 'positive' | 'negative' | 'neutral' | 'none';

export function sentimentTone(score: number | null | undefined): SentimentTone {
  if (score === null || score === undefined || !Number.isFinite(score)) return 'none';
  if (score > 0.15) return 'positive';
  if (score < -0.15) return 'negative';
  return 'neutral';
}

export function sentimentLabel(score: number | null | undefined): string {
  const tone = sentimentTone(score);
  if (tone === 'positive') return 'Tendencia positiva';
  if (tone === 'negative') return 'Tendencia negativa';
  if (tone === 'neutral') return 'Neutral o mixto';
  return 'Sin datos de sentimiento';
}

export function sentimentBarClass(score: number | null | undefined): string {
  const tone = sentimentTone(score);
  if (tone === 'positive') return 'bg-emerald-500 dark:bg-emerald-400';
  if (tone === 'negative') return 'bg-rose-500 dark:bg-rose-400';
  if (tone === 'neutral') return 'bg-amber-400 dark:bg-amber-300';
  return 'bg-slate-300 dark:bg-slate-600';
}

export function sentimentBadgeClass(score: number | null | undefined): string {
  const tone = sentimentTone(score);
  if (tone === 'positive') {
    return 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200';
  }
  if (tone === 'negative') {
    return 'bg-rose-100 text-rose-900 dark:bg-rose-950 dark:text-rose-200';
  }
  if (tone === 'neutral') {
    return 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200';
  }
  return 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300';
}

export function formatSentiment(score: number | null | undefined): string {
  if (score === null || score === undefined || !Number.isFinite(score)) return 'Sin datos';
  const rounded = score.toFixed(2);
  return `${score > 0 ? '+' : ''}${rounded}`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return 'Sin fecha';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return new Intl.DateTimeFormat('es-GT', {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      timeZone: 'UTC',
    }).format(date);
  } catch {
    return value.slice(0, 10);
  }
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return 'Sin fecha';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return new Intl.DateTimeFormat('es-GT', {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: 'UTC',
    }).format(date) + ' UTC';
  } catch {
    return value;
  }
}
