-- Preserve each legacy version row and its id. Old rows cannot be safely grouped by title.
ALTER TABLE novel_chapters ADD COLUMN chapter_id UUID;
UPDATE novel_chapters SET chapter_id = id;
ALTER TABLE novel_chapters ALTER COLUMN chapter_id SET NOT NULL;
CREATE UNIQUE INDEX m2_chapter_version_idx ON novel_chapters(novel_id, chapter_id, version);
-- Existing bible versions may contain duplicates, so serialization is enforced for new writes by parent row locking.
