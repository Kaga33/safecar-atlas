import { useState } from 'react';
import { SUBMISSION_FORM_URL } from '../config/links';
import type { CarModel } from '../types/car';
import { copyToClipboard } from '../utils/urlState';
import { ExternalLinkIcon, PlusSquareIcon } from './Icons';
import { VerificationGuide } from './ReadingGuide';

type CarIdentity = Pick<CarModel, 'id' | 'brand' | 'model'>;

export function FeedbackContact({ car }: { car?: CarIdentity }) {
  const [copied, setCopied] = useState<boolean>();
  const tag = car && `[车安图鉴纠错] ID: ${car.id} | ${car.brand} ${car.model}`;

  function correct() {
    if (!tag) return;
    // Keep both calls inside the original tap, including on iOS.
    const copy = copyToClipboard(tag);
    window.open(SUBMISSION_FORM_URL, '_blank', 'noopener,noreferrer');
    void copy.then(setCopied);
  }

  return (
    <div className="text-xs leading-relaxed text-[var(--text-secondary)]">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {!car && <VerificationGuide footer />}
        {car && (
          <button
            type="button"
            data-testid="correct-car-button"
            onClick={correct}
            className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--accent)] bg-[var(--accent-soft)] px-2.5 font-semibold text-[var(--accent)] transition-colors hover:bg-[#BFDBFE]"
          >
            <PlusSquareIcon className="h-3.5 w-3.5" />
            本车纠错 / 补录
          </button>
        )}
        <a
          href={SUBMISSION_FORM_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center gap-1.5 font-semibold text-[var(--accent)] underline-offset-4 hover:underline"
        >
          {car ? '版权联系' : '纠错与版权联系'}
          <ExternalLinkIcon className="h-3.5 w-3.5" />
        </a>
      </div>
      {tag && copied !== undefined && (
        <p role="status" className="my-2 select-text rounded-[2px] bg-[var(--bg-canvas)] p-2 [overflow-wrap:anywhere]">
          {copied ? '已复制本车信息，请粘贴到问卷。' : <>未能自动复制，请手动复制下方信息。<br />{tag}</>}
        </p>
      )}
      <p className={car ? 'mt-2' : undefined}>
        {car ? '纠错时会复制车型信息，请粘贴到腾讯问卷。版权联系也使用同一问卷。' : '请在腾讯问卷中写明车型和资料位置。'}
        申请更正署名或移除图片时请附原始出处。投稿可在昵称栏填写公开署名或「匿名」。
      </p>
    </div>
  );
}
