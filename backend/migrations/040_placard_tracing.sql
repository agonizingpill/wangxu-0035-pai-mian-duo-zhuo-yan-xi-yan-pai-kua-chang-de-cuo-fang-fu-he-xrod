-- 寻牌值班：当班名额、待查项、编号领牌与交班
CREATE TABLE tracing_shifts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event text NOT NULL REFERENCES banquet_events(code),
    label text NOT NULL,
    quota integer NOT NULL CHECK (quota > 0),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'handed_over')),
    opened_by text NOT NULL REFERENCES users(username),
    opened_at timestamptz NOT NULL DEFAULT now(),
    handed_over_at timestamptz,
    UNIQUE(event,label)
);
-- 同一宴席同时只能有一个在值班次
CREATE UNIQUE INDEX one_active_shift_per_event
    ON tracing_shifts(event) WHERE status = 'active';

CREATE TABLE tracing_items (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event text NOT NULL REFERENCES banquet_events(code),
    placard text NOT NULL REFERENCES physical_placards(code),
    origin text NOT NULL CHECK (origin IN ('new_suspect', 'carryover')),
    suspicion_score numeric(6,4) NOT NULL CHECK (suspicion_score BETWEEN 0 AND 1),
    suspicion_level text NOT NULL CHECK (suspicion_level IN ('high', 'medium', 'low')),
    expected_hall text NOT NULL REFERENCES dining_halls(code),
    observed_hall text,
    observed_wrong_hall boolean NOT NULL DEFAULT false,
    top_suggestion text,
    candidate_halls jsonb NOT NULL,
    model_error text,
    roster_edition integer NOT NULL,
    reason text NOT NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'claimed', 'withdrawn')),
    reported_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    withdrawn_at timestamptz,
    withdrawn_reason text,
    withdrawn_sighting bigint REFERENCES placard_sightings(id)
);
-- 同一块牌同时只保留一个未撤下的待查项（含已领待查）
CREATE UNIQUE INDEX one_open_item_per_placard
    ON tracing_items(placard) WHERE status IN ('queued', 'claimed');
CREATE INDEX tracing_queue ON tracing_items(event,status,created_at,id);

CREATE TABLE tracing_claims (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shift_id bigint NOT NULL REFERENCES tracing_shifts(id),
    item_id bigint NOT NULL REFERENCES tracing_items(id),
    placard text NOT NULL REFERENCES physical_placards(code),
    lane text NOT NULL CHECK (lane IN ('new_suspect', 'carryover')),
    claim_no integer NOT NULL CHECK (claim_no > 0),
    ticket_ref text NOT NULL UNIQUE,
    reason text NOT NULL,
    claimed_by text NOT NULL REFERENCES users(username),
    claimed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(shift_id,item_id),
    UNIQUE(shift_id,placard),
    UNIQUE(shift_id,claim_no)
);
CREATE INDEX tracing_claims_shift ON tracing_claims(shift_id,claim_no);
