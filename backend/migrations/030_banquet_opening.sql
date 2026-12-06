CREATE TABLE hall_sweeps (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event text NOT NULL,
    edition integer NOT NULL,
    hall text NOT NULL REFERENCES dining_halls(code),
    sheet_ref text NOT NULL UNIQUE,
    observation_sha256 text NOT NULL,
    audited_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY(event,edition) REFERENCES roster_editions(event,edition)
);
CREATE INDEX sweep_revision ON hall_sweeps(event,edition,hall,id DESC);
CREATE TABLE banquet_releases (
    event text PRIMARY KEY,
    edition integer NOT NULL,
    release_ref text NOT NULL UNIQUE,
    survey_summary jsonb NOT NULL,
    signed_by text NOT NULL REFERENCES users(username),
    opened_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(event,edition) REFERENCES roster_editions(event,edition)
);
