import { act, useState } from 'react';
import { expect, it } from 'vitest';
import { CompareDock } from '../../components/CompareDock';
import catalog from '../../data/cars.json';
import type { CarCatalogData } from '../../types/car';
import { clickElement, installFakeDom } from '../../workbench/__tests__/domTestHarness';

const cars = (catalog as CarCatalogData).cars.slice(0, 3);

function Selection({ compareOpen = false }: { compareOpen?: boolean }) {
  const [selected, select] = useState(cars);
  return <>
    <input id="catalog-search" />
    <CompareDock compareOpen={compareOpen} selectedCars={selected} onRemove={id => select(old => old.filter(c => c.id !== id))}
      onClear={() => select([])} onOpenCompare={() => {}} />
  </>;
}

it('直达或前进进入对比，关闭时仅在焦点丢失后返回对比入口', async () => {
  const { container, document, cleanup } = installFakeDom();
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(container as unknown as HTMLElement);
  const show = (open: boolean) => act(async () => root.render(<Selection compareOpen={open} />));
  try {
    await show(true);
    expect(container.querySelector('aside')).toBeNull();
    document.body.focus();
    await show(false);
    expect(document.activeElement).toBe(container.querySelector('[data-testid="open-compare-modal"]'));
    await show(true);
    const search = container.querySelector('#catalog-search')!;
    search.focus();
    await show(false);
    expect(document.activeElement).toBe(search);
    await show(true);
    search.blur();
    await show(false);
    expect(document.activeElement).toBe(container.querySelector('[data-testid="open-compare-modal"]'));
  } finally {
    await act(async () => root.unmount());
    cleanup();
  }
});

it.each([false, true])('移除后聚焦相邻车型，底栏消失时键盘回到搜索（清空 %s）', async clear => {
  const { container, document, cleanup } = installFakeDom();
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(container as unknown as HTMLElement);
  try {
    await act(async () => root.render(<Selection />));
    const buttons = () => container.querySelectorAll('button');
    const remove = (i: number) => act(async () => {
      buttons()[i].focus();
      clickElement(buttons()[i]);
    });
    await remove(1);
    expect(document.activeElement?.getAttribute('aria-label')).toBe('从对比中移除 ' + cars[2].model);
    await remove(1);
    expect(document.activeElement?.getAttribute('aria-label')).toBe('从对比中移除 ' + cars[0].model);
    expect(buttons().at(-1)?.disabled).toBe(true);
    await remove(clear ? 1 : 0);
    expect(buttons()).toHaveLength(0);
    expect(document.activeElement).toBe(container.querySelector('#catalog-search'));
  } finally {
    await act(async () => root.unmount());
    cleanup();
  }
});
