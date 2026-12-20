import { dltEvidence, type Evidence } from '../utils/hardwareDisplay';
import {
  DATA_SOURCE_LABELS,
  VERIFICATION_LABELS,
  type CarModel,
  type DataSourceType,
  type DltStatus,
} from '../types/car';

/** 核验只描述车型资料，与碰撞评级、报价时间和历史推荐分级分开。 */
export function VerificationBadge({ car }: { car: CarModel }) {
  const verified = car.verificationStatus === 'community-verified';
  return (
    <span className={`inline-flex max-w-full items-center flex-wrap gap-x-1.5 rounded-[2px] px-1.5 py-0.5 text-xs font-semibold ${
      verified ? 'bg-[var(--accent-soft)] text-[#1E3A8A]' : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
    }`}>
      <span>{VERIFICATION_LABELS[car.verificationStatus]}</span>
      {verified && car.verifiedAt && (
        <time className="font-mono-num font-medium" dateTime={car.verifiedAt}>
          {car.verifiedAt.slice(0, 7).replace('-', '.')}
        </time>
      )}
    </span>
  );
}

export const DATA_SOURCE_META: Record<
  DataSourceType,
  {
    label: string;
    shortLabel: string;
    bg: string;
    fg: string;
    dot: string;
  }
> = {
  'official-tested': {
    label: DATA_SOURCE_LABELS['official-tested'],
    shortLabel: '权威实测',
    bg: 'var(--source-official-bg)',
    fg: 'var(--source-official-fg)',
    dot: '#15803D',
  },
  'trim-inferred': {
    label: DATA_SOURCE_LABELS['trim-inferred'],
    shortLabel: '同系配置推演',
    bg: 'var(--source-inferred-bg)',
    fg: 'var(--source-inferred-fg)',
    dot: '#1D4ED8',
  },
  'community-untested': {
    label: DATA_SOURCE_LABELS['community-untested'],
    shortLabel: '群友共创 · 暂无实测',
    bg: 'var(--source-untested-bg)',
    fg: 'var(--source-untested-fg)',
    dot: '#6D28D9',
  },
};

export function DataSourceBadge({
  type,
  compact = false,
}: {
  type: DataSourceType;
  compact?: boolean;
}) {
  const meta = DATA_SOURCE_META[type] ?? DATA_SOURCE_META['community-untested'];
  return (
    <span
      className={`inline-flex max-w-full items-center gap-1 rounded-[2px] font-semibold ${
        compact ? 'px-1.5 py-0.5 text-xs' : 'px-2 py-0.5 text-xs'
      }`}
      style={{
        backgroundColor: meta.bg,
        color: meta.fg,
      }}
    >
      <span
        className="w-1.5 h-1.5 rounded-full shrink-0"
        style={{ backgroundColor: meta.dot }}
        aria-hidden="true"
      />
      <span>{compact ? meta.shortLabel : meta.label}</span>
    </span>
  );
}

const evidenceStyles = {
  short: ['', 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'],
  row: ['', 'bg-[#DCFCE7] text-[#14532D]'],
  standard: ['✓ 已标配', 'bg-[#DCFCE7] text-[#14532D]'],
  partial: ['◐ 选装 / 高配', 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'],
  absent: ['⊖ 确认未配备', 'border border-[var(--border-strong)] text-[var(--text-primary)]'],
  unknown: ['? 待核实', 'bg-[#FEF3C7] text-[#78350F]'],
  na: ['— 不适用', 'text-[var(--text-muted)]'],
};

export function EvidenceBadge({ value }: { value: Evidence }) {
  const kind = value.state === 'present' ? value.scope : value.state;
  const [label, style] = evidenceStyles[kind];
  // 形态和某排锁舌的存在均不等于全系标配或选装。
  return (
    <span className={`inline-block px-1.5 py-0.5 rounded-[2px] text-xs font-semibold ${style}`}>
      {!label ? value.reason : `${label}（${value.reason}）`}
    </span>
  );
}

export function DltBadge({ status }: { status: DltStatus }) {
  if (status === 'unknown') {
    return <span className="text-xs text-[var(--text-secondary)]">动态锁舌（DLT）待核实</span>;
  }
  return <EvidenceBadge value={dltEvidence(status)} />;
}

export function formatNcapStars(stars: number): string {
  return stars > 5 ? '5★+' : `${stars}★`;
}

export function getNcapStarStyle(stars: number): {
  bg: string;
  fg: string;
  border?: string;
} {
  if (stars > 5) {
    return {
      bg: 'var(--grade-g-plus-bg)',
      fg: 'var(--grade-g-plus-fg)',
      border: 'var(--grade-g-plus-border)',
    };
  }
  if (stars >= 5) {
    return { bg: 'var(--grade-g-bg)', fg: 'var(--grade-g-fg)' };
  }
  if (stars >= 4) {
    return { bg: 'var(--grade-a-bg)', fg: 'var(--grade-a-fg)' };
  }
  if (stars >= 3) {
    return { bg: 'var(--grade-m-bg)', fg: 'var(--grade-m-fg)' };
  }
  return { bg: 'var(--grade-p-bg)', fg: 'var(--grade-p-fg)' };
}
