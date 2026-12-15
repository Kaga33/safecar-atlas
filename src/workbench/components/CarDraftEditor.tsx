import { useState } from 'react';
import {
  BODY_LABELS,
  ENERGY_LABELS,
  REFERENCE_LINK_TYPE_LABELS,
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

const CURTAIN_TYPE_OPTIONS: { value: CurtainAirbagType; label: string }[] = [
  { value: 'unknown', label: '未知 / 待核实 (unknown)' },
  { value: 'full', label: '前后贯穿式全覆盖 (full)' },
  { value: 'short', label: '短气帘 / 仅前排 (short)' },
  { value: 'high-trim-only', label: '仅中高配配备 (high-trim-only)' },
  { value: 'none', label: '全系无侧气帘 (none)' },
];

const SEATBELT_OPTIONS: SeatbeltRestraintType[] = [
  '火药双预紧限力',
  '电机预紧限力',
  '火药预紧限力',
  '仅限力式',
  '普通锁止式',
  '待核实',
];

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

interface CarDraftEditorProps {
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
  const [newLinkLabel, setNewLinkLabel] = useState('');
  const [newLinkUrl, setNewLinkUrl] = useState('');
  const [newLinkType, setNewLinkType] = useState<ReferenceLinkType>('official-spec');
  const [newLinkError, setNewLinkError] = useState<string | null>(null);
  const [keywordsInput, setKeywordsInput] = useState(car.keywords.join(', '));

  const hints = validateCarDraftHints(car, kind);
  const isVerifiedCar = car.verificationStatus === 'community-verified';
  const hasCurtainTagConflict = hasConflictingStandardCurtainTag(car);

  const handleAddReferenceLink = () => {
    const urlErr = validateReferenceUrlHint(newLinkUrl);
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
    onChangeCar({
      ...car,
      referenceLinks: [...car.referenceLinks, link],
    });
    setNewLinkLabel('');
    setNewLinkUrl('');
  };

  return (
    <section
      data-testid="wb-car-draft-editor"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-4"
    >
      {car.safetyProfile && (
        <p role="note" className="text-xs leading-relaxed text-[var(--overseas-warn-fg)]">
          字段证据与版本仅支持只读保留。改动关联图文、测试报告、硬件或标签将暂停低风险导出。
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--border-subtle)]">
        <div>
          <h2 className="text-sm font-bold text-[var(--text-primary)]">
            {kind === 'new_car' ? '新增待核验车型提案' : `车型资料编辑：${car.brand} ${car.model}`}
          </h2>
          <p className="font-mono-num text-xs text-[var(--text-muted)] mt-0.5">
            ID: {car.id || '（待填写唯一 kebab-case ID）'} · 当前核验状态：{car.verificationStatus}（核验字段与署名受 catalog_guard 红线锁定）
          </p>
        </div>
        <div className="flex items-center gap-2">
          {!readOnly && (
            <button
              type="button"
              disabled={busy}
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
              disabled={busy || isDirty}
              data-testid="wb-submit-draft-btn"
              onClick={onSubmitForReview}
              className="min-h-[40px] px-4 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              提交人工审核（冻结快照）
            </button>
          )}
        </div>
      </div>

      {/* P2-4: Explicit dirty draft warning preventing silent overwrite or submitting stale saved copy */}
      {!readOnly && isDirty && (
        <div
          data-testid="wb-dirty-draft-banner"
          className="p-2.5 rounded-[2px] bg-[#FFFBEB] border border-[#FCD34D] text-xs text-[#78350F] font-medium"
        >
          当前表单存在未保存修改：请先点击右上角「{isNewDraft ? '创建并保存草稿' : '保存草稿更新'}」，保存后即可上传/移除证据图{isNewDraft ? '、导入 AI 候选包' : ''}或提交审核，避免未保存内容丢失或送审旧稿。
        </div>
      )}
      {!readOnly && isNewDraft && !isDirty && (
        <div
          data-testid="wb-save-first-hint"
          className="p-2.5 rounded-[2px] bg-[#EFF6FF] border border-[#BFDBFE] text-xs text-[#1E3A8A] font-medium"
        >
          操作提示：如需上传证据图片或导入 AI 候选包，请先点击右上角「创建并保存草稿」生成草稿单，保存后下方证据图上传区与 AI 候选面板将自动解锁。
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
        {kind === 'new_car' ? (
          <strong>
            首版高风险管控提示：新增车型必须填写唯一合法 ID 并基于实证录入安全配置（禁止无依据默认预填）；可在工作台提案、Diff 与人工复核，但首版一律暂停自动导出/发布（硬阻塞）。
          </strong>
        ) : isVerifiedCar ? (
          <strong>
            已核验车型提示：修改已核验车将触发 catalog_guard 高风险门禁，人工复核通过后将进入待 03-C 正式签名或红线阻塞态，禁止低风险导出。
          </strong>
        ) : (
          <strong>
            低风险通道范围：修改本待核验车型的价格区间/备注、检索词、资料说明及新增合规外链/证据图，经双人复核后可导出低风险候选包；修改安全硬件、群内共识或碰撞报告将自动进入首版暂停发布阻塞态。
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
          <span className="font-semibold text-[var(--text-primary)]">修改说明与依据摘要</span>
          <input
            type="text"
            disabled={readOnly}
            value={summaryNote}
            onChange={(e) => onChangeSummaryNote(e.target.value)}
            placeholder="说明核对来源、适用年款与配置版本"
            className="mt-1 w-full min-h-[40px] px-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm text-[var(--text-primary)] disabled:bg-[var(--bg-subtle)]"
          />
        </label>
      </div>

      {/* Identity section (P1-7: editable non-hardcoded ID for new_car; locked for edit_car) */}
      <div className="pt-3 border-t border-[var(--border-subtle)]">
        <h3 className="text-xs font-bold text-[var(--text-primary)] mb-2">
          1. 基础身份（既有车型只读锁定，新增车型须填写唯一合法 kebab-case ID）
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {kind === 'new_car' && (
            <label className="block text-xs sm:col-span-3">
              <span className="font-semibold text-[var(--text-primary)]">车型唯一 ID（kebab-case，必填）*</span>
              <input
                type="text"
                data-testid="wb-new-car-id-input"
                disabled={readOnly}
                value={car.id}
                onChange={(e) => onChangeCar({ ...car, id: e.target.value })}
                placeholder="例如：byd-seal-06-2026（仅小写字母、数字和连字符）"
                className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
              />
            </label>
          )}
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">品牌</span>
            <input
              type="text"
              data-testid="wb-car-brand-input"
              disabled={readOnly || kind === 'edit_car'}
              value={car.brand}
              onChange={(e) => onChangeCar({ ...car, brand: e.target.value })}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">车型名称</span>
            <input
              type="text"
              data-testid="wb-car-model-input"
              disabled={readOnly || kind === 'edit_car'}
              value={car.model}
              onChange={(e) => onChangeCar({ ...car, model: e.target.value })}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">代号</span>
            <input
              type="text"
              data-testid="wb-car-code-input"
              disabled={readOnly || kind === 'edit_car'}
              value={car.code}
              onChange={(e) => onChangeCar({ ...car, code: e.target.value })}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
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
            <span className="text-[var(--text-secondary)]">核验状态（红线锁定）</span>
            <input
              type="text"
              disabled
              value={`${car.verificationStatus}${car.verifiedAt ? ` · ${car.verifiedAt}` : ''}`}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-xs bg-[var(--bg-subtle)] text-[var(--text-muted)]"
            />
          </label>
        </div>
      </div>

      {/* Price & non-safety fields */}
      <div className="pt-3 border-t border-[var(--border-subtle)]">
        <h3 className="text-xs font-bold text-[var(--text-primary)] mb-2">
          2. 价格、检索词与资料说明（待核验车低风险白名单字段）
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">指导价下限（万元）</span>
            <input
              type="number"
              step="0.01"
              disabled={readOnly}
              value={car.price.msrpMin}
              onChange={(e) =>
                onChangeCar({ ...car, price: { ...car.price, msrpMin: Number(e.target.value) || 0 } })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">指导价上限（万元）</span>
            <input
              type="number"
              step="0.01"
              disabled={readOnly}
              value={car.price.msrpMax}
              onChange={(e) =>
                onChangeCar({ ...car, price: { ...car.price, msrpMax: Number(e.target.value) || 0 } })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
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
        <h3 className="text-xs font-bold text-[var(--text-primary)]">
          3. 主被动安全硬件（修改将触发首版暂停发布 / 03-C 高风险阻塞；未知项保持留空，禁止无依据预设）
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">最低配气囊数</span>
            <input
              type="number"
              min={0}
              data-testid="wb-airbags-base-count"
              disabled={isFieldDisabled('hardware.airbags.baseCount')}
              placeholder="未核实/留空"
              value={car.hardware.airbags.baseCount === null ? '' : car.hardware.airbags.baseCount}
              onChange={(e) => {
                const raw = e.target.value.trim();
                const nextVal = raw === '' ? null : Math.max(0, Math.trunc(Number(raw)));
                onChangeCar({
                  ...car,
                  hardware: {
                    ...car.hardware,
                    airbags: { ...car.hardware.airbags, baseCount: Number.isNaN(nextVal as number) ? null : nextVal },
                  },
                });
              }}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">送测气囊数</span>
            <input
              type="number"
              min={0}
              data-testid="wb-airbags-tested-count"
              disabled={isFieldDisabled('hardware.airbags.testedCount')}
              placeholder="未核实/留空"
              value={car.hardware.airbags.testedCount === null ? '' : car.hardware.airbags.testedCount}
              onChange={(e) => {
                const raw = e.target.value.trim();
                const nextVal = raw === '' ? null : Math.max(0, Math.trunc(Number(raw)));
                onChangeCar({
                  ...car,
                  hardware: {
                    ...car.hardware,
                    airbags: { ...car.hardware.airbags, testedCount: Number.isNaN(nextVal as number) ? null : nextVal },
                  },
                });
              }}
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] font-mono-num text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">前排安全带</span>
            <select
              disabled={readOnly}
              value={car.hardware.seatbelts.front.type}
              onChange={(e) =>
                onChangeCar({
                  ...car,
                  hardware: {
                    ...car.hardware,
                    seatbelts: {
                      ...car.hardware.seatbelts,
                      front: { ...car.hardware.seatbelts.front, type: e.target.value as SeatbeltRestraintType },
                    },
                  },
                })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            >
              {SEATBELT_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">后排安全带</span>
            <select
              disabled={readOnly}
              value={car.hardware.seatbelts.rear.type}
              onChange={(e) =>
                onChangeCar({
                  ...car,
                  hardware: {
                    ...car.hardware,
                    seatbelts: {
                      ...car.hardware.seatbelts,
                      rear: { ...car.hardware.seatbelts.rear, type: e.target.value as SeatbeltRestraintType },
                    },
                  },
                })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            >
              {SEATBELT_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
        </div>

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
                <option value="true">是 (true)</option>
                <option value="false">否 (false)</option>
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
                <option value="true">是 (true)</option>
                <option value="false">否 (false)</option>
              </select>
            </label>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="block text-xs">
            <span className="text-[var(--text-secondary)]">
              侧气帘形态（curtainType，独立于是否全系标配：可选 完整贯穿 / 短气帘 / 形态待核实）
            </span>
            <select
              data-testid="wb-curtain-type-select"
              disabled={isFieldDisabled('hardware.airbags.curtainType')}
              value={car.hardware.airbags.curtainType ?? 'unknown'}
              onChange={(e) =>
                onChangeCar({
                  ...car,
                  hardware: {
                    ...car.hardware,
                    airbags: {
                      ...car.hardware.airbags,
                      curtainType: e.target.value as CurtainAirbagType,
                    },
                  },
                })
              }
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            >
              {CURTAIN_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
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
              标签冲突提示：当前草稿仍保留旧的「标配侧气帘（standard-curtain-airbag）」标签，但侧气帘已设为短气帘或非全系标配，保存与校验将被拦截。请确认移除该冲突标签后再保存。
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
        <h3 className="text-xs font-bold text-[var(--text-primary)]">
          4. 群内共识与起买建议（groupAdvice 必填项；禁止无依据虚构文案，修改既有车该区将进入首版暂停发布态）
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="block text-xs">
            <span className="font-semibold text-[var(--text-primary)]">
              一句话总结 / 避坑提示（groupAdvice.oneLiner）*
            </span>
            <input
              type="text"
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
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
          <label className="block text-xs">
            <span className="font-semibold text-[var(--text-primary)]">
              推荐起买配置版本（groupAdvice.recommendedTrim）*
            </span>
            <input
              type="text"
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
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-sm disabled:bg-[var(--bg-subtle)]"
            />
          </label>
        </div>
      </div>

      {/* Reference links */}
      <div className="pt-3 border-t border-[var(--border-subtle)] space-y-2">
        <h3 className="text-xs font-bold text-[var(--text-primary)]">
          5. 外链溯源资料（严格 HTTPS 正向域名白名单展示，服务端零外链抓取，禁止删除既有链接）
        </h3>
        {car.referenceLinks.length > 0 ? (
          <ul className="space-y-1.5">
            {car.referenceLinks.map((lk, idx) => (
              <li
                key={`${lk.url}-${idx}`}
                className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-xs"
              >
                <span className="truncate">
                  <span className="font-semibold text-[var(--text-primary)] mr-1.5">
                    [{REFERENCE_LINK_TYPE_LABELS[lk.type]}] {lk.label}
                  </span>
                  <span className="font-mono-num text-[var(--text-muted)]">{lk.url}</span>
                </span>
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
              onChange={(e) => setNewLinkType(e.target.value as ReferenceLinkType)}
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
              onChange={(e) => setNewLinkLabel(e.target.value)}
              placeholder="链接标题（如官方配置表）"
              className="sm:col-span-3 min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] text-xs"
            />
            <input
              type="url"
              value={newLinkUrl}
              onChange={(e) => setNewLinkUrl(e.target.value)}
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
        {newLinkError && <p className="text-xs text-[#B91C1C] font-medium">{newLinkError}</p>}
      </div>

      {/* Advisory client hints */}
      {hints.length > 0 && (
        <div
          data-testid="wb-form-hints"
          className="p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FECACA] text-xs text-[#7F1D1D] space-y-1"
        >
          <div className="font-bold">前端填写提示（最终裁决以后端 catalog_guard.py 与 validate_cars.py 为准）：</div>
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
