import { GRADE_LABELS, type SafetyGrade } from '../types/car';

interface GradeBadgeProps {
  grade: SafetyGrade;
  size?: 'sm' | 'md' | 'lg';
  showLabel?: boolean;
}

const GRADE_STYLE: Record<
  SafetyGrade,
  { bg: string; fg: string; boxShadow?: string }
> = {
  'G+': {
    bg: 'var(--grade-g-plus-bg)',
    fg: 'var(--grade-g-plus-fg)',
    boxShadow: 'inset 0 0 0 1.5px var(--grade-g-plus-border)',
  },
  G: {
    bg: 'var(--grade-g-bg)',
    fg: 'var(--grade-g-fg)',
  },
  A: {
    bg: 'var(--grade-a-bg)',
    fg: 'var(--grade-a-fg)',
  },
  M: {
    bg: 'var(--grade-m-bg)',
    fg: 'var(--grade-m-fg)',
  },
  P: {
    bg: 'var(--grade-p-bg)',
    fg: 'var(--grade-p-fg)',
  },
  'N/A': {
    bg: 'var(--grade-na-bg)',
    fg: 'var(--grade-na-fg)',
    boxShadow: 'inset 0 0 0 1px var(--grade-na-border)',
  },
};

const SIZE_CLASSES: Record<'sm' | 'md' | 'lg', string> = {
  sm: 'h-6 min-w-[34px] px-1.5 text-xs',
  md: 'h-7 min-w-[40px] px-2 text-xs',
  lg: 'h-8 min-w-[48px] px-2.5 text-sm',
};

export function GradeBadge({
  grade,
  size = 'md',
  showLabel = false,
}: GradeBadgeProps) {
  const style = GRADE_STYLE[grade] ?? GRADE_STYLE['N/A'];
  const codeText = grade === 'N/A' ? '未测' : grade;
  const fullMeaning = GRADE_LABELS[grade] ?? GRADE_LABELS['N/A'];

  return (
    <span
      className={`inline-flex items-center justify-center gap-1 rounded-[2px] font-mono-num font-bold tracking-tight whitespace-nowrap select-none ${SIZE_CLASSES[size]}`}
      style={{
        backgroundColor: style.bg,
        color: style.fg,
        boxShadow: style.boxShadow,
      }}
      title={`${codeText}（${fullMeaning}）`}
      aria-label={`碰撞评级 ${codeText} ${fullMeaning}`}
    >
      <span>{codeText}</span>
      {showLabel && grade !== 'N/A' && (
        <span className="font-sans font-medium text-xs opacity-95">
          {fullMeaning}
        </span>
      )}
    </span>
  );
}
