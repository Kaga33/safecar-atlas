import { useEffect, useState } from 'react';
import type {
  BodyType,
  CarModel,
  EnergyType,
  SilhouetteVariant,
  TestAgency,
} from '../types/car';
import { carCover } from '../config/illustrations';
import { archiveSource } from '../utils/cardSummary';
import { DataSourceBadge } from './SafetyMetaBadges';
import { carTitle } from '../workbench/carDirectory';

interface CarSilhouetteProps {
  car: CarModel;
  agency?: TestAgency;
  testYear?: number;
  compact?: boolean;
}

function resolveVariant(
  bodyType: BodyType,
  energyType: EnergyType,
  silhouette?: SilhouetteVariant,
): SilhouetteVariant {
  if (silhouette) return silhouette;
  if (bodyType === 'suv') return 'suv';
  if (bodyType === 'mpv') return 'mpv';
  if (energyType === 'ev') return 'fastback';
  return 'sedan';
}

function BlueprintSvg({
  variant,
  energyType,
}: {
  variant: SilhouetteVariant;
  energyType?: EnergyType;
}) {
  const sillColor = energyType === 'ev' ? '#15803D' : '#111418';

  if (variant === 'suv') {
    return (
      <svg
        viewBox="0 0 320 92"
        className="w-[216px] h-[60px] text-[#334155]"
        fill="none"
        stroke="currentColor"
        strokeLinecap="square"
        strokeLinejoin="miter"
        aria-hidden="true"
      >
        <path d="M16 78h288" stroke="#94A3B8" strokeWidth="1" strokeDasharray="3 3" />
        <path d="M40 75v6M280 75v6M160 76v4" stroke="#94A3B8" strokeWidth="1" />
        <path
          d="M36 67H24V51l6-7 32-4 28-20h98l44 17 30 6 10 10v14h-14"
          strokeWidth="1.5"
        />
        <path d="M90 24h92l34 15H74L90 24z" strokeWidth="1.2" strokeOpacity="0.8" />
        <path d="M134 24v43" stroke="#1D4ED8" strokeWidth="1.4" strokeOpacity="0.65" />
        <path d="M182 24v43M84 40v27M218 39v28" strokeWidth="1" strokeOpacity="0.4" />
        <path d="M96 67h116" strokeWidth="2.2" stroke={sillColor} />
        <path d="M25 53h10v9H25z" stroke="#1D4ED8" strokeWidth="1.2" strokeOpacity="0.7" />
        <path d="M54 67a21 21 0 0 1 42 0M218 67a21 21 0 0 1 42 0" strokeWidth="1.1" strokeOpacity="0.6" />
        <circle cx="75" cy="67" r="14.5" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="75" cy="67" r="7.5" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="75" cy="67" r="2" fill="currentColor" />
        <circle cx="239" cy="67" r="14.5" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="239" cy="67" r="7.5" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="239" cy="67" r="2" fill="currentColor" />
      </svg>
    );
  }

  if (variant === 'mpv') {
    return (
      <svg
        viewBox="0 0 320 92"
        className="w-[216px] h-[60px] text-[#334155]"
        fill="none"
        stroke="currentColor"
        strokeLinecap="square"
        strokeLinejoin="miter"
        aria-hidden="true"
      >
        <path d="M14 78h292" stroke="#94A3B8" strokeWidth="1" strokeDasharray="3 3" />
        <path d="M32 75v6M288 75v6M160 76v4" stroke="#94A3B8" strokeWidth="1" />
        <path
          d="M34 67H22V53l5-17 24-18h158l36 16 26 9 8 11v13h-14"
          strokeWidth="1.5"
        />
        <path d="M52 22h150l28 15H39L52 22z" strokeWidth="1.2" strokeOpacity="0.8" />
        <path d="M108 22v45" stroke="#1D4ED8" strokeWidth="1.4" strokeOpacity="0.65" />
        <path d="M164 22v45M212 28v39" strokeWidth="1" strokeOpacity="0.45" />
        <path d="M90 67h130" strokeWidth="2.2" stroke={sillColor} />
        <path d="M23 54h9v9h-9zM268 55h9v8h-9z" stroke="#1D4ED8" strokeWidth="1.2" strokeOpacity="0.7" />
        <path d="M48 67a20 20 0 0 1 40 0M226 67a20 20 0 0 1 40 0" strokeWidth="1.1" strokeOpacity="0.6" />
        <circle cx="68" cy="67" r="14" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="68" cy="67" r="7" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="68" cy="67" r="2" fill="currentColor" />
        <circle cx="246" cy="67" r="14" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="246" cy="67" r="7" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="246" cy="67" r="2" fill="currentColor" />
      </svg>
    );
  }

  if (variant === 'hatchback') {
    return (
      <svg
        viewBox="0 0 320 92"
        className="w-[216px] h-[60px] text-[#334155]"
        fill="none"
        stroke="currentColor"
        strokeLinecap="square"
        strokeLinejoin="miter"
        aria-hidden="true"
      >
        <path d="M44 78h232" stroke="#94A3B8" strokeWidth="1" strokeDasharray="3 3" />
        <path d="M62 75v6M258 75v6M160 76v4" stroke="#94A3B8" strokeWidth="1" />
        <path
          d="M72 68H58V48l8-22 36-5h72l42 18 32 9 8 11v9h-14"
          strokeWidth="1.5"
        />
        <path d="M74 44h118l-28-18h-74L74 44z" strokeWidth="1.2" strokeOpacity="0.8" />
        <path d="M136 26v42" stroke="#1D4ED8" strokeWidth="1.4" strokeOpacity="0.65" />
        <path d="M98 44v24M188 44v24" strokeWidth="1" strokeOpacity="0.4" />
        <path d="M110 68h96" strokeWidth="2.2" stroke={sillColor} />
        <path d="M59 52h8v8h-8z" stroke="#1D4ED8" strokeWidth="1.2" strokeOpacity="0.7" />
        <path d="M72 68a19 19 0 0 1 38 0M206 68a19 19 0 0 1 38 0" strokeWidth="1.1" strokeOpacity="0.6" />
        <circle cx="91" cy="68" r="13.5" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="91" cy="68" r="6.5" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="91" cy="68" r="2" fill="currentColor" />
        <circle cx="225" cy="68" r="13.5" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="225" cy="68" r="6.5" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="225" cy="68" r="2" fill="currentColor" />
      </svg>
    );
  }

  if (variant === 'shooting-brake') {
    return (
      <svg
        viewBox="0 0 320 92"
        className="w-[216px] h-[60px] text-[#334155]"
        fill="none"
        stroke="currentColor"
        strokeLinecap="square"
        strokeLinejoin="miter"
        aria-hidden="true"
      >
        <path d="M16 78h288" stroke="#94A3B8" strokeWidth="1" strokeDasharray="3 3" />
        <path d="M36 75v6M284 75v6M160 76v4" stroke="#94A3B8" strokeWidth="1" />
        <path
          d="M34 68H22V51l12-12 24-13h118l48 18 46 8 10 9v7h-14"
          strokeWidth="1.5"
        />
        <path d="M46 43h154l-32-13H72L46 43z" strokeWidth="1.2" strokeOpacity="0.8" />
        <path d="M132 30v38" stroke="#1D4ED8" strokeWidth="1.4" strokeOpacity="0.65" />
        <path d="M88 43v25M178 43v25" strokeWidth="1" strokeOpacity="0.4" />
        <path d="M94 68h126" strokeWidth="2.2" stroke={sillColor} />
        <path d="M23 55h9v8h-9z" stroke="#1D4ED8" strokeWidth="1.2" strokeOpacity="0.7" />
        <path d="M52 68a20 20 0 0 1 40 0M222 68a20 20 0 0 1 40 0" strokeWidth="1.1" strokeOpacity="0.6" />
        <circle cx="72" cy="68" r="14.5" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="72" cy="68" r="7.5" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="72" cy="68" r="2" fill="currentColor" />
        <circle cx="242" cy="68" r="14.5" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="242" cy="68" r="7.5" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="242" cy="68" r="2" fill="currentColor" />
      </svg>
    );
  }

  if (variant === 'fastback') {
    return (
      <svg
        viewBox="0 0 320 92"
        className="w-[216px] h-[60px] text-[#334155]"
        fill="none"
        stroke="currentColor"
        strokeLinecap="square"
        strokeLinejoin="miter"
        aria-hidden="true"
      >
        <path d="M16 78h288" stroke="#94A3B8" strokeWidth="1" strokeDasharray="3 3" />
        <path d="M38 75v6M282 75v6M160 76v4" stroke="#94A3B8" strokeWidth="1" />
        <path
          d="M36 68H24V57l10-6 36-5 36-21h68l56 19 36 8 10 9v7h-14"
          strokeWidth="1.5"
        />
        <path d="M88 43h122l-38-14h-54L88 43z" strokeWidth="1.2" strokeOpacity="0.8" />
        <path d="M144 29v39" stroke="#1D4ED8" strokeWidth="1.4" strokeOpacity="0.65" />
        <path d="M104 43v25M194 43v25" strokeWidth="1" strokeOpacity="0.4" />
        <path d="M95 68h122" strokeWidth="2.2" stroke={sillColor} />
        <path d="M25 58h9v7h-9z" stroke="#1D4ED8" strokeWidth="1.2" strokeOpacity="0.7" />
        <path d="M54 68a20 20 0 0 1 40 0M222 68a20 20 0 0 1 40 0" strokeWidth="1.1" strokeOpacity="0.6" />
        <circle cx="74" cy="68" r="14" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="74" cy="68" r="7" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="74" cy="68" r="2" fill="currentColor" />
        <circle cx="242" cy="68" r="14" fill="#EDF0F4" strokeWidth="1.5" />
        <circle cx="242" cy="68" r="7" strokeWidth="1.1" strokeOpacity="0.7" />
        <circle cx="242" cy="68" r="2" fill="currentColor" />
      </svg>
    );
  }

  return (
    <svg
      viewBox="0 0 320 92"
      className="w-[216px] h-[60px] text-[#334155]"
      fill="none"
      stroke="currentColor"
      strokeLinecap="square"
      strokeLinejoin="miter"
      aria-hidden="true"
    >
      <path d="M16 78h288" stroke="#94A3B8" strokeWidth="1" strokeDasharray="3 3" />
      <path d="M38 75v6M282 75v6M160 76v4" stroke="#94A3B8" strokeWidth="1" />
      <path
        d="M36 68H24V56l8-6 36-4 32-22h76l34 20 46 7 12 10v7h-14"
        strokeWidth="1.5"
      />
      <path d="M84 44h118l-28-16h-62L84 44z" strokeWidth="1.2" strokeOpacity="0.8" />
      <path d="M142 28v40" stroke="#1D4ED8" strokeWidth="1.4" strokeOpacity="0.65" />
      <path d="M98 44v24M188 44v24" strokeWidth="1" strokeOpacity="0.4" />
      <path d="M94 68h124" strokeWidth="2.2" stroke={sillColor} />
      <path d="M25 57h9v7h-9z" stroke="#1D4ED8" strokeWidth="1.2" strokeOpacity="0.7" />
      <path d="M54 68a20 20 0 0 1 40 0M222 68a20 20 0 0 1 40 0" strokeWidth="1.1" strokeOpacity="0.6" />
      <circle cx="74" cy="68" r="14" fill="#EDF0F4" strokeWidth="1.5" />
      <circle cx="74" cy="68" r="7" strokeWidth="1.1" strokeOpacity="0.7" />
      <circle cx="74" cy="68" r="2" fill="currentColor" />
      <circle cx="242" cy="68" r="14" fill="#EDF0F4" strokeWidth="1.5" />
      <circle cx="242" cy="68" r="7" strokeWidth="1.1" strokeOpacity="0.7" />
      <circle cx="242" cy="68" r="2" fill="currentColor" />
    </svg>
  );
}

