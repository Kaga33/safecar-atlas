import { DatabaseSync } from 'node:sqlite';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, it, expect, vi } from 'vitest';
import { getRoundup, summarize, validRoundup } from '../teamRoundup';
import { Counts } from '../teamPublicationDesk';
import { migration } from '../teamSchema';
import { galleryMigration, reviewMigration } from '../teamGallerySchema';
import { teamBase, type Card } from '../teamContract';
import type { Env } from '../teamAuth';

vi.hoisted(() => { vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64)); });

describe('团队工作台的全库汇总', () => {
  it('按每稿的最新修订统计，区分新旧目录、退回、待审和未完成的上传', async () => {
    const db = new DatabaseSync(':memory:');
    try {
      db.exec(migration + galleryMigration + reviewMigration);
      db.exec("INSERT INTO members VALUES ('a','example','合成','admin',1,1)");
      const add = db.prepare(`INSERT INTO revisions
        (id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated)
        VALUES (?,?,?,'example','edit_car','a','a','test',?,'{}','',?,'fp',1)`);
      let n = 0;
      for (const [base, statuses] of [
        [teamBase, [...Array(43).fill('accepted'),'cancelled','rejected','draft','reviewing','reviewing','returned']],
        ['older', ['accepted','draft','returned','submitted','reviewing','cancelled','rejected']],
      ] as const) for (const status of statuses) {
        const id = 'r' + (++n);
        add.run(id,1,base,'submitted',id+'old');
        add.run(id,2,base,status,id+'new');
      }
      db.exec(`INSERT INTO gallery_staging VALUES
        ('a',1,'draft','one',0,'aaaa',1),('a',1,'draft','one',1,'bbbb',2),('a',1,'draft','two',0,'cccc',2)`);
      const env = { DB: { prepare: (sql: string) => ({ bind: (base:string) => ({
        first: async () => db.prepare(sql).get(base),
      }) }) } } as unknown as Env;
      const expected = { drafts:1, returned:1, submitted:0, reviewing:2, historicalOpen:4,
        accepted:43, historicalAccepted:1 };
      const render = async () => renderToStaticMarkup(createElement(Counts, {
        data: await getRoundup(env, true), busy: false, filter: 'all', select: () => {},
      }));
      expect(await getRoundup(env,true)).toEqual({ ...expected, uploads:2, expiredParts:3 });
      expect(await render()).toContain('3 个分段已过期');
      expect(await render()).toContain('暂存已清空');
      db.exec('UPDATE gallery_staging SET updated=unixepoch() WHERE part=1');
      expect(await getRoundup(env,true)).toEqual({ ...expected, uploads:2, expiredParts:2 });
      expect(await render()).toContain('2 个分段已过期');
      expect(db.prepare('SELECT count(*) AS n FROM gallery_staging').get()?.n).toBe(3);
      expect(await getRoundup(env,false)).toEqual(expected);
      db.exec("UPDATE revisions SET status='accepted' WHERE rev=2 AND status='reviewing' AND base<>'older'");
      expect(await getRoundup(env,true)).toMatchObject({ submitted:0, reviewing:0, drafts:1, accepted:45 });
    } finally { db.close(); }
  });

  it('缺失、布尔值、负数和非有限数都不能作为零待审', () => {
    const row = { drafts:0, returned:0, submitted:0, reviewing:0, historicalOpen:0, accepted:0, historicalAccepted:0 };
    expect(validRoundup(row)).toBe(true);
    for (const v of [null, true, false, '0', -1, NaN, Infinity, 1.2, Number.MAX_SAFE_INTEGER + 1]) {
      expect(validRoundup({ ...row, reviewing:v })).toBe(false);
      expect(validRoundup({ ...row, uploads:v })).toBe(false);
      expect(validRoundup({ ...row, uploads:1, expiredParts:v })).toBe(false);
    }
    expect(validRoundup({ ...row, uploads:0, expiredParts:1 })).toBe(false);
    expect(validRoundup({ ...row, expiredParts:1 })).toBe(false);
    expect(validRoundup({ ...row, drafts:undefined })).toBe(false);
  });

  it('批次摘要只携带字段名和独立采纳提示，不传原稿值、作者或附件', () => {
    const item = { status:'accepted', author:'author', title:'标题' } as Card;
    const row = { ...item, draftKeys:'["price.note","keywords"]', independent:1 };
    expect(summarize(row)).toEqual({ keys:['price.note','keywords'], independent:true });
    expect(summarize({ ...row, independent:0 })?.independent).toBe(false);
    expect(summarize({ ...row, status:'draft' })).toBeUndefined();
    for (const draftKeys of ['{}','[null]','["说明内容"]','["__proto__"]','{'])
      expect(summarize({ ...row, draftKeys })).toBeUndefined();
  });
});
