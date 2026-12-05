CREATE TABLE h3_reference_confirmations (
    project_id UUID NOT NULL REFERENCES projects(id),
    asset_id UUID NOT NULL REFERENCES slice_assets(id),
    sha256 TEXT NOT NULL,
    confirmed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, asset_id)
);
