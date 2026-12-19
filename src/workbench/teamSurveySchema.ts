// Additive migration. No original survey, uploads, identity claims or catalog writes.
export const surveyMigration = `
CREATE TABLE survey_briefs (
  number INTEGER PRIMARY KEY CHECK(number > 0),
  base TEXT NOT NULL,
  brief TEXT NOT NULL CHECK(json_valid(brief))
);
CREATE TABLE survey_readers (
  number INTEGER NOT NULL REFERENCES survey_briefs(number),
  member TEXT NOT NULL REFERENCES members(id),
  generation INTEGER NOT NULL,
  same_source INTEGER NOT NULL DEFAULT 0 CHECK(same_source IN (0,1)),
  PRIMARY KEY(number,member)
);
CREATE TABLE survey_reviews (
  number INTEGER NOT NULL REFERENCES survey_briefs(number),
  rev INTEGER NOT NULL CHECK(rev > 0),
  context TEXT NOT NULL,
  actor TEXT NOT NULL REFERENCES members(id),
  generation INTEGER NOT NULL,
  action TEXT NOT NULL CHECK(action IN ('suggest_yes','suggest_no','approve','reject','reopen')),
  picks TEXT NOT NULL CHECK(json_valid(picks)),
  note TEXT NOT NULL,
  based_on INTEGER NOT NULL,
  operation TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  updated INTEGER NOT NULL,
  PRIMARY KEY(number, rev),
  UNIQUE(actor, operation)
);
`;
