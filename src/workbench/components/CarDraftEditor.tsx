import { useState } from 'react';
import { carTitle } from '../carDirectory';
import {
  BODY_LABELS,
  ENERGY_LABELS,
  GENERAL_PRETENSIONER,
  REFERENCE_LINK_TYPE_LABELS,
  SEATBELT_TYPES,
  type BodyType,
  type CurtainAirbagType,
  type EnergyType,
  type ReferenceLink,
  type ReferenceLinkType,
  type SeatbeltRestraintType,
} from '../../types/car';
import {
  hasConflictingStandardCurtainTag,
  removeConflictingStandardCurtainTag,
  validateCarDraftHints,
  validateReferenceUrlHint,
} from '../formHints';
import type { CarDraftModel } from '../types';
import { CURTAIN_TYPE_OPTIONS, formatCurtainType, formatVerificationStatus } from '../zhLabels';

const REF_TYPES: ReferenceLinkType[] = [
  'official-spec',
  'ciasi',
  'cncap',
  'iihs',
  'euroncap',
  'teardown',
  'other',
];

function parseTriStateBool(raw: string): boolean | null {
  if (raw === 'true') return true;
  if (raw === 'false') return false;
  return null;
}

function formatTriStateBool(val: boolean | null | undefined): string {
  if (val === true) return 'true';
  if (val === false) return 'false';
  return '';
}

const countFields = [
  ['baseCount', '最低配气囊数', 'wb-airbags-base-count'],
  ['testedCount', '送测气囊数', 'wb-airbags-tested-count'],
] as const;
type CountField = (typeof countFields)[number][0];
const priceFields = [
  ['msrpMin', '指导价下限（万元）'],
  ['msrpMax', '指导价上限（万元）'],
] as const;
type PriceField = (typeof priceFields)[number][0];
type PendingInputs = Partial<Record<CountField | PriceField | 'linkLabel' | 'linkUrl', string>>;
const pendingLinkHint = '外链还未加入草稿，请先点「追加外链」或清空待追加内容。';

// Keep existing three- and four-decimal prices. Reject any conversion that changes significant digits.
function priceError(raw: string, limit?: number) {
  if (!raw) return '请填写金额，清空不会改成 0。';
  if (!/^(?:\d+(?:\.\d+)?|\.\d+)$/.test(raw)) return '请用数字和小数点填写完整的非负金额。';
  const value = Number(raw);
  if (limit !== undefined && value > limit) return '金额不能超过 ' + limit + ' 万元。';
  const [whole, fraction = ''] = raw.split('.');
  const decimals = fraction.replace(/0+$/, '');
  const normalized = (whole.replace(/^0+/, '') || '0') + (decimals ? '.' + decimals : '');
  if (!Number.isFinite(value) || String(value) !== normalized) return '金额精度无法保留，请核对原数值。';
  return '';
}

interface CarDraftEditorProps {
  team?: {
    classes: { noteField: string; editHint: string; beamSection: string; beamInput: string };
    needsCheck?: boolean;
    originalLinkCount: number;
    originalCurtainType: CurtainAirbagType | undefined;
    originalPitfalls: readonly string[];
    airbagLimit: number;
    priceLimit: number;
    referenceIssue: (links: ReferenceLink[]) => string;
  };
  onInputIssue?: (issue: string) => void;
  admin?: boolean;
  kind: 'edit_car' | 'new_car';
  car: CarDraftModel;
  title: string;
  summaryNote: string;
  readOnly: boolean;
  busy: boolean;
  isDirty: boolean;
  onChangeTitle: (next: string) => void;
  onChangeSummaryNote: (next: string) => void;
  onChangeCar: (next: CarDraftModel) => void;
  onSaveDraft: () => void;
  onSubmitForReview: () => void;
  canSubmit: boolean;
  isNewDraft: boolean;
  lockedFieldKeys?: ReadonlySet<string>;
}

