// One private exchange per question. No changes to the accepted revision or its receipt.
export const confirmationMigration = `
CREATE TABLE team_confirmations (
  id TEXT NOT NULL PRIMARY KEY,
  draft TEXT NOT NULL,
  rev INTEGER NOT NULL CHECK(rev>0),
  recipient TEXT NOT NULL REFERENCES members(id),
  generation INTEGER NOT NULL CHECK(generation>0),
  origin TEXT NOT NULL CHECK(origin IN ('owner','ai','rule')),
  topic TEXT NOT NULL,
  question TEXT NOT NULL CHECK(length(question) BETWEEN 1 AND 600),
  evidence TEXT NOT NULL CHECK(length(evidence)<=360),
  asked INTEGER NOT NULL,
  deferred INTEGER CHECK(deferred>=asked),
  answer TEXT CHECK(answer IN ('keep','add','revise','comment')),
  note TEXT NOT NULL DEFAULT '' CHECK(length(note)<=800),
  answered INTEGER CHECK(answered>=coalesce(deferred,asked)),
  sha TEXT,
  photo TEXT,
  decision TEXT CHECK(decision IN ('retain','review','corrected')),
  closed INTEGER CHECK(closed>=answered),
  FOREIGN KEY(draft,rev) REFERENCES revisions(id,rev),
  UNIQUE(draft,rev,topic,evidence),
  CHECK((answer IS NULL)=(answered IS NULL)),
  CHECK(answer IS NOT NULL OR (note='' AND photo IS NULL)),
  CHECK((sha IS NULL AND photo IS NULL) OR (answer='add' AND sha IS NOT NULL AND length(sha)=64
    AND photo IS NOT NULL AND length(photo) BETWEEN 4 AND 491520)),
  CHECK((decision IS NULL)=(closed IS NULL)),
  CHECK(decision IS NULL OR answer IS NOT NULL),
  CHECK(answer IS NOT 'keep' OR decision IS 'retain')
);
CREATE INDEX confirmation_inbox ON team_confirmations(recipient,generation,answered,asked);
`;