// New versions have no approved image. The outline only identifies the original record.
export function RecordOutline({ bodyType, silhouette }: Pick<CarModel, 'bodyType' | 'silhouette'>) {
  return <BlueprintSvg variant={silhouette ?? bodyType} />;
}

export function CarSilhouette({
  car,
  agency,
  testYear,
  compact = false,
}: CarSilhouetteProps) {
  const { bodyType, silhouette, energyType, dataSourceType, brand, model, code } = car;
  const { url: imageUrl, kind } = carCover(car);
  const isIllustration = kind === 'illustration';
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [imageUrl]);

  const showImage = Boolean(imageUrl) && !imgFailed;
  const variant = resolveVariant(bodyType, energyType, silhouette);
  const heightClass = compact ? 'h-[128px]' : 'h-[148px]';
  const archiveYear = car.crashTests.length === 0 ? archiveSource(car).year : undefined;
  const agencyText = agency && testYear ? `${agency} · ${testYear}`
    : archiveYear ? `${archiveYear} 款 · 硬件档案` : '暂无实测 · 硬件档案';

  if (showImage && imageUrl) {
    return (
      <div
        className={`relative w-full ${heightClass} engineering-grid-bg border-b border-[var(--border-subtle)] px-3.5 py-2 flex flex-col justify-between overflow-hidden`}
      >
        <div className="flex items-center justify-between gap-2 z-10">
          <span className="inline-flex items-center font-mono-num text-xs font-semibold text-[var(--text-primary)] bg-white/95 px-2 py-0.5 rounded-[2px]">
            {code}
          </span>
          <DataSourceBadge type={dataSourceType} compact />
        </div>

        <div className={`absolute inset-x-0 ${isIllustration ? 'inset-y-3' : 'inset-y-2'} flex items-center justify-center pointer-events-none`}>
          <img
            src={imageUrl}
            alt={carTitle({ brand, model })}
            className="max-h-full max-w-[82%] object-contain mix-blend-multiply select-none"
            loading="lazy"
            onError={() => setImgFailed(true)}
          />
        </div>

        <div className="flex items-center justify-between font-mono-num text-xs leading-none text-[var(--text-muted)] z-10">
          <span className="bg-white/90 text-[var(--text-secondary)] px-1.5 py-0.5 rounded-[2px]">
            {isIllustration ? 'AI 生成示意图' : '车型参考图'}
          </span>
          <span className="bg-white/90 text-[var(--text-secondary)] px-1.5 py-0.5 rounded-[2px]">
            {agencyText}
          </span>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`relative w-full ${heightClass} engineering-grid-bg border-b border-[var(--border-subtle)] px-3.5 py-2 flex flex-col justify-between overflow-hidden`}
    >
      <div className="flex items-center justify-between gap-2 z-10">
        <span className="inline-flex items-center font-mono-num text-xs font-semibold text-[var(--text-primary)] bg-white/95 px-2 py-0.5 rounded-[2px]">
          {code}
        </span>
        <DataSourceBadge type={dataSourceType} compact />
      </div>

      <div className="flex items-center justify-center my-auto">
        <BlueprintSvg variant={variant} energyType={energyType} />
      </div>

      <div className="flex items-center justify-between font-mono-num text-xs leading-none text-[var(--text-muted)] pt-1">
        <span className="text-[var(--text-secondary)]">通用轮廓示意</span>
        <span>{agencyText}</span>
      </div>
    </div>
  );
}
