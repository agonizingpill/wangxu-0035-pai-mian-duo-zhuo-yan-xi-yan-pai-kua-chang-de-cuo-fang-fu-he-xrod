CREATE TABLE banquet_events (
    code text PRIMARY KEY,
    host_team text NOT NULL,
    service_on date NOT NULL,
    active_edition integer NOT NULL DEFAULT 0 CHECK (active_edition >= 0)
);
CREATE TABLE dining_halls (
    code text PRIMARY KEY,
    event text NOT NULL REFERENCES banquet_events(code),
    hall_name text NOT NULL,
    UNIQUE(event,hall_name)
);
CREATE TABLE seat_spots (
    hall text NOT NULL REFERENCES dining_halls(code),
    seat text NOT NULL,
    table_name text NOT NULL,
    PRIMARY KEY(hall,seat)
);
CREATE TABLE announcement_examples (
    reference text PRIMARY KEY,
    hall text NOT NULL REFERENCES dining_halls(code),
    dispatch_text text NOT NULL
);
