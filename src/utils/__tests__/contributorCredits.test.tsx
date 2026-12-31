import { act } from 'react';
import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { CarDetailDrawer } from '../../components/CarDetailDrawer';
import { ContributorCredits } from '../../components/ContributorCredits';
import { FeedbackContact } from '../../components/FeedbackContact';
import { SUBMISSION_FORM_URL } from '../../config/links';
import type { CarModel } from '../../types/car';
import { clickElement, installFakeDom } from '../../workbench/__tests__/domTestHarness';
import * as urlState from '../urlState';
import { cars } from './catalogCohort';

const sample = cars.find(car => car.id === 'vw-lavida-xr-2023')!;
const drawer = (car: CarModel) => render(
  <CarDetailDrawer car={car} isCompared={false} compareFull={false} onClose={() => {}} onToggleCompare={() => {}} />,
);

describe('按公开资料分项署名', () => {
  it('按项目原文保留多人的署名和日期，同名或匿名互不覆盖，不展示审核身份', () => {
    const records = [
      { name: '作者甲', items: ['安全带配置', '车身结构', '车身结构'], date: '2026-12-03' },
      { name: '@作者乙', items: ['安全带配置'], date: '2026-12-04' },
      { name: '作者甲', items: ['车身结构'], reviewer: '内部审核人' },
      { name: '匿名', items: ['车身结构'] },
      { name: '   ', items: ['车身结构'], nickname: '私有昵称' },
    ];
    const html = render(<ContributorCredits contributors={records} />);
    const items = html.split(/<dt[^>]*>/).slice(1).map(row => row.replace(/<[^>]+>/g, ''));
    expect(items).toEqual([
      '安全带配置作者甲2026-12-03@作者乙2026-12-04',
      '车身结构作者甲2026-12-03作者甲匿名匿名群友',
    ]);
    expect(html).not.toMatch(/内部审核人|私有昵称/);
  });

  it('图片出处、报告机构与署名分开，不因有图片、外链或报告推断贡献人', () => {
    const test = sample.crashTests[0];
    const html = drawer({ ...sample, contributors: [], crashTests: [test, { ...test }] });
    expect(html).not.toContain('contributor-credits');
    expect(html).toContain('碰撞测试机构 · C-IASI</p>');
    sample.evidenceImages!.forEach(({ source }, index) => {
      const thumb = html.split(`data-testid="evidence-thumb-${index}"`)[1].split('</button>')[0];
      expect(thumb).toContain('图片来源 · ' + source);
    });
    const unverified = drawer({
      ...sample, evidenceImages: [], crashTests: [{ ...test, reportUrl: 'https://example.org/report' }],
    });
    expect(unverified).toContain('contributor-credits');
    expect(unverified).not.toMatch(/图片来源 ·|碰撞测试机构 ·/);
  });
});

describe('纠错与版权联系', () => {
  it('页脚与车型详情均直接指向现有问卷，不向链接添加车型或个人信息', () => {
    const footer = render(<FeedbackContact />);
    const detail = drawer(sample);
    expect(footer).toContain('纠错与版权联系');
    expect(footer).not.toContain('correct-car-button');
    expect(detail).toContain('版权联系');
    for (const view of [footer, detail]) {
      expect(view).toContain(`href="${SUBMISSION_FORM_URL}" target="_blank" rel="noopener noreferrer"`);
      expect(view).toContain('公开署名或「匿名」');
    }
  });

  it.each([true, false])('同步打开问卷，按剪贴板结果提示手动操作（复制成功 %s）', async copied => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const open = vi.fn();
    Object.assign(window, { open });
    let finish!: (ok: boolean) => void;
    const copy = vi.spyOn(urlState, 'copyToClipboard').mockReturnValue(new Promise(resolve => { finish = resolve; }));
    try {
      await act(async () => root.render(<FeedbackContact car={sample} />));
      expect(copy).not.toHaveBeenCalled();
      expect(open).not.toHaveBeenCalled();
      const tag = `[车安图鉴纠错] ID: ${sample.id} | ${sample.brand} ${sample.model}`;
      act(() => clickElement(dom.container.querySelector('button')!));
      expect(copy).toHaveBeenCalledWith(tag);
      expect(open).toHaveBeenCalledWith(SUBMISSION_FORM_URL, '_blank', 'noopener,noreferrer');
      await act(async () => finish(copied));
      expect(dom.container.textContent).toContain(copied ? '请粘贴到问卷' : tag);
      expect(open).toHaveBeenCalledTimes(1);
    } finally {
      await act(async () => root.unmount());
      copy.mockRestore();
      dom.cleanup();
    }
  });
});
