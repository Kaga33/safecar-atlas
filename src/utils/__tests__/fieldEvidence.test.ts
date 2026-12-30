import { describe, expect, it } from 'vitest';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import sharedRules from '../../../scripts/shared_rules.json';
import { cars, originalCars } from './catalogCohort';
import type { CarModel, SafetyProfileV1 } from '../../types/car';
import { DEFAULT_FILTERS, filterAndSortCars, getFilterGaps } from '../carFilters';
import { effectiveSafetyTags, evidencePhoto, officialReport, resolveFieldEvidence, resolveReportEvidence } from '../fieldEvidence';
import { hardwareEvidence, visibleCounts } from '../hardwareDisplay';

const center = 'hardware.airbags.center';
const checked = { status: 'checked', checkedAt: '2024-02-29' } as const;

it('字段证据只绑定同车无版本参数的合规原图', () => {
  const car = { ...cars[0], id: 'test-car' };
  const valid = '/images/evidence/test-car/detail_v2.webp';
  expect(evidencePhoto(car, valid)).toBe(true);
  for (const url of [valid + '?v=1', valid.replace('_v2', '.v2'), valid.replace('test-car', 'other'),
    '/images/evidence/test-car/con.webp', '/images/cars/detail_v2.webp']) {
    expect(evidencePhoto(car, url)).toBe(false);
  }
  for (const id of ['tests', 'test_car', 'a', 'a'.repeat(82)]) {
    expect(evidencePhoto({ ...car, id }, '/images/evidence/' + id + '/detail.webp')).toBe(false);
  }
});

it('中保研报告号须为正整数且不能带前导零，合法编码保留原链接', () => {
  const url = (id: string) => 'https://www.ciasi.org.cn/products/show-' + id + '.html';
  for (const id of ['0', '0725', '%30', '%30725', '0%37%32%35']) {
    expect(officialReport({ agency: 'C-IASI', reportUrl: url(id) })).toBeNull();
  }
  const reportUrl = url('%3990001');
  expect(officialReport({ agency: 'C-IASI', reportUrl })).toEqual({ url: reportUrl, key: 'C-IASI:990001' });
});

function profiled(base: CarModel): CarModel & { safetyProfile: SafetyProfileV1 } {
  const appliesTo = { versionId: 'v-1', scope: { kind: 'all' } } as const;
  const url = 'https://www.miit.gov.cn/synthetic/spec.pdf';
  return {
    ...structuredClone(base), id: 'synthetic', safetyTags: [], crashTests: [],
    referenceLinks: [{ url, label: '合成资料', type: 'official-spec' }],
    safetyProfile: {
      schemaVersion: 1, seriesId: 'series-a', currentVersionId: 'v-1',
      versions: { 'v-1': {
        market: 'CN', modelYear: 2026, generationId: 'g-a', revisionId: 'rev-a',
        trims: { 't-a': '甲', 't-b': '乙' }, basisSourceIds: ['s-a'],
        packages: { 'pkg-a': { name: '合成包', trimIds: ['t-b'] } },
      } },
      sources: { 's-a': {
        kind: 'spec', ref: { type: 'link', url, linkType: 'official-spec' }, credit: 'official',
        subject: { kind: 'sale', ...appliesTo }, review: { status: 'pending' },
        locator: { page: 2, section: '合成配置表 · 甲乙两列', excerpt: '图例 ● 标配，— 无。示例行' },
      } },
      claims: { 'c-a': {
        target: { fieldKey: 'hardware.airbags.center' }, appliesTo: structuredClone(appliesTo),
        sourceIds: ['s-a'], review: { status: 'pending' }, result: { kind: 'availability', value: 'unknown' },
      } },
    },
  };
}

