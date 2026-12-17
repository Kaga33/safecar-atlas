import { describe, expect, it } from 'vitest';
import type { Proposal, ReportTarget } from '../api';
import { versionPreview } from '../versionPreview';

const original: ReportTarget = {
  versionId: 'v1', market: 'CN', power: 'HEV', modelYear: 2024, generation: 1, trim: '基础',
};
const form: Proposal = {
  kind: 'correction', seriesId: 's1', seriesName: '示例', versionId: 'v1', power: 'HEV',
  modelYear: 2024, generation: 1, trim: '基础', sourceUrl: 'https://example.com/car', note: '第 1 页',
};

describe('版本申请预览', () => {
  it('来源纠错只对照同一有效版本，未变更或覆盖已知项时阻止保存', () => {
    const source = 'https://example.com/previous';
    expect(versionPreview(form, original, source)).toMatchObject({
      count: 0, previousSource: source, sourceChanged: true, missing: {},
    });
    for (const suffix of ['?', '#'])
      expect(versionPreview({ ...form, sourceUrl: form.sourceUrl + suffix }, original, source).missing.evidence).toContain('详情页');
    expect(versionPreview(form, original, form.sourceUrl).missing.evidence).toContain('未变更');
    expect(versionPreview({ ...form, power: 'BEV' }, original, source).missing.identity).toContain('不能替换');
    expect(versionPreview(form, { ...original, trim: null }, form.sourceUrl).issue).toBeFalsy();
    expect(versionPreview(form, { ...original, versionId: 'v2' }, source).previousSource).toBeUndefined();
  });

  it('新增类型要求填明对应维度，完整组合允许复用已有维度', () => {
    const add = { ...form, kind: 'year' as const, versionId: null };
    expect(versionPreview(add).issue).toBeFalsy();
    expect(versionPreview({ ...add, modelYear: 'unknown' }).missing.identity).toContain('年款');
    expect(versionPreview({ ...add, kind: 'trim', trim: null }).missing.identity).toContain('配置');
  });

  it('按基线域名和原始链接提示来源问题，不自动改写链接', () => {
    const hosts = ['www.miit.gov.cn'];
    const check = (sourceUrl: string) => versionPreview({ ...form, sourceUrl }, original, undefined, hosts);
    expect(check('https://www.miit.gov.cn/car').issue).toBeFalsy();
    for (const url of ['https://WWW.MIIT.GOV.CN/car', 'https://www.miit.gov.cn:443/car',
      'https://example.com/car', 'https://www.miit.gov.cn/', 'https://www.miit.gov.cn/%2E%2E/car',
      'https://www.miit.gov.cn/%', 'https://www.miit.gov.cn/car?key=1']) {
      const result = check(url);
      expect(result.sourceIssue).toBeTruthy();
      expect(result.issue).toBe(result.sourceIssue);
    }
  });

  it('首次登记只统计填写的版本字段，未知不作原值', () => {
    const view = versionPreview({ ...form, kind: 'initial', versionId: null, generation: 'unknown', trim: '  ' });
    expect(view.count).toBe(2);
    expect(view.rows.every(row => row.before === undefined)).toBe(true);
    expect(view.missing).toEqual({});
  });

  it('逐项对照登记版本，恢复和首尾空白不产生假变化', () => {
    const view = versionPreview({ ...form, power: 'unknown', generation: 2, trim: null }, original);
    expect(view.count).toBe(3);
    expect(view.rows.map(r => [r.before, r.after])).toEqual([
      ['油混 HEV', '待核实'], ['2024款', '2024款'], ['第1代', '第2代'], ['基础', '待核实'],
    ]);
    expect(versionPreview({ ...form, trim: ' 基础 ' }, original).count).toBe(0);
  });

  it('不把其他版本、原车、跨基线或已结案后的当前值当作原值', () => {
    for (const view of [versionPreview(form), versionPreview({ ...form, kind: 'recheck' }, original),
      versionPreview(form, { ...original, versionId: 'v2' }), versionPreview(form, { ...original, market: 'unknown' })]) {
      expect(view.comparing).toBe(false);
      expect(view.rows.every(row => row.before === undefined)).toBe(true);
    }
  });

  it('自由文本按原文呈现，来源和说明不计入版本项数', () => {
    const view = versionPreview({ ...form, trim: 'HEV', note: ' ', sourceUrl: '' }, original);
    expect(view.rows[3].after).toBe('HEV');
    expect(view.count).toBe(1);
    expect(view.missing.evidence).toContain('来源链接和依据说明');
  });

  it('缺失车系、纠错对象及证据能回到相应分组', () => {
    expect(versionPreview({ ...form, seriesName: ' ', note: '' }).missing)
      .toEqual({ series: '请填写车系名称', evidence: '请填写依据说明' });
    expect(versionPreview({ ...form, versionId: null, sourceUrl: ' ' }).missing)
      .toEqual({ series: '请选择纠错对象', evidence: '请填写来源链接' });
  });
});
