import { isActiveCar } from '../utils/catalogVisibility';
import { catalog, check, newCarCurtainIssue, teamBase, validatePayload, type Card, type Entry } from './teamContract';
import { isTeamVersion } from './versionPreview';

// Fixed UUID-independent placeholder for exported new_car proposals (internal UUID linkage stays server-side).
export const NEW_CAR_EXPORT_TARGET = 'new-car-proposal';

declare const __TEAM_SOURCE_REF__: string;
export function reviewCommand(kind: Entry['kind'], task: 'fields' | 'gallery') {
  const ref = typeof __TEAM_SOURCE_REF__ === 'string' && __TEAM_SOURCE_REF__;
  if (ref && kind !== 'edit_car') {
    return '本次沿用原协作目录。若主站目录已更新，请保留原申请，逐项核对。';
  }
  const extra = ref ? ' --source-ref ' + ref : kind === 'new_car' ? ' --public-id <公开编号>' : '';
  return task === 'gallery'
    ? '生成仓外清单用 py -3 -B -X utf8 scripts/prepare_team_gallery.py <复核包> <新目录>' + extra
    : '在数据分支预览用 py -3 -B -X utf8 scripts/apply_team_patch.py <仓外文件>' + extra + ' --dry-run';
}

// Shared by the editor's advisory text and the Worker's field check.
// Membership, assignment and conflicts are checked only in teamPeer.ts.
const ordinary = new Set([
  'price.msrpMin', 'price.msrpMax', 'price.note', 'keywords', 'dataSourceNote', 'referenceLinks',
]);
const hardware = new Set([
  'hardware.airbags.baseCount', 'hardware.airbags.testedCount', 'hardware.airbags.curtainStandard',
  'hardware.airbags.knee', 'hardware.airbags.center', 'hardware.airbags.rearSide',
  'hardware.airbags.curtainType', 'hardware.airbags.note',
  'hardware.seatbelts.front.type', 'hardware.seatbelts.rear.type',
  'hardware.bodyStructure.frontBumperMaterial',
  'hardware.activeSafety.aebStandard', 'hardware.activeSafety.l2Standard',
]);
export function isPeerField(key: string, scope: 'ordinary' | 'ordinary_and_hardware') {
  return ordinary.has(key) || (scope === 'ordinary_and_hardware' && hardware.has(key));
}

export function publicationStep(item: Card) {
  if (item.base !== teamBase) return '先核对新版目录';
  if (item.kind === 'new_car') return '新车建档 · 核对变更单';
  const car = catalog.find(c => c.id === item.target);
  if (!car || !isActiveCar(car)) return '保留历史记录';
  if (item.kind === 'report') return '碰撞资料 · 核对变更单';
  if (item.kind === 'version') return '国内版本 · 核对变更单';
  return car.verificationStatus === 'unverified' ? '打开原稿查看发布或复核说明' : '已核验车更正 · 核对变更单';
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
  const issue = transferIssue(item);
  if (issue) return issue;
  const guide = {
    new_car: '请先确认国内在售状态，为新车指定独立公开编号。',
    report: 'reportIndex' in item.payload.fields
      ? '请对照原始报告、送测配置和规程核对更正项。'
      : '这份碰撞线索仅供核对，不会写入报告成绩。',
    version: '国内版本仅供登记和核对，正式签发仍关闭。',
    edit_car: '请先预览差异，再由站长核对原始依据并走独立数据 PR。',
  }[item.kind];
  if (!item.payload.images?.length) return guide;
  return guide + (item.payload.images.some(i => i.usage === 'gallery')
    ? ' 请在「车型资料图」另取资料图复核包，先核图再应用字段。'
    : ' 附图不随变更单导出，仅供核对。');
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
