ALTER TABLE h3_reference_confirmations ADD COLUMN reviewer_kind TEXT NOT NULL DEFAULT 'UNKNOWN'
    CHECK (reviewer_kind IN ('UNKNOWN', 'USER', 'AGENT'));
