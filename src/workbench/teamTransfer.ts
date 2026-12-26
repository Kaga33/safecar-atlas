import { isActiveCar } from '../utils/catalogVisibility';
import { catalog, check, newCarCurtainIssue, teamBase, validatePayload, type Card, type Entry } from './teamContract';
import { isTeamVersion } from './versionPreview';

// Fixed UUID-independent placeholder for exported new_car proposals (internal UUID linkage stays server-side).
export const NEW_CAR_EXPORT_TARGET = 'new-car-proposal';

// Preserved for teamPeer.ts contributor peer-review scope checks.
const ordinary = new Set([
  'price.msrpMin', 'price.msrpMax', 'price.note', 'keywords', 'dataSourceNote', 'referenceLinks',
]);
export function isOrdinaryField(key: string) {
  return ordinary.has(key);
}

export function isLegacyLocalTransfer(item: Entry): boolean {
  if (item.status !== 'accepted' || !teamBase || item.base !== teamBase || item.payload.images?.length) return false;
  const car = catalog.find(c => c.id === item.target);
  if (!car || !isActiveCar(car)) return false;
  if (item.kind === 'version') return isTeamVersion(item.payload.fields);
  return item.kind === 'edit_car'
    && car.verificationStatus === 'unverified'
    && Object.keys(item.payload.fields).length > 0
    && Object.keys(item.payload.fields).every(isOrdinaryField);
}

export function publicationStep(item: Card) {
  if (item.base !== teamBase) return '先核对新版目录';
  if (item.kind === 'new_car') return '新车建档 · 核对变更单';
  const car = catalog.find(c => c.id === item.target);
  if (!car || !isActiveCar(car)) return '保留历史记录';
  if (item.kind === 'report') return '碰撞资料 · 核对变更单';
  if (item.kind === 'version') return '国内版本 · 核对变更单';
  return car.verificationStatus === 'unverified' ? '核对变更单' : '已核验车更正 · 核对变更单';
}

function hardwareTransferIssue(item: Entry): string {
  if (item.kind === 'new_car') return newCarCurtainIssue(item.payload.fields);
  // Keep unknowns readable for review. They cannot replace an existing number or boolean.
  if (item.kind === 'edit_car' && Object.entries(item.payload.fields).some(
    ([path, value]) => path.startsWith('hardware.') && value === null,
  )) return '已有车型的硬件未核实值不能直接覆盖正式配置。';
  return '';
}

export function publicationGuide(item: Entry) {
  if (item.base !== teamBase) return '先与新目录逐项比对，旧申请不能直接发布。';
  if (item.kind !== 'new_car' && !catalog.some(c => c.id === item.target && isActiveCar(c))) {
    return '已退出公开目录，保留原申请供查阅。';
  }
  const imageHint = !item.payload.images?.length ? '' : item.kind === 'version'
    ? ' 附图不随变更单导出，请保留原单逐项核对图证。'
    : item.payload.images.some(i => i.usage === 'gallery')
      ? ' 本单另含建议展示图，请在本页「车型资料图」单独下载资料图复核包；变更单仅导出脱敏文本与数值字段。'
      : ' 本单另含仅供核对的图片，图片不会随变更单导出。';
  if (hardwareTransferIssue(item)) return '请保留原单供人工复核，补齐依据后再提交修订。' + imageHint;
  if (item.kind === 'new_car') {
    return '可导出脱敏 JSON 变更单，并在本机数据分支通过 scripts/apply_team_patch.py --public-id <公开编号> 预检落盘；补齐独立公开编号与在售核验后走常规数据 PR。' + imageHint;
  }
  if (item.kind === 'report') {
    return '可导出脱敏 JSON 变更单核对原始报告与修正项；正式变更走数据 PR，并由站长对照 Job Summary 复核放行。' + imageHint;
  }
  if (item.kind === 'version') {
    return '可导出脱敏 JSON 变更单供本机版本登记或留档核对；正式版本快照发布仍按独立流程处理。' + imageHint;
  }
  if (!Object.keys(item.payload.fields).length) {
    return '本单未修改车型字段，请直接在本页「车型资料图」核对图片。' + imageHint;
  }
  const car = catalog.find(c => c.id === item.target);
  const highRisk = car?.verificationStatus !== 'unverified'
    || !Object.keys(item.payload.fields).every(isOrdinaryField);
  if (highRisk) {
    return '可导出脱敏 JSON 变更单，在本机数据分支运行 scripts/apply_team_patch.py 预检落盘；涉及已核验车型或安全配置时，发起 PR 后由站长核对 Job Summary 并加 maintainer-approved-high-risk 标签放行。' + imageHint;
  }
  return '可导出脱敏 JSON 变更单，直接在本机运行 scripts/apply_team_patch.py 落盘并提交数据 PR（过渡期仍兼容本机工作台「团队复核单」导入）。' + imageHint;
}

export function transferIssue(item: Entry): string {
  if (item.status !== 'accepted' || !teamBase || item.base !== teamBase) return '请先核对采纳状态与原目录。';
  if (item.kind === 'new_car') {
    if (!/^car-[a-f0-9]{32}$/.test(item.target)) return '新增车型临时编号异常，请刷新核对。';
    if (!Object.keys(item.payload.fields).length) return '缺少新增车型字段，请刷新核对。';
    return hardwareTransferIssue(item);
  }
  const car = catalog.find((row) => row.id === item.target);
  if (!car || !isActiveCar(car)) return '该车已退出公开目录，请保留历史记录。';
  if (item.kind === 'version') {
    return isTeamVersion(item.payload.fields) ? '' : '请核对国内版本的四项资料与公开来源。';
  }
  if (item.kind === 'edit_car') {
    return Object.keys(item.payload.fields).length
      ? hardwareTransferIssue(item)
      : '本单未修改车型字段，请直接在本页「车型资料图」核对处理。';
  }
  if (item.kind === 'report') {
    return Object.keys(item.payload.fields).length ? '' : '缺少碰撞报告变更内容，请刷新核对。';
  }
  return '该申请不支持导出变更单。';
}

export function transferContents(item: Entry): string {
  const issue = transferIssue(item);
  check(!issue, issue, 409);
  const { fields } = validatePayload(item.kind, item.target, item.payload, true);
  check(JSON.stringify(fields) === JSON.stringify(item.payload.fields), '变更内容已不一致，请刷新核对', 409);
  // Sanitized JSON change order only: zero revision/user identifiers, request UUID, attribution,
  // title, basis, reviewer decision, private images, or unedited car snapshot.
  return JSON.stringify({
    schema: 'SafeCarTeamReviewV1',
    catalogSha256: teamBase,
    kind: item.kind,
    target: item.kind === 'new_car' ? NEW_CAR_EXPORT_TARGET : item.target,
    fields,
  });
}