function addReport(car: ReturnType<typeof profiled>, n: number) {
  const p = car.safetyProfile;
  const reportKey = 'C-IASI:' + n;
  car.crashTests.push({
    agency: 'C-IASI', protocolVersion: '合成规程', testedTrim: '送测版', testYear: 2025,
    reportUrl: 'https://www.ciasi.org.cn/products/show-' + n + '.html',
  });
  const sid = 's-test-' + n;
  p.sources[sid] = {
    kind: 'crash', ref: { type: 'report', reportKey }, credit: 'agency',
    subject: { kind: 'sample', reportKey }, review: { status: 'pending' }, locator: { page: n },
  };
  p.reports ??= {};
  p.reports['r-' + n] = {
    reportKey, testMarket: 'CN', sampleModelYear: 2025, sampleTrim: '样车' + n,
    comparedTo: { versionId: 'v-1', scope: { kind: 'all' } }, relation: 'unknown',
    comparedFields: [], sourceIds: [sid],
  };
  return reportKey;
}

function setup() {
  const car = profiled(cars[0]);
  const p = car.safetyProfile;
  const src = p.sources['s-a'];
  const claim = p.claims['c-a'];
  const version = p.versions['v-1'];
  car.hardware.airbags.center = true;
  return { car, p, claim, src, version };
}

