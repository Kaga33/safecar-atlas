/** Private D1 only. Each successful draft transition is one immutable revision. */
export const migration = `
CREATE TABLE members (
  id TEXT PRIMARY KEY NOT NULL,
  identity TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL CHECK (role IN ('admin','contributor')),
  active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
  generation INTEGER NOT NULL DEFAULT 1,
  CHECK(role != 'admin' OR active=1)
);
CREATE UNIQUE INDEX one_owner ON members(role) WHERE role='admin';

CREATE TABLE sessions (
  hash TEXT PRIMARY KEY NOT NULL,
  member TEXT NOT NULL REFERENCES members(id),
  generation INTEGER NOT NULL,
  csrf TEXT NOT NULL,
  expires INTEGER NOT NULL
);
CREATE INDEX session_expiry ON sessions(expires);

CREATE TABLE revisions (
  id TEXT NOT NULL,
  rev INTEGER NOT NULL CHECK(rev>0),
  base TEXT NOT NULL,
  target TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('edit_car','new_car','report','version')),
  author TEXT NOT NULL REFERENCES members(id),
  actor TEXT NOT NULL REFERENCES members(id),
  action TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('draft','submitted','reviewing','returned','accepted','rejected','cancelled')),
  payload TEXT NOT NULL CHECK(json_valid(payload)),
  reason TEXT NOT NULL,
  operation TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  updated INTEGER NOT NULL,
  PRIMARY KEY(id,rev),
  UNIQUE(actor,operation)
);
CREATE INDEX latest_changes ON revisions(updated DESC);
`;
