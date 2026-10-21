-- Persist only W3C traceparent, so the async boundary survives a process restart.
-- No request headers, baggage, payloads or credentials enter this field.
ALTER TABLE commerce.outbox_events ADD COLUMN traceparent varchar(55) NOT NULL DEFAULT '';