describe('独立版本和字段证据', () => {
  it('保留原 161 个公开编号，新建档不得替换或重复旧车', () => {
    expect(originalCars).toHaveLength(161);
    const ids = originalCars.map(car => car.id).sort().join('\n');
    expect(createHash('sha256').update(ids).digest('hex'))
      .toBe('cdc0ee2457151ce389e2a9ef81cbdb0f7264b4581972df6292fe4ab7daa06e47');
    expect(new Set(cars.map(car => car.id)).size).toBe(cars.length);
  });

  it('全目录无扩展，标记和目标不变', () => {
    for (const car of cars) {
      expect(resolveFieldEvidence(car, center)).toBeNull();
      expect(effectiveSafetyTags(car)).toEqual(car.safetyTags);
      expect(visibleCounts(car)).toMatchObject({
        baseCount: car.hardware.airbags.baseCount, testedCount: car.hardware.airbags.testedCount,
      });
    }
  });

  it('保留日期和定位。全系已核对也不新增标配标签或提升裸 true', () => {
    const { car, src, claim } = setup();
    expect(resolveFieldEvidence(car, center)).toMatchObject({ state: 'unknown', entries: [{ sources: [src] }] });
    expect(resolveFieldEvidence(car, 'hardware.airbags.knee')).toBeNull();
    claim.review = src.review = checked;
    claim.result = { kind: 'availability', value: 'standard' };
    expect(resolveFieldEvidence(car, center)).toMatchObject({ state: 'standard', entries: [{ claim, sources: [src] }] });
    expect(hardwareEvidence(car, 'center').state).toBe('unknown');
    expect(effectiveSafetyTags(car)).toEqual([]);
    car.safetyTags = ['standard-center-airbag'];
    expect(effectiveSafetyTags(car)).toEqual(car.safetyTags);
    src.kind = 'manual';
    expect(effectiveSafetyTags(car)).toEqual([]);
    expect(hardwareEvidence(car, 'center').state).toBe('unknown');
  });

  it('缺少引用仅降级覆盖目标，未覆盖数量与其他标配维持旧规则', () => {
    const { car } = setup();
    car.hardware.activeSafety.aebStandard = true;
    car.safetyTags = ['standard-center-airbag', 'standard-aeb'];
    car.referenceLinks = [];
    expect(hardwareEvidence(car, 'center').state).toBe('unknown');
    expect(effectiveSafetyTags(car)).toEqual(['standard-aeb']);
    expect(visibleCounts(car).baseCount).toBe(car.hardware.airbags.baseCount);
  });

  it('指定版、选装包、无、短帘与禁用 NA', () => {
    const { car, src, claim } = setup();
    claim.review = src.review = checked;
    car.hardware.airbags.center = false;
    claim.result = { kind: 'availability', value: 'partial', mode: 'option' };
    claim.appliesTo.scope = { kind: 'specific', trimIds: ['t-a'] };
    expect(resolveFieldEvidence(car, center)?.state).toBe('partial');
    claim.appliesTo.scope = { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] };
    claim.result.mode = 'package';
    expect(resolveFieldEvidence(car, center)?.state).toBe('partial');
    claim.appliesTo.scope.trimIds = ['t-a'];
    expect(resolveFieldEvidence(car, center)?.state).toBe('unknown');
    claim.appliesTo.scope = { kind: 'all' };
    claim.result = { kind: 'availability', value: 'absent' };
    expect(resolveFieldEvidence(car, center)?.state).toBe('absent');
    // @ts-expect-error SafetyClaimResult 的 V1 配备声明不接受仅供界面展示的 na
    claim.result = { kind: 'availability', value: 'na' };
    expect(resolveFieldEvidence(car, center)?.entries).toEqual([]);
    claim.result = { kind: 'shape', value: 'short' };
    claim.target = { fieldKey: 'hardware.airbags.curtainType' };
    Object.assign(car.hardware.airbags, { curtainStandard: false, curtainType: 'short' });
    expect(resolveFieldEvidence(car, claim.target.fieldKey)?.state).toBe('short');
    expect(hardwareEvidence(car, 'curtainStandard')).toMatchObject({ scope: 'short' });
  });

  it('旧代断言不继承，禁止跨年款共用来源', () => {
    const { car, src, p, version, claim } = setup();
    p.versions['v-old'] = { ...version, generationId: 'g-old', modelYear: 2024, basisSourceIds: ['s-old'] };
    p.sources['s-old'] = { ...src, subject: { kind: 'sale', versionId: 'v-old', scope: { kind: 'all' } } };
    claim.appliesTo.versionId = 'v-old';
    claim.sourceIds = ['s-old'];
    expect(resolveFieldEvidence(car, center)).toBeNull();
    claim.appliesTo.versionId = 'v-1';
    expect(resolveFieldEvidence(car, center)?.entries).toEqual([]);
  });

  it('非法结构、错市场、未知年款、待核、坏引用、重复及冲突一律降级', () => {
    for (const change of [
      ({ p }: ReturnType<typeof setup>) => Object.assign(p, { schemaVersion: true }),
      ({ p }: ReturnType<typeof setup>) => Object.assign(p.sources, { constructor: p.sources['s-a'] }),
      ({ p }: ReturnType<typeof setup>) => Object.assign(p, { extra: 'x' }),
      ({ version }: ReturnType<typeof setup>) => Object.assign(version, { market: 'EU' }),
      ({ version }: ReturnType<typeof setup>) => { version.modelYear = 'unknown'; },
      ({ src }: ReturnType<typeof setup>) => { src.review = { status: 'pending' }; },
      ({ src }: ReturnType<typeof setup>) => { src.review = { status: 'checked', checkedAt: '2026-02-29' }; },
      ({ src }: ReturnType<typeof setup>) => { src.locator.section = '见手册'; },
      ({ src }: ReturnType<typeof setup>) => { src.locator.excerpt = '标配'; },
      ({ car }: ReturnType<typeof setup>) => { car.referenceLinks = []; },
      ({ p, claim }: ReturnType<typeof setup>) => { p.claims['c-2'] = claim; },
      ({ p, claim }: ReturnType<typeof setup>) => {
        p.claims['c-2'] = { ...claim, result: { kind: 'availability', value: 'unknown' },
          appliesTo: { versionId: 'v-1', scope: { kind: 'specific', trimIds: ['t-a'] } } };
      },
    ]) {
      const row = setup();
      row.car.safetyTags = ['standard-center-airbag'];
      row.src.review = row.claim.review = checked;
      row.claim.result = { kind: 'availability', value: 'standard' };
      change(row);
      expect(resolveFieldEvidence(row.car, center)).toMatchObject({ state: 'unknown', entries: [] });
      expect(effectiveSafetyTags(row.car)).toEqual([]);
    }
  });

  it('入门数量和样车数量单独读取，报告键不随重排或共享而改变', () => {
    const { car, src, claim, p } = setup();
    Object.assign(car.hardware.airbags, { baseCount: 6, testedCount: 7 });
    const first = addReport(car, 42), second = addReport(car, 43);
    car.crashTests.reverse();
    claim.review = src.review = p.sources['s-test-42'].review = checked;
    claim.target = { fieldKey: 'hardware.airbags.baseCount' };
    claim.appliesTo.scope = { kind: 'entry', trimIds: ['t-a'] };
    claim.result = { kind: 'count', value: 'known', count: 6 };
    const field = 'hardware.airbags.testedCount';
    p.claims['c-test'] = {
      target: { fieldKey: field, reportKey: first }, sourceIds: ['s-test-42'], review: checked,
      appliesTo: { versionId: 'v-1', scope: { kind: 'all' } }, result: { kind: 'count', value: 'known', count: 7 },
    };
    expect(resolveFieldEvidence(car, field, first)?.state).toBe('known');
    expect(resolveFieldEvidence(car, field, second)).toBeNull();
    expect(resolveFieldEvidence(car, field)?.state).toBe('unknown');
    expect(visibleCounts(car)).toEqual({ baseCount: 6, testedCount: 0 });
    const twin = structuredClone(car);
    twin.id = 'sister';
    twin.safetyProfile.reports!['r-42'].sampleTrim = '另一对照';
    expect(resolveReportEvidence(car, first)?.sample?.link.sampleTrim).toBe('样车42');
    expect(resolveReportEvidence(twin, first)?.sample?.link.sampleTrim).toBe('另一对照');
    car.crashTests.pop();
    expect(resolveFieldEvidence(car, field, first)?.entries).toEqual([]);
  });

  it('公开文本放行正常空格斜杠并继续拦截真实路径与跨语言边界泄露', () => {
    expect(sharedRules.publicTextForbiddenPattern).not.toContain('\\b');
    expect(sharedRules.publicTextForbiddenPattern).not.toContain('(?<');
    const vectors = JSON.parse(readFileSync('scripts/tests/public_text_vectors.json', 'utf8')) as {
      allowed: string[];
      blocked: string[];
    };
    const { allowed, blocked } = vectors;
    expect(blocked).toEqual(expect.arrayContaining([
      'token信息', 'preview版', 'assetId编号', 'toKen编号', 'aſsetId编号', 'accessToken=DEMO', 'clientSecret=DEMO',
    ]));
    for (const excerpt of allowed) {
      const { car, src } = setup();
      src.locator.excerpt = excerpt;
      expect(resolveFieldEvidence(car, center)).toMatchObject({ state: 'unknown', entries: [{ sources: [src] }] });
    }

    const { car: checkedCar, src: checkedSrc, claim: checkedClaim } = setup();
    checkedClaim.review = checkedSrc.review = checked;
    checkedClaim.result = { kind: 'availability', value: 'standard' };
    checkedSrc.locator.excerpt = '图例 ● 标配 / 选装（本列标配）';
    expect(resolveFieldEvidence(checkedCar, center)?.state).toBe('standard');

    for (const excerpt of blocked) {
      const pendingRow = setup();
      pendingRow.src.locator.excerpt = excerpt;
      expect(resolveFieldEvidence(pendingRow.car, center)).toMatchObject({ state: 'unknown', entries: [] });

      const checkedRow = setup();
      checkedRow.car.safetyTags = ['standard-center-airbag'];
      checkedRow.src.review = checkedRow.claim.review = checked;
      checkedRow.claim.result = { kind: 'availability', value: 'standard' };
      checkedRow.src.locator.excerpt = excerpt;
      expect(resolveFieldEvidence(checkedRow.car, center)).toMatchObject({ state: 'unknown', entries: [] });
      expect(effectiveSafetyTags(checkedRow.car)).toEqual([]);
    }
  });

  it('侧气帘全系标配与短气帘形态解耦：允许 standard+short，禁止短气帘挂贯穿标配标签与矛盾组合', () => {
    // 1) curtainStandard=true + curtainType='short' (no tag) with overlapping (standard, short) claims
    const { car, p, src, claim } = setup();
    claim.review = src.review = checked;
    claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
    claim.result = { kind: 'availability', value: 'standard' };
    Object.assign(car.hardware.airbags, { curtainStandard: true, curtainType: 'short' });
    p.claims['c-shape'] = {
      target: { fieldKey: 'hardware.airbags.curtainType' },
      appliesTo: { versionId: 'v-1', scope: { kind: 'all' } },
      sourceIds: ['s-a'],
      review: checked,
      result: { kind: 'shape', value: 'short' },
    };
    expect(resolveFieldEvidence(car, 'hardware.airbags.curtainStandard')?.state).toBe('standard');
    expect(resolveFieldEvidence(car, 'hardware.airbags.curtainType')?.state).toBe('short');
    expect(hardwareEvidence(car, 'curtainStandard')).toEqual({
      state: 'present',
      scope: 'short',
      reason: '全系标配 · 短气帘（非完整贯穿）',
    });

    // Adding standard-curtain-airbag tag to short curtain triggers conflict & strips tag
    car.safetyTags = ['standard-curtain-airbag'];
    expect(resolveFieldEvidence(car, 'hardware.airbags.curtainType')?.state).toBe('unknown');
    expect(effectiveSafetyTags(car)).toEqual([]);

    // 2) curtainStandard=standard allows legacy curtainType in (undefined, 'full', 'short', 'unknown'), rejects 'none'/'high-trim-only'
    for (const shape of [undefined, 'full', 'short', 'unknown'] as const) {
      const row = setup();
      row.claim.review = row.src.review = checked;
      row.claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
      row.claim.result = { kind: 'availability', value: 'standard' };
      row.car.hardware.airbags.curtainStandard = true;
      row.car.hardware.airbags.curtainType = shape;
      expect(resolveFieldEvidence(row.car, 'hardware.airbags.curtainStandard')?.state).toBe('standard');
    }
    for (const badShape of ['none', 'high-trim-only'] as const) {
      const row = setup();
      row.claim.review = row.src.review = checked;
      row.claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
      row.claim.result = { kind: 'availability', value: 'standard' };
      row.car.hardware.airbags.curtainStandard = true;
      row.car.hardware.airbags.curtainType = badShape;
      expect(resolveFieldEvidence(row.car, 'hardware.airbags.curtainStandard')).toMatchObject({
        state: 'unknown',
        entries: [],
      });
    }

    // 3) Overlapping (partial, full) and (absent, short) claims are rejected
    const badOverlap = setup();
    badOverlap.claim.review = badOverlap.src.review = checked;
    badOverlap.claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
    badOverlap.claim.result = { kind: 'availability', value: 'partial', mode: 'high_trim' };
    badOverlap.claim.appliesTo.scope = { kind: 'mid_high', trimIds: ['t-b'] };
    badOverlap.car.hardware.airbags.curtainStandard = false;
    badOverlap.car.hardware.airbags.curtainType = 'short';
    badOverlap.p.claims['c-shape'] = {
      target: { fieldKey: 'hardware.airbags.curtainType' },
      appliesTo: { versionId: 'v-1', scope: { kind: 'all' } },
      sourceIds: ['s-a'],
      review: checked,
      result: { kind: 'shape', value: 'full' },
    };
    expect(resolveFieldEvidence(badOverlap.car, 'hardware.airbags.curtainStandard')).toMatchObject({
      state: 'unknown',
      entries: [],
    });
  });

  it('P1-03: Stage 05 已核验短气帘统一摘要展示与零筛选缺口，并严格区分非当前版本与仅局部版本边界', () => {
    // 1) Valid Stage 05 (standard, short) with legacy curtainType omitted / 'unknown' / 'short':
    //    summary badge is ALWAYS short (never green full standard), filter gaps = 0, original evidence intact
    for (const legacyShape of [undefined, 'unknown', 'short'] as const) {
      const { car, p, src, claim } = setup();
      claim.review = src.review = checked;
      claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
      claim.result = { kind: 'availability', value: 'standard' };
      car.hardware.airbags.curtainStandard = true;
      if (legacyShape === undefined) delete car.hardware.airbags.curtainType;
      else car.hardware.airbags.curtainType = legacyShape;
      p.claims['c-shape'] = {
        target: { fieldKey: 'hardware.airbags.curtainType' },
        appliesTo: { versionId: 'v-1', scope: { kind: 'all' } },
        sourceIds: ['s-a'],
        review: checked,
        result: { kind: 'shape', value: 'short' },
      };

      expect(hardwareEvidence(car, 'curtainStandard')).toEqual({
        state: 'present',
        scope: 'short',
        reason: '全系标配 · 短气帘（非完整贯穿）',
      });
      expect(
        filterAndSortCars([car], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] }),
      ).toEqual([]);
      expect(
        getFilterGaps([car], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] }),
      ).toEqual([]);
      expect(resolveFieldEvidence(car, 'hardware.airbags.curtainType')).toMatchObject({
        state: 'short',
        entries: [{ claim: p.claims['c-shape'], sources: [src] }],
      });
      expect(resolveFieldEvidence(car, 'hardware.airbags.curtainStandard')).toMatchObject({
        state: 'standard',
        entries: [{ claim, sources: [src] }],
      });
    }

    // 2) Non-current version (v-old) short curtain claim does NOT override current version (v-1) full standard curtain
    {
      const { car, p, src, version, claim } = setup();
      car.verificationStatus = 'community-verified';
      car.dataSourceType = 'official-tested';
      car.hardware.airbags.curtainStandard = true;
      car.hardware.airbags.curtainType = 'full';
      car.safetyTags = ['standard-curtain-airbag'];
      claim.review = src.review = checked;
      claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
      claim.result = { kind: 'availability', value: 'standard' };
      p.versions['v-old'] = { ...structuredClone(version), generationId: 'g-old', modelYear: 2024, basisSourceIds: ['s-old'] };
      p.sources['s-old'] = { ...structuredClone(src), subject: { kind: 'sale', versionId: 'v-old', scope: { kind: 'all' } }, review: checked };
      p.claims['c-old-short'] = {
        target: { fieldKey: 'hardware.airbags.curtainType' },
        appliesTo: { versionId: 'v-old', scope: { kind: 'all' } },
        sourceIds: ['s-old'],
        review: checked,
        result: { kind: 'shape', value: 'short' },
      };

      expect(resolveFieldEvidence(car, 'hardware.airbags.curtainType')).toBeNull();
      expect(hardwareEvidence(car, 'curtainStandard')).toMatchObject({ state: 'present', scope: 'standard' });
      expect(effectiveSafetyTags(car)).toEqual(['standard-curtain-airbag']);
      expect(
        filterAndSortCars([car], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] }),
      ).toHaveLength(1);
    }

    // 3) Local trim-only short claim (scope: specific t-a) when availability is standard(all) does NOT mislabel whole car as short
    {
      const { car, p, src, claim } = setup();
      claim.review = src.review = checked;
      claim.target = { fieldKey: 'hardware.airbags.curtainStandard' };
      claim.result = { kind: 'availability', value: 'standard' };
      car.hardware.airbags.curtainStandard = true;
      delete car.hardware.airbags.curtainType;
      p.claims['c-local-short'] = {
        target: { fieldKey: 'hardware.airbags.curtainType' },
        appliesTo: { versionId: 'v-1', scope: { kind: 'specific', trimIds: ['t-a'] } },
        sourceIds: ['s-a'],
        review: checked,
        result: { kind: 'shape', value: 'short' },
      };

      expect(hardwareEvidence(car, 'curtainStandard')).toEqual({
        state: 'unknown',
        reason: '具体配置范围见字段证据',
      });
    }
  });
});
