import { isActiveCar } from '../utils/catalogVisibility';
import type { Env, Session } from './teamAuth';
import { catalog, isId, only, teamBase, validatePayload, type Entry } from './teamContract';
import { relationTo, validateBrief } from './teamSurvey';
import { isOrdinaryField } from './teamTransfer';

// New form fields need a separate decision. This list has no effect on downloads.
const hardware = new Set([
  'hardware.airbags.baseCount', 'hardware.airbags.testedCount', 'hardware.airbags.curtainStandard',
  'hardware.airbags.knee', 'hardware.airbags.center', 'hardware.airbags.rearSide',
  'hardware.airbags.curtainType', 'hardware.airbags.note',
  'hardware.seatbelts.front.type', 'hardware.seatbelts.rear.type',
  'hardware.bodyStructure.frontBumperMaterial',
  'hardware.activeSafety.aebStandard', 'hardware.activeSafety.l2Standard',
]);

function reviewScope(raw: string, user: Pick<Session, 'id' | 'generation'>) {
  const config: unknown = JSON.parse(raw);
  only(config, ['enabled', 'reviewers']);
  if (config.enabled !== true || !Array.isArray(config.reviewers) || config.reviewers.length > 4) return;
  const seen = new Set<string>();
  let granted: 'ordinary' | 'ordinary_and_hardware' | undefined;
  for (const row of config.reviewers) {
    only(row, ['id', 'generation', 'scope']);
    const { id, generation, scope = 'ordinary' } = row;
    if (!isId(id) || seen.has(id) || !Number.isSafeInteger(generation) || Number(generation) < 1 ||
      (scope !== 'ordinary' && scope !== 'ordinary_and_hardware')) return;
    seen.add(id);
    if (user.id === id && user.generation === generation) granted = scope;
  }
  return granted;
}

// Keep the previous assignment locked unless it has become ineligible.
// A replacement reviewer must open a new round before making any decision.
const current = `FROM revisions r
  JOIN members a ON a.id=r.author AND a.active=1
  JOIN members m ON m.id=? AND m.role='contributor' AND m.active=1 AND m.generation=?
  JOIN sessions s ON s.member=m.id AND s.hash=? AND s.generation=m.generation AND s.expires>unixepoch()
  JOIN members p ON p.id=r.actor
  WHERE r.id=? AND r.rev=? AND r.base=? AND r.kind='edit_car' AND r.target=?
  AND r.author=? AND r.author<>m.id AND r.status=? AND r.payload=?
  AND ((r.status='submitted' AND r.action='submit' AND r.actor=r.author)
    OR (r.status='reviewing' AND r.action IN ('start','takeover') AND r.actor<>r.author
        AND p.role='contributor' AND r.review_generation>0))
  AND NOT EXISTS (SELECT 1 FROM revisions v WHERE v.id=r.id AND v.rev>r.rev)`;

// A source conflict survives account reactivation or a withdrawn suggestion.
// Keep these clues private. Check the same snapshot in the final INSERT.
function sources(alias: 'm' | 'p') {
  return `(SELECT json_group_array(brief) FROM (
    SELECT b.brief FROM survey_briefs b WHERE EXISTS (
      SELECT 1 FROM survey_readers g WHERE g.number=b.number AND g.same_source=1 AND g.member IN (a.id,${alias}.id)
    ) OR EXISTS (
      SELECT 1 FROM survey_reviews v WHERE v.number=b.number AND v.actor=${alias}.id
        AND v.action IN ('suggest_yes','suggest_no')
    ) ORDER BY b.number
  ))`;
}

type Assignment = {
  authorGeneration: number; clues: string;
  id: string; generation: number; active: number; openedAtGeneration: number | null; previousClues: string;
};

export async function peerReviewAccess(env: Env, user: Session, item: Entry) {
  const config = env.TEAM_PEER_REVIEW;
  if (!config || user.role !== 'contributor' || user.active !== 1 ||
    user.id === item.author || item.authorActive !== 1 || !teamBase || item.base !== teamBase ||
    item.kind !== 'edit_car' || (item.status !== 'submitted' && item.status !== 'reviewing') ||
    item.imagesRestricted || item.payload.images !== undefined) return;
  try {
    const car = catalog.find(c => c.id === item.target);
    if (!car || car.verificationStatus !== 'unverified' || !isActiveCar(car)) return;
    // Reviewers must be able to return older text for correction. The worker
    // always applies the current write rules before accepting any proposal.
    const checked = validatePayload(item.kind, item.target, item.payload, true, undefined, 'stored');
    const payload = JSON.stringify(item.payload);
    const eligible = (member: Pick<Session, 'id' | 'generation'>) => {
      const scope = reviewScope(config, member);
      return !!scope && Object.keys(checked.fields).every(
        key => isOrdinaryField(key) || (scope === 'ordinary_and_hardware' && hardware.has(key)));
    };
    if (JSON.stringify(checked) !== payload || !eligible(user)) return;
    const conflict = (raw: string) => {
      const parsed: unknown[] = JSON.parse(raw);
      return parsed.map(source => {
        const brief: unknown = JSON.parse(String(source));
        validateBrief(brief);
        return (!brief.targets.length && !brief.names.length) ||
          !!relationTo(brief, car.id, { brand: car.brand, model: car.model });
      }).some(Boolean);
    };
    const args = [user.id, user.generation, user.hash, item.id, item.rev, item.base, item.target,
      item.author, item.status, payload];
    const row = await env.DB.prepare(`SELECT a.generation AS authorGeneration, ${sources('m')} AS clues,
      p.id,p.generation,p.active,r.review_generation AS openedAtGeneration,
      ${sources('p')} AS previousClues ${current}`).bind(...args).first<Assignment>();
    if (!row || conflict(row.clues)) return;
    const sameRound = row.generation === row.openedAtGeneration;
    const takeover = item.status === 'reviewing' && (row.id !== user.id || !sameRound);
    if (takeover && sameRound && row.active === 1 && eligible(row) && !conflict(row.previousClues)) return;
    return {
      takeover,
      sql: `AND EXISTS (SELECT 1 ${current} AND a.generation=? AND ${sources('m')}=?
        AND p.id=? AND p.generation=? AND p.active=? AND r.review_generation IS ? AND ${sources('p')}=?)`,
      args: [...args, row.authorGeneration, row.clues, row.id, row.generation, row.active,
        row.openedAtGeneration, row.previousClues],
    };
  } catch {
    // A missing migration, malformed settings or an unreadable brief never grants access.
    return;
  }
}
