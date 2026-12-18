import { isActiveCar } from '../utils/catalogVisibility';
import { catalog, check, teamBase, validatePayload, type Entry } from './teamContract';

// Keep the whole decision together. Never carve a seemingly harmless subset out of a safety change.
const ordinary = new Set([
  'price.msrpMin', 'price.msrpMax', 'price.note', 'keywords', 'dataSourceNote', 'referenceLinks',
]);

export function transferIssue(item: Entry): string {
  if (item.status !== 'accepted' || !teamBase || item.base !== teamBase) return '请先核对采纳状态与原目录。';
  if (item.kind === 'new_car') return '新增车型须单独核对在售情况、碰撞报告和公开编号。';
  if (item.kind === 'report') return '请交由碰撞资料维护者核实机构原件和送测版本。';
  if (item.kind === 'version') return '版本申请须单独核对车系与适用范围，不随原车资料交接。';
  const car = catalog.find((row) => row.id === item.target);
  if (!car || !isActiveCar(car)) return '该车已退出公开目录，请保留历史记录。';
  if (car.verificationStatus !== 'unverified') return '已核验车型受保护，请走专项更正流程。';
  if (Object.keys(item.payload.fields).some((key) => !ordinary.has(key)))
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
