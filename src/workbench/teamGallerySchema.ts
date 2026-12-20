// Private D1 storage. File names, paths, original uploads and EXIF are not part of the model.
export const galleryMigration = `
CREATE TABLE team_publications (
  snapshot TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('draft','survey')),
  source TEXT NOT NULL,
  ref TEXT NOT NULL,
  rev INTEGER NOT NULL CHECK(rev>0),
  car_id TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK(outcome IN ('listed','protected','year')),
  PRIMARY KEY(snapshot,kind,source,ref,rev)
);
CREATE TABLE gallery_readers (
  member TEXT PRIMARY KEY NOT NULL REFERENCES members(id),
  generation INTEGER NOT NULL
);
CREATE TABLE gallery_staging (
  actor TEXT NOT NULL REFERENCES members(id),
  generation INTEGER NOT NULL,
  draft TEXT NOT NULL,
  photo TEXT NOT NULL,
  part INTEGER NOT NULL,
  chunk TEXT NOT NULL CHECK(length(chunk) BETWEEN 4 AND 30720),
  updated INTEGER NOT NULL,
  PRIMARY KEY(actor,generation,draft,photo,part)
);
CREATE INDEX gallery_pending ON gallery_staging(updated);
CREATE TABLE gallery_files (
  photo TEXT PRIMARY KEY NOT NULL,
  actor TEXT NOT NULL REFERENCES members(id),
  draft TEXT NOT NULL,
  target TEXT NOT NULL,
  kind TEXT NOT NULL,
  base TEXT NOT NULL,
  sha TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  content TEXT NOT NULL,
  updated INTEGER NOT NULL,
  UNIQUE(actor,draft,sha)
);
CREATE INDEX gallery_by_draft ON gallery_files(draft,actor);
CREATE INDEX gallery_sizes ON gallery_files(bytes);
CREATE TABLE survey_views (
  number INTEGER NOT NULL REFERENCES survey_briefs(number),
  position INTEGER NOT NULL,
  caption TEXT NOT NULL,
  sha TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  preview TEXT NOT NULL,
  PRIMARY KEY(number,position)
);
CREATE TABLE survey_view_parts (
  number INTEGER NOT NULL,
  position INTEGER NOT NULL,
  part INTEGER NOT NULL,
  chunk TEXT NOT NULL,
  PRIMARY KEY(number,position,part),
  FOREIGN KEY(number,position) REFERENCES survey_views(number,position)
);
`;

// Keep old revisions and receipts intact. A null generation is never a peer
// assignment. Neither column confers access without the corresponding switch.
export const reviewMigration = `
ALTER TABLE revisions ADD COLUMN review_generation INTEGER
  CHECK (review_generation IS NULL OR (typeof(review_generation)='integer' AND review_generation>0));
ALTER TABLE team_publications ADD COLUMN details TEXT
  CHECK (details IS NULL OR (json_valid(details) AND length(details) <= 8192));
`;
