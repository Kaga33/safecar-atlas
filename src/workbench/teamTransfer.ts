import { isActiveCar } from '../utils/catalogVisibility';
import { catalog, check, teamBase, validatePayload, type Card, type Entry } from './teamContract';
import { isTeamVersion } from './versionPreview';

// Keep the whole decision together. Never carve a seemingly harmless subset out of a safety change.
const ordinary = new Set([
  'price.msrpMin', 'price.msrpMax', 'price.note', 'keywords', 'dataSourceNote', 'referenceLinks',
]);
export function isOrdinaryField(key: string) {
  return ordinary.has(key);
}

export function publicationStep(item: Card) {
  if (item.base !== teamBase) return '先核对新版目录';
  if (item.kind === 'new_car') return '新车建档复核';
  if (item.kind === 'report') return '交碰撞资料维护者';
  const car = catalog.find(c => c.id === item.target);
  if (!car || !isActiveCar(car)) return '保留历史记录';
  if (item.kind === 'version') return '本机版本登记';
  return car.verificationStatus === 'unverified' ? '查看复核方式' : '已核验车专项更正';
}

export function publicationGuide(item: Entry) {
  if (item.base !== teamBase) return '先与新目录逐项比对，旧申请不能直接发布。';
  if (item.kind === 'new_car')
    return '核对国内在售版本、同名旧车与报告归属。补齐建档资料后，单独审查数据变更，再由站长安排上线。';
  if (item.kind === 'report') return '请核对原报告、年款和适用范围，按专项流程处理，不能由线索直接生成成绩。';
  if (!catalog.some(c => c.id === item.target && isActiveCar(c))) return '已退出公开目录，保留原申请供查阅。';
  if (item.payload.images?.length) return item.kind==='version'
    ? '本单含版本核对图，无法直接下载普通复核单。请保留原单，逐项核对版本、图证和依据后人工登记。'
    : item.payload.images.some(i=>i.usage==='gallery')
      ? '在本页「车型资料图」下载资料图复核包。请连同原申请核对版本、来源和公开授权，受保护字段须另行审批。'
      : '在本页核对图片和原申请，按实际变更另行审查。仅供核对的图片不会随资料下载。';
  if (item.kind === 'version') return '载入本机工作台「团队复核单」，补充依据后独立复核。登记仅在本机生效。';
  if (transferIssue(item))
    return '保留整单，核对同车问卷和国内配置依据。受保护字段须另行审批，重复采纳不会开放下载。';
  return '在本机工作台「团队复核单」载入草稿，补充依据并送审。独立复核后另行审查数据变更，由站长安排上线。';
}

export function transferIssue(item: Entry): string {
  if (item.status !== 'accepted' || !teamBase || item.base !== teamBase) return '请先核对采纳状态与原目录。';
  if (item.kind === 'new_car') return '新增车型须单独核对在售情况、碰撞报告和公开编号。';
  if (item.kind === 'report') return '请交由碰撞资料维护者核实机构原件和送测版本。';
  if (item.payload.images?.length) return '含图片的申请需保留整单核对。仅供核对的图片不能进入公开图集。';
  const car = catalog.find((row) => row.id === item.target);
  if (!car || !isActiveCar(car)) return '该车已退出公开目录，请保留历史记录。';
  if (item.kind === 'version')
    return isTeamVersion(item.payload.fields) ? '' : '请核对国内版本的四项资料与公开来源。';
  if (item.kind !== 'edit_car') return '该申请不支持交接。';
  if (car.verificationStatus !== 'unverified') return '已核验车型受保护，请走专项更正流程。';
  if (!Object.keys(item.payload.fields).every(isOrdinaryField))
    return '含安全配置或购车建议，需要专项复核。请保留整份申请，勿拆分交接。';
  return '';
}

export function transferContents(item: Entry): string {
  const issue = transferIssue(item);
  check(!issue, issue, 409);
  const { fields } = validatePayload(item.kind, item.target, item.payload, true);
  check(JSON.stringify(fields) === JSON.stringify(item.payload.fields), '变更内容已不一致，请刷新核对', 409);
  // No revision/user identifiers, attribution, title, basis, decision, or unedited car snapshot.
  return JSON.stringify({
    schema: 'SafeCarTeamReviewV1',
    catalogSha256: teamBase,
    kind: item.kind,
    target: item.target,
    fields,
  });
}