export function CarDraftEditor({
  team,
  onInputIssue,
  admin = false,
  kind,
  car,
  title,
  summaryNote,
  readOnly,
  busy,
  isDirty,
  onChangeTitle,
  onChangeSummaryNote,
  onChangeCar,
  onSaveDraft,
  onSubmitForReview,
  canSubmit,
  isNewDraft,
  lockedFieldKeys,
}: CarDraftEditorProps) {
  const isFieldDisabled = (fieldKey: string) => readOnly || Boolean(lockedFieldKeys?.has(fieldKey));
  const [newLinkType, setNewLinkType] = useState<ReferenceLinkType>('official-spec');
  const [newLinkError, setNewLinkError] = useState<string | null>(null);
  const [keywordsInput, setKeywordsInput] = useState(car.keywords.join(', '));
  // Keep incomplete text outside the draft. Only an explicit empty input means unknown.
  const [pending, setPending] = useState<PendingInputs>({});
  const { linkLabel: newLinkLabel = '', linkUrl: newLinkUrl = '' } = pending;
  const NoteField = team ? 'textarea' : 'input';
  const countHint = team ? `请填 0 至 ${team.airbagLimit} 的整数，未核实请留空` : '请填非负整数，未核实请留空';
  function inputIssue(value: PendingInputs) {
    for (const [key, label] of priceFields) {
      const raw = value[key];
      const message = raw === undefined ? '' : priceError(raw, team?.priceLimit);
      if (message) return label + '有误，' + message;
    }
    const field = countFields.find(([key]) => value[key] !== undefined);
    if (field) return field[1] + '有误，' + countHint;
    return value.linkLabel || value.linkUrl ? pendingLinkHint : '';
  }
  const issue = inputIssue(pending);
  function updatePending(next: PendingInputs) {
    setPending(next);
    onInputIssue?.(inputIssue(next));
  }
  function editLink(linkLabel: string, linkUrl: string) {
    updatePending({ ...pending, linkLabel, linkUrl });
    setNewLinkError(null);
  }
  function updatePrice(key: PriceField, raw: string) {
    updatePending({ ...pending, [key]: raw });
    if (!priceError(raw, team?.priceLimit)) {
      onChangeCar({ ...car, price: { ...car.price, [key]: Number(raw) } });
    }
  }
  function updateCount(key: CountField, raw: string) {
    const value = Number(raw);
    if (raw !== '' && (!/^\d+$/.test(raw) || !Number.isSafeInteger(value) || (team && value > team.airbagLimit))) {
      updatePending({ ...pending, [key]: raw });
      return;
    }
    updatePending({ ...pending, [key]: undefined });
    onChangeCar({
      ...car,
      hardware: {
        ...car.hardware,
        airbags: { ...car.hardware.airbags, [key]: raw === '' ? null : value },
      },
    });
  }

  const hints = validateCarDraftHints(car, kind);
  const isVerifiedCar = car.verificationStatus === 'community-verified';
  const hasCurtainTagConflict = hasConflictingStandardCurtainTag(car);
  const teamEdit = team && kind === 'edit_car';

  function changePitfall(index: number, text: string) {
    const pitfalls = [...car.groupAdvice.pitfalls];
    pitfalls[index] = text;
    onChangeCar({ ...car, groupAdvice: { ...car.groupAdvice, pitfalls } });
  }

  function changeCurtainType(value: CurtainAirbagType | undefined) {
    const airbags = { ...car.hardware.airbags };
    // The selector displays an omitted value as unknown. Only an explicit edit may remove a stored suggestion.
    if (value === undefined || (teamEdit && team.originalCurtainType === undefined && value === 'unknown')) {
      delete airbags.curtainType;
    } else {
      airbags.curtainType = value;
    }
    onChangeCar({ ...car, hardware: { ...car.hardware, airbags } });
  }

  const handleAddReferenceLink = () => {
    const urlErr = validateReferenceUrlHint(newLinkUrl, newLinkType);
    if (urlErr) {
      setNewLinkError(urlErr);
      return;
    }
    if (!newLinkLabel.trim()) {
      setNewLinkError('请输入链接名称');
      return;
    }
    setNewLinkError(null);
    const link: ReferenceLink = {
      label: newLinkLabel.trim(),
      url: newLinkUrl.trim(),
      type: newLinkType,
    };
    const referenceLinks = [...car.referenceLinks, link];
    const problem = team?.referenceIssue(referenceLinks);
    if (problem) {
      setNewLinkError(problem);
      return;
    }
    onChangeCar({ ...car, referenceLinks });
    editLink('', '');
  };

  return (
    <section
      data-testid="wb-car-draft-editor"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-4"
    >
      {car.safetyProfile && (
        <p role="note" className="text-xs leading-relaxed text-[var(--overseas-warn-fg)]">
          该车型的字段级证据档案仅支持只读保留。改动关联图文、测试报告、安全硬件或标签将暂缓低风险导出。
        </p>
      )}
      {!team && <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--border-subtle)]">
        <div>
          <h2 className="text-[17px] font-bold text-[var(--text-primary)]">
            {kind === 'new_car' ? (car.model.trim() ? '新增车型 · ' + carTitle(car) : '新增待核验车型提案') : '车型资料编辑 · ' + carTitle(car)}
          </h2>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            {formatVerificationStatus(car.verificationStatus)} · 核验状态与署名由系统锁定
          </p>
        </div>
        <div className="flex items-center gap-2">
          {!readOnly && (
            <button
              type="button"
              disabled={busy || !!issue}
              data-testid="wb-save-draft-btn"
              onClick={onSaveDraft}
              className="min-h-[40px] px-3.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-xs font-semibold text-[var(--text-primary)] cursor-pointer disabled:opacity-50"
            >
              {isNewDraft ? '创建并保存草稿' : '保存草稿更新'}
            </button>
          )}
          {!readOnly && canSubmit && (
            <button
              type="button"
              disabled={busy || isDirty || !!issue}
              data-testid="wb-submit-draft-btn"
              onClick={onSubmitForReview}
              className="min-h-[40px] px-4 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              提交人工审核
            </button>
          )}
        </div>
      </div>}

      {/* P2-4: Explicit dirty draft warning preventing silent overwrite or submitting stale saved copy */}
      {!readOnly && issue && (
        <p role="alert" className="text-sm text-[#B91C1C]">{issue}</p>
      )}
      {!readOnly && isDirty && !issue && !team?.needsCheck && (
        <div
          data-testid="wb-dirty-draft-banner"
          className="p-2.5 rounded-[2px] bg-[#FFFBEB] border border-[#FCD34D] text-xs text-[#78350F] font-medium"
        >
          {team ? '修改尚未保存，请先保存再提交审核。' :
            <>请先点击「{isNewDraft ? '创建并保存草稿' : '保存草稿更新'}」，再处理证据图或提交审核。</>}
        </div>
      )}
      {!team && !readOnly && isNewDraft && !isDirty && (
        <div
          data-testid="wb-save-first-hint"
          className="p-2.5 rounded-[2px] bg-[#EFF6FF] border border-[#BFDBFE] text-xs text-[#1E3A8A] font-medium"
        >
          点击「创建并保存草稿」后，可上传证据图片。
        </div>
      )}

      {/* Strict v1 boundary banner */}
      <div
        className={`p-3 rounded-[2px] border-l-[3px] text-xs leading-relaxed ${
          kind === 'new_car' || isVerifiedCar
            ? 'bg-[#FFFBEB] border-l-[#D97706] text-[#78350F]'
            : 'bg-[#EFF6FF] border-l-[#1D4ED8] text-[#1E3A8A]'
        }`}
      >
        {team ? (
          <strong>填写有依据的变更，注明来源、年款和配置。不会直接修改官网、核验状态或署名。</strong>
        ) : kind === 'new_car' ? (
          <strong>
            请按官方或实拍资料填写安全配置，资料不清楚时请勿猜测。新增车型须人工复核，暂缓导出发布。
          </strong>
        ) : isVerifiedCar ? (
          <strong>
            修改已核验车型属于高风险变更，本机不能导出。如需发布，请另提数据 PR 交站长核对。
          </strong>
        ) : (
          <strong>
            未绑定细分版本的待核验车型可修订价格、关键词、资料说明、合规外链和证据图，由未参与编辑的审核员复核后可导出候选包。细分版本、核心安全硬件和群内共识暂缓导出。碰撞报告只读，请单独提交线索。
          </strong>
        )}
      </div>

      {/* Submission title & summary */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="block text-xs">
          <span className="font-semibold text-[var(--text-primary)]">本次提交标题 *</span>
          <input
            type="text"
            disabled={readOnly}
            value={title}
            onChange={(e) => onChangeTitle(e.target.value)}
            placeholder="例如：补充2026款终端报价说明与官网配置表截图"
            className="mt-1 w-full min-h-[40px] px-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm text-[var(--text-primary)] disabled:bg-[var(--bg-subtle)]"
          />
        </label>
        <label className="block text-xs">
          <span className="font-semibold text-[var(--text-primary)]">修改说明与依据摘要{team && '（送审前必填）'}</span>
          <NoteField
            {...(team ? { rows: 2, maxLength: 1200 } : { type: 'text' })}
            disabled={readOnly}
            value={summaryNote}
            onChange={(e) => onChangeSummaryNote(e.target.value)}
            placeholder="说明核对来源、适用年款与配置版本"
            className={team ? team.classes.noteField : 'mt-1 w-full min-h-[40px] px-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm text-[var(--text-primary)] disabled:bg-[var(--bg-subtle)]'}
          />
        </label>
      </div>

      {team && kind === 'edit_car' ?
        <p className={team.classes.editHint}>
          <strong>{carTitle(car)}</strong> · {ENERGY_LABELS[car.energyType]} · {BODY_LABELS[car.bodyType]} ·
          {' '}{formatVerificationStatus(car.verificationStatus)}{car.verifiedAt && ' ' + car.verifiedAt}
        </p> :
      <div className="pt-3 border-t border-[var(--border-subtle)]">
        <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">{!team && '1. '}车型资料</h3>
        {!team && kind === 'new_car' && <p className="mt-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">
          已有车系补充年款、动力或配置，请从「新增版本或纠错」进入。新车型由系统自动编号。
        </p>}
        {admin && <details className="break-all text-xs text-[var(--text-secondary)]">
          <summary className="min-h-11 cursor-pointer py-3">技术详情</summary>
          <p>车型编号　{car.id}</p><p>车型代号　{car.code}</p>
        </details>}
        <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">品牌</span>
            <input
              type="text"
              data-testid="wb-car-brand-input"
              placeholder="如 丰田"
              disabled={readOnly || kind === 'edit_car'}
              value={car.brand}
              onChange={(e) => onChangeCar({ ...car, brand: e.target.value })}
              className="mt-1 w-full min-h-11 px-2.5 rounded-[2px] border border-[var(--border-default)] text-base disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">车型名称</span>
            <input
              type="text"
              data-testid="wb-car-model-input"
              placeholder="如 凯美瑞（第九代）"
              disabled={readOnly || kind === 'edit_car'}
              value={car.model}
              onChange={(e) => onChangeCar({ ...car, model: e.target.value })}
              className="mt-1 w-full min-h-11 px-2.5 rounded-[2px] border border-[var(--border-default)] text-base disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">能源类型</span>
            <select
              disabled={readOnly || kind === 'edit_car'}
              value={car.energyType}
              onChange={(e) => onChangeCar({ ...car, energyType: e.target.value as EnergyType })}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            >
              {(['ice', 'hybrid', 'ev'] as EnergyType[]).map((et) => (
                <option key={et} value={et}>
                  {ENERGY_LABELS[et]}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">车身形式</span>
            <select
              disabled={readOnly || kind === 'edit_car'}
              value={car.bodyType}
              onChange={(e) => onChangeCar({ ...car, bodyType: e.target.value as BodyType })}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            >
              {(['sedan', 'suv', 'mpv'] as BodyType[]).map((bt) => (
                <option key={bt} value={bt}>
                  {BODY_LABELS[bt]}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">核验状态（系统锁定）</span>
            <input
              type="text"
              disabled
              value={`${formatVerificationStatus(car.verificationStatus)}${car.verifiedAt ? ` · ${car.verifiedAt}` : ''}`}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-xs bg-[var(--bg-subtle)] text-[var(--text-muted)]"
            />
          </label>
        </div>
      </div>}

      {/* Price & non-safety fields */}
      <div className="pt-3 border-t border-[var(--border-subtle)]">
        <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">{!team && '2. '}价格、搜索关键词与资料说明</h3>
        {!team && <p className="my-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">待核验车常规可改字段</p>}
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          {priceFields.map(([key, label]) => {
            const raw = pending[key];
            const error = raw === undefined ? '' : priceError(raw, team?.priceLimit);
            const id = 'wb-' + key;
            return (
              <label key={key} className="block text-xs">
                <span className="text-[var(--text-secondary)]">{label}</span>
                <input
                  type="text"
                  inputMode="decimal"
                  aria-label={label}
                  data-testid={id}
                  disabled={isFieldDisabled('price.' + key)}
                  aria-invalid={!!error}
                  aria-describedby={error ? id + '-error' : undefined}
                  value={raw ?? car.price[key]}
                  onChange={(e) => updatePrice(key, e.target.value)}
                  onBlur={() => {
                    if (raw !== undefined && !error) updatePending({ ...pending, [key]: undefined });
                  }}
                  className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
                />
                {error && <span id={id + '-error'} className="mt-1.5 block text-[#B91C1C]">{error}</span>}
              </label>
            );
          })}
          <label className="block text-xs sm:col-span-2">
            <span className="text-[var(--text-secondary)]">价格补充说明</span>
            <input
              type="text"
              disabled={readOnly}
              value={car.price.note ?? ''}
              onChange={(e) =>
                onChangeCar({ ...car, price: { ...car.price, note: e.target.value } })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-3">
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">搜索关键词（英文逗号分隔）</span>
            <input
              type="text"
              data-testid="wb-keywords-input"
              disabled={readOnly}
              value={keywordsInput}
              onChange={(e) => {
                setKeywordsInput(e.target.value);
                const list = e.target.value
                  .split(',')
                  .map((s) => s.trim())
                  .filter(Boolean);
                onChangeCar({ ...car, keywords: list });
              }}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">资料来源补充说明</span>
            <input
              type="text"
              disabled={readOnly}
              value={car.dataSourceNote ?? ''}
              onChange={(e) => {
                const v = e.target.value.trim();
                const next = { ...car };
                if (v) next.dataSourceNote = e.target.value;
                else delete next.dataSourceNote;
                onChangeCar(next);
              }}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
        </div>
      </div>

      {/* P1-7: Safety hardware section with explicit nullable/unfilled inputs for new cars */}
      <div className="pt-3 border-t border-[var(--border-subtle)] space-y-3">
        <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">{team ? '安全配置' : '3. 主被动安全硬件'}</h3>
        <p className="my-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {team
            ? kind === 'edit_car'
              ? '原档中的 0 或「否」可能是占位值，不能据此认定未配备。缺少依据时请保留原值。'
              : '未核实的数量请留空。配置不明时选「未核实 / 留空」，不要填 0 或选「否」。'
            : '修改此区字段后，首版仅可人工复核并暂缓自动发布。未知项请保持留空。'}
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {countFields.map(([key, label, id]) => (
            <label key={key} className="block text-xs">
              <span className="text-[var(--text-secondary)]">{label}</span>
              <input
                type="text"
                inputMode="numeric"
                data-testid={id}
                disabled={isFieldDisabled('hardware.airbags.' + key)}
                placeholder="未核实/留空"
                aria-invalid={pending[key] !== undefined}
                aria-describedby={pending[key] !== undefined ? id + '-error' : undefined}
                value={pending[key] ?? car.hardware.airbags[key] ?? ''}
                onChange={(e) => updateCount(key, e.target.value)}
                className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
              />
              {pending[key] !== undefined && (
                <span id={id + '-error'} className="mt-1.5 block text-[#B91C1C]">{countHint}</span>
              )}
            </label>
          ))}
          {(['front', 'rear'] as const).map(row => {
            const { seatbelts } = car.hardware;
            return (
              <label key={row} className="block min-w-0 text-xs">
                <span className="text-[var(--text-secondary)]">{row === 'front' ? '前排' : '后排'}安全带</span>
                <select
                  data-testid={`wb-seatbelt-${row}`}
                  disabled={isFieldDisabled(`hardware.seatbelts.${row}.type`)}
                  value={seatbelts[row].type}
                  onChange={(e) => onChangeCar({
                    ...car,
                    hardware: {
                      ...car.hardware,
                      seatbelts: {
                        ...seatbelts,
                        [row]: { ...seatbelts[row], type: e.target.value as SeatbeltRestraintType },
                      },
                    },
                  })}
                  className="mt-1 w-full min-h-[44px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
                >
                  {SEATBELT_TYPES.map(type => <option key={type} value={type}>{type}</option>)}
                </select>
              </label>
            );
          })}
        </div>
        <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
          只确认预紧和限力时，选「{GENERAL_PRETENSIONER}」。预紧器数量、动态锁舌和后排中间座位需另查。
          {car.hardware.seatbelts.rear.type === GENERAL_PRETENSIONER && !car.safetyTags.includes('rear-pretensioner') &&
            (team
              ? '可照常送审。后排预紧标签由负责人在发布前核对。'
              : '本机可保存草稿。当前缺少后排预紧标签，送审前需由维护者核对补齐。')}
        </p>

        {/* Tri-state safety booleans (never defaulting blindly to false) */}
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5">
          {(
            [
              ['curtainStandard', '标配侧气帘', car.hardware.airbags.curtainStandard],
              ['knee', '膝部气囊', car.hardware.airbags.knee],
              ['center', '中央气囊', car.hardware.airbags.center],
              ['rearSide', '后排侧气囊', car.hardware.airbags.rearSide],
            ] as const
          ).map(([field, label, val]) => (
            <label key={field} className="block text-xs">
              <span className="text-[var(--text-secondary)]">{label}</span>
              <select
                data-testid={`wb-bool-${field}`}
                disabled={isFieldDisabled(`hardware.airbags.${field}`)}
                value={formatTriStateBool(val)}
                onChange={(e) =>
                  onChangeCar({
                    ...car,
                    hardware: {
                      ...car.hardware,
                      airbags: { ...car.hardware.airbags, [field]: parseTriStateBool(e.target.value) },
                    },
                  })
                }
                className="mt-1 w-full min-h-[36px] px-2 rounded-[2px] border border-[var(--border-default)] text-xs disabled:bg-[var(--bg-subtle)]"
              >
                <option value="">未核实 / 留空</option>
                <option value="true">是</option>
                <option value="false">否</option>
              </select>
            </label>
          ))}
          {(
            [
              ['aebStandard', '标配 AEB', car.hardware.activeSafety.aebStandard],
              ['l2Standard', '标配 L2', car.hardware.activeSafety.l2Standard],
            ] as const
          ).map(([field, label, val]) => (
            <label key={field} className="block text-xs">
              <span className="text-[var(--text-secondary)]">{label}</span>
              <select
                data-testid={`wb-bool-${field}`}
                disabled={isFieldDisabled(`hardware.activeSafety.${field}`)}
                value={formatTriStateBool(val)}
                onChange={(e) =>
                  onChangeCar({
                    ...car,
                    hardware: {
                      ...car.hardware,
                      activeSafety: { ...car.hardware.activeSafety, [field]: parseTriStateBool(e.target.value) },
                    },
                  })
                }
                className="mt-1 w-full min-h-[36px] px-2 rounded-[2px] border border-[var(--border-default)] text-xs disabled:bg-[var(--bg-subtle)]"
              >
                <option value="">未核实 / 留空</option>
                <option value="true">是</option>
                <option value="false">否</option>
              </select>
            </label>
          ))}
        </div>

        {team && <details className={team.classes.beamSection}>
          <summary className="min-h-11 cursor-pointer py-3 font-semibold">前防撞梁材质（选填）</summary>
          <label className="block pb-3">
            <span className="text-[var(--text-secondary)]">有资料再改。图注已写过的依据不用重复填。</span>
            <input aria-label="前防撞梁材质" maxLength={500} disabled={readOnly}
              className={team.classes.beamInput}
              value={car.hardware.bodyStructure.frontBumperMaterial}
              onChange={e => onChangeCar({
                ...car, hardware: { ...car.hardware,
                  bodyStructure: { ...car.hardware.bodyStructure, frontBumperMaterial: e.target.value } },
              })} />
          </label>
        </details>}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="min-w-0 text-xs">
            <label className="block">
              <span className="text-[var(--text-secondary)]">
                侧气帘形态（独立于是否全系标配，按实车资料选择）
              </span>
              <select
                data-testid="wb-curtain-type-select"
                disabled={isFieldDisabled('hardware.airbags.curtainType')}
                value={car.hardware.airbags.curtainType ?? 'unknown'}
                onChange={(e) => changeCurtainType(e.target.value as CurtainAirbagType)}
                className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
              >
                {CURTAIN_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
            {teamEdit && car.hardware.airbags.curtainType !== team.originalCurtainType && (
              <button
                type="button"
                className="min-h-11 cursor-pointer text-left text-sm font-semibold text-[var(--accent)] disabled:opacity-50"
                disabled={busy || isFieldDisabled('hardware.airbags.curtainType')}
                onClick={() => changeCurtainType(team.originalCurtainType)}
              >
                恢复原值 · {team.originalCurtainType === undefined ? '未填写' : formatCurtainType(team.originalCurtainType)}
              </button>
            )}
          </div>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">气囊备注</span>
            <input
              type="text"
              disabled={readOnly}
              value={car.hardware.airbags.note ?? ''}
              onChange={(e) =>
                onChangeCar({
                  ...car,
                  hardware: {
                    ...car.hardware,
                    airbags: { ...car.hardware.airbags, note: e.target.value },
                  },
                })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
        </div>

        {hasCurtainTagConflict && (
          <div
            data-testid="wb-curtain-tag-conflict-banner"
            role="alert"
            className="p-2.5 rounded-[2px] bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#7F1D1D] flex flex-wrap items-center justify-between gap-2"
          >
            <span className="font-medium leading-relaxed">
              标签冲突提示：当前草稿仍保留旧的「标配侧气帘」标签，但侧气帘已设为短气帘或非全系标配，保存与校验将被拦截。请确认移除该冲突标签后再保存。
            </span>
            {!readOnly && (
              <button
                type="button"
                disabled={busy}
                data-testid="wb-remove-curtain-tag-btn"
                onClick={() => onChangeCar(removeConflictingStandardCurtainTag(car))}
                className="min-h-[34px] px-3 rounded-[2px] bg-[#B91C1C] hover:bg-[#991B1B] text-white text-xs font-semibold cursor-pointer disabled:opacity-50 shrink-0"
              >
                确认移除冲突的贯穿标配标签（仅更新本地草稿）
              </button>
            )}
          </div>
        )}
      </div>

      {/* P1-R2-02: Required groupAdvice controls (no fabricated defaults) */}
      <div className="pt-3 border-t border-[var(--border-subtle)] space-y-3">
        <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">{team ? '版本差异与选购建议' : '4. 群内共识与起买建议'}</h3>
        <p className="my-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {team ? '只改有依据的部分。写清低配少了什么、从哪款补齐。证据不足时保留原文或注明待核实。'
            : '必填项，请据实填写。修改既有车该区将暂缓自动发布。'}
        </p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="block text-xs">
            <span className="font-semibold text-[var(--text-primary)]">
              一句话总结 / 避坑提示{!team && ' *'}
            </span>
            <NoteField
              {...(team ? { rows: 6, maxLength: 500 } : { type: 'text' })}
              data-testid="wb-advice-oneliner-input"
              disabled={readOnly}
              value={car.groupAdvice.oneLiner}
              onChange={(e) =>
                onChangeCar({
                  ...car,
                  groupAdvice: { ...car.groupAdvice, oneLiner: e.target.value },
                })
              }
              placeholder="例如：待核验车型，安全配置及碰撞成绩待补齐实证"
              className={team ? team.classes.noteField : 'mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]'}
            />
          </label>
          <label className="block text-xs">
            <span className="font-semibold text-[var(--text-primary)]">
              {team ? '版本怎么选' : '推荐起买配置版本 *'}
            </span>
            <NoteField
              {...(team ? { rows: 4, maxLength: 500 } : { type: 'text' })}
              data-testid="wb-advice-recommended-trim-input"
              disabled={readOnly}
              value={car.groupAdvice.recommendedTrim}
              onChange={(e) =>
                onChangeCar({
                  ...car,
                  groupAdvice: { ...car.groupAdvice, recommendedTrim: e.target.value },
                })
              }
              placeholder="例如：待核实（需结合配置表确认）"
              className={team ? team.classes.noteField : 'mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]'}
            />
          </label>
        </div>
        {teamEdit && team.originalPitfalls.length > 0 && (
          <div className={team.classes.editHint}>
            <h4 className="font-semibold">买前留意</h4>
            <p className="my-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">
              官网详情和对比页会逐条展示。只改有依据的条目，保留原顺序。请由编辑投稿、站长审核。
            </p>
            <div className="space-y-3">
              {team.originalPitfalls.map((original, i) => {
                const value = car.groupAdvice.pitfalls[i];
                const disabled = busy || isFieldDisabled('groupAdvice.pitfalls.' + i);
                return (
                  <div key={i}>
                    <label className="block text-xs">
                      <span className="font-semibold text-[var(--text-primary)]">买前留意 · 第 {i + 1} 条</span>
                      <textarea
                        data-testid={'wb-pitfall-' + i}
                        className={team.classes.noteField}
                        rows={3}
                        maxLength={500}
                        disabled={disabled}
                        value={value}
                        onChange={e => changePitfall(i, e.target.value)}
                      />
                    </label>
                    {value !== original && (
                      <button
                        type="button"
                        className="min-h-11 cursor-pointer text-left text-sm font-semibold text-[var(--accent)] disabled:opacity-50"
                        disabled={disabled}
                        onClick={() => changePitfall(i, original)}
                      >
                        恢复第 {i + 1} 条原文
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Reference links */}
      <div className="pt-3 border-t border-[var(--border-subtle)] space-y-2">
        <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">{team ? '公开来源' : '5. 外链溯源资料'}</h3>
        <p className="my-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">仅支持已备案的官方与权威测评网站链接，禁止删除既有来源</p>
        {car.referenceLinks.length > 0 ? (
          <ul className="space-y-1.5">
            {car.referenceLinks.map((lk, idx) => (
              <li
                key={`${lk.url}-${idx}`}
                className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-xs"
              >
                <span className={team && idx >= team.originalLinkCount ? 'flex min-w-0 flex-col break-all' : 'truncate'}>
                  <span className="font-semibold text-[var(--text-primary)] mr-1.5">
                    [{REFERENCE_LINK_TYPE_LABELS[lk.type]}] {lk.label}
                  </span>
                  <span className="font-mono-num text-[var(--text-muted)]">{lk.url}</span>
                </span>
                {team && !readOnly && idx >= team.originalLinkCount && (
                  <button type="button" className="shrink-0 font-semibold text-[var(--accent)]"
                    onClick={() => onChangeCar({ ...car, referenceLinks: car.referenceLinks.filter((_, i) => i !== idx) })}>
                    移除新增链接
                  </button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-[var(--text-muted)]">暂无外部溯源链接</p>
        )}

        {!readOnly && (
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 pt-1">
            <select
              aria-label="外链类型"
              value={newLinkType}
              onChange={(e) => { setNewLinkType(e.target.value as ReferenceLinkType); setNewLinkError(null); }}
              className="sm:col-span-2 min-h-[38px] px-2 rounded-[2px] border border-[var(--border-default)] text-xs"
            >
              {REF_TYPES.map((rt) => (
                <option key={rt} value={rt}>
                  {REFERENCE_LINK_TYPE_LABELS[rt]}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={newLinkLabel}
              aria-label="链接标题"
              onChange={(e) => editLink(e.target.value, newLinkUrl)}
              placeholder="链接标题（如官方配置表）"
              className="sm:col-span-3 min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-xs"
            />
            <input
              type="url"
              value={newLinkUrl}
              aria-label="外链地址"
              onChange={(e) => editLink(newLinkLabel, e.target.value)}
              placeholder="https://www.ciasi.org.cn/products/show-1234.html"
              className="sm:col-span-5 min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-xs"
            />
            <button
              type="button"
              onClick={handleAddReferenceLink}
              className="sm:col-span-2 min-h-[38px] px-3 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-xs font-medium cursor-pointer"
            >
              追加外链
            </button>
          </div>
        )}
        {!readOnly && (newLinkLabel || newLinkUrl) && (
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <p className="text-[var(--text-secondary)]">{pendingLinkHint}</p>
            <button type="button" className="font-semibold text-[var(--accent)]" onClick={() => {
              editLink('', '');
              setNewLinkType('official-spec');
            }}>
              清空待追加内容
            </button>
          </div>
        )}
        {newLinkError && (
          <p role="alert" className="text-xs text-[#B91C1C] font-medium">{newLinkError}</p>
        )}
      </div>

      {/* Advisory client hints */}
      {!team && hints.length > 0 && (
        <div
          data-testid="wb-form-hints"
          className="p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FECACA] text-xs text-[#7F1D1D] space-y-1"
        >
          <div className="font-bold">填写提醒（提交后将由系统执行最终规则校验）：</div>
          <ul className="list-disc pl-4 space-y-0.5">
            {hints.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
