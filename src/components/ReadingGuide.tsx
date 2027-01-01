import { CardNote } from './CardNote';
import { ExternalLinkIcon, InfoIcon } from './Icons';
import { SUBMISSION_FORM_URL } from '../config/links';
import { GradeBadge } from './GradeBadge';

export const CORE_SCOPE = '中保研核心三项指车内乘员、车外行人和辅助安全。低速耐撞与维修单独评级。';
export const PARITY_SCOPE = '配置一致仅限档案原注中列明的项目和版本。其他年款、座位和选装件仍需核对。';

const terms = [
  ['低速耐撞与维修', '看低速碰撞时车辆的受损和维修表现。想了解车内人员受到的保护，请看「车内乘员」。'],
  ['中保研核心三项', '车内乘员、车外行人、辅助安全。三项均为 G 或 G+，低速耐撞与维修仍可能是 M 或 P。'],
  ['预紧限力安全带', '预紧会迅速收紧松弛的安全带。限力会在受力较大时放出少量织带，减轻胸部负荷。'],
  ['双预紧', '同一座位的安全带有两处预紧机构。前后排、外侧和中间座位要分别核对。'],
  ['DLT 动态锁舌', '碰撞时，锁舌可限制织带从肩部向腰部滑动。是否配备要核对具体座位。'],
  ['侧气帘与中置气囊', '侧气帘沿侧窗展开，覆盖长度因版本而异。前排中置气囊在两座之间展开，帮助减少乘员相撞。'],
  ['AEB 自动紧急制动', '在系统识别到碰撞风险并满足触发条件时，车辆可自动刹车或增加制动力。'],
  ['配置一致（限原注）', PARITY_SCOPE],
] as const;

export function GradeKey() {
  return <div>
    <h3 className="font-semibold text-[var(--text-primary)]">中保研 C-IASI 分项评级</h3>
    <div className="mt-2 flex flex-wrap gap-1.5">
      {(['G+', 'G', 'A', 'M', 'P', 'N/A'] as const).map(grade =>
        <GradeBadge key={grade} grade={grade} size="sm" showLabel />)}
    </div>
  </div>;
}

export function SafetyTerms() {
  return <div className="grid gap-3 text-left text-sm leading-relaxed">
    {terms.map(([term, meaning]) => <div key={term}>
      <h4 className="font-semibold text-[var(--text-primary)]">{term}</h4>
      <p className="text-[var(--text-secondary)]">{meaning}</p>
    </div>)}
  </div>;
}

export function ReadingGuide() {
  return <CardNote title="碰撞与安全配置术语" defer label={<><InfoIcon />术语说明</>}>
    <GradeKey />
    <SafetyTerms />
  </CardNote>;
}

export function VerificationStandards() {
  return <div className="grid gap-3 text-left text-sm leading-relaxed text-[var(--text-secondary)]">
    <p>车安图鉴由维护者和车友共同整理，方便你在买车前核对碰撞报告和具体版本的安全配置。</p>
    <section>
      <h4>「资料已核验」查了什么？</h4>
      <p>维护者人工核对国内年款、具体配置和基础安全硬件，包括最低配气囊数量、前后排安全带，并查验参考资料或本车照片。核验月份见「资料已核验」标记。</p>
      <p className="mt-1">同一车系的其他年款、选装件或座位可能不同。仍标「待核实」的项目，不能据此判断有无。</p>
    </section>
    <section>
      <h4>为什么有碰撞报告还会「待核验」？</h4>
      <p>报告记录了受测车辆的表现。要确认你买的版本是否配备相同的气囊、气帘和辅助驾驶功能，还需核对配置表。海外成绩也有市场和版本限制。</p>
    </section>
    <section>
      <h4>资料从哪里来？</h4>
      <p>我们整理测试机构的报告、官方配置表和车友提供的实拍或拆车资料。可在车型详情中核对原报告、图片来源和贡献者署名。AI 生成的车图只作示意。</p>
    </section>
    <section>
      <h4>发现出入，怎么补充？</h4>
      <p>请写明车型、年款、配置和具体项目，附上原始出处。投稿可选公开署名或匿名，资料采纳后仍需单独核验车型。</p>
      <a href={SUBMISSION_FORM_URL} target="_blank" rel="noopener noreferrer"
        className="inline-flex min-h-11 items-center gap-1 font-semibold text-[var(--accent)] hover:underline">
        提交资料或纠错<ExternalLinkIcon className="h-4 w-4" />
      </a>
    </section>
  </div>;
}

export function VerificationGuide({ footer = false }: { footer?: boolean }) {
  const title = '关于图鉴与核验标准';
  return <CardNote title={title} defer
    className="inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap text-xs font-semibold text-[var(--accent)] hover:underline"
    label={footer ? title : <><InfoIcon className="h-3.5 w-3.5 max-[370px]:hidden" />核验说明</>}>
    <VerificationStandards />
  </CardNote>;
}
