CREATE TABLE roster_editions (
    event text NOT NULL REFERENCES banquet_events(code),
    edition integer NOT NULL CHECK (edition > 0),
    source_ref text NOT NULL UNIQUE,
    recorded_by text NOT NULL REFERENCES users(username),
    PRIMARY KEY(event,edition)
);
CREATE TABLE guest_places (
    event text NOT NULL,
    edition integer NOT NULL,
    guest_code text NOT NULL,
    placard_text text NOT NULL,
    hall text NOT NULL,
    seat text NOT NULL,
    PRIMARY KEY(event,edition,guest_code),
    UNIQUE(event,edition,hall,seat),
    FOREIGN KEY(event,edition) REFERENCES roster_editions(event,edition),
    FOREIGN KEY(hall,seat) REFERENCES seat_spots(hall,seat)
);
CREATE TABLE physical_placards (
    code text PRIMARY KEY,
    event text NOT NULL REFERENCES banquet_events(code),
    guest_code text NOT NULL,
    UNIQUE(event,guest_code)
);
CREATE TABLE placard_sightings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    placard text NOT NULL REFERENCES physical_placards(code),
    witness_ref text NOT NULL UNIQUE,
    observed_hall text,
    observed_seat text,
    seen_by text NOT NULL REFERENCES users(username),
    CHECK ((observed_hall IS NULL) = (observed_seat IS NULL)),
    FOREIGN KEY(observed_hall,observed_seat) REFERENCES seat_spots(hall,seat)
);
CREATE INDEX placard_history ON placard_sightings(placard,id DESC);
