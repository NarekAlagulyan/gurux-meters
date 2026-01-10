-- =====================================================================
-- 1. Table: meter
-- =====================================================================
CREATE TABLE meter (
    meter_id SERIAL PRIMARY KEY,
    ldn VARCHAR(50) NOT NULL,
    device_id INT,
    serial_number INT,
    module_type VARCHAR(50),
    ip_module INET,
    meter_type VARCHAR(100),
    encryption_key UUID NOT NULL,
    authentification_key UUID NOT NULL,
    broadcast_key UUID NOT NULL,
    lls_key UUID NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    changed_at TIMESTAMP,
    key_type VARCHAR(50) CHECK (key_type IN ('management', 'operator','installer', 'other'))
);

-- Example indexes
CREATE INDEX idx_meter_ldn ON meter(ldn);
CREATE INDEX idx_meter_device_id ON meter(device_id);



-- =====================================================================
-- 2. Table: push_message_raw
-- =====================================================================
CREATE TABLE push_message_raw (
    id SERIAL PRIMARY KEY,
    meter_id INT NOT NULL REFERENCES meter(meter_id) ON DELETE CASCADE,
    source_sent TIMESTAMP NOT NULL,          -- Timestamp when push was received
    sent_time INTERVAL,                      -- Duration (e.g. 00:19.2)
    read_at TIMESTAMP,                       -- When decoded
    push_message BYTEA,                      -- Raw DLMS frame
    created_at TIMESTAMP DEFAULT NOW()
);

-- Useful indexes
CREATE INDEX idx_push_meter_id ON push_message_raw(meter_id);
CREATE INDEX idx_push_source_sent ON push_message_raw(source_sent);



-- =====================================================================
-- 3. Table: reading_decrypted
-- =====================================================================
CREATE TABLE reading_decrypted (
    id SERIAL PRIMARY KEY,
    push_id INT NOT NULL REFERENCES push_message_raw(id) ON DELETE CASCADE,
    meter_id INT NOT NULL REFERENCES meter(meter_id) ON DELETE CASCADE,
    decrypted_message JSONB NOT NULL,        -- Decoded OBIS data
    created_at TIMESTAMP DEFAULT NOW()
);

-- Analytics indexes
CREATE INDEX idx_reading_meter_id ON reading_decrypted(meter_id);
CREATE INDEX idx_reading_push_id ON reading_decrypted(push_id);
CREATE INDEX idx_reading_timestamp ON reading_decrypted((decrypted_message ->> 'timestamp'));



-- =====================================================================
-- 4. Table: audit_log (high-level audit events)
-- =====================================================================
CREATE TABLE audit_log (
    audit_id SERIAL PRIMARY KEY,
    meter_id INT REFERENCES meter(meter_id) ON DELETE SET NULL,
    push_id INT REFERENCES push_message_raw(id) ON DELETE SET NULL,

    event_type VARCHAR(50) NOT NULL CHECK (
        event_type IN (
            'authentication_attempt',
            'authentication_failed',
            'key_mismatch_encryption',
            'key_mismatch_authentication',
            'key_mismatch_broadcast',
            'key_mismatch_lls',
            'unexpected_push',
            'parse_error',
            'other'
        )
    ),

    severity VARCHAR(20) NOT NULL DEFAULT 'info' CHECK (
        severity IN ('info', 'warning', 'error', 'critical')
    ),

    message TEXT NOT NULL,
    details JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Audit indexes
CREATE INDEX idx_audit_meter_id ON audit_log(meter_id);
CREATE INDEX idx_audit_push_id ON audit_log(push_id);
CREATE INDEX idx_audit_event_type ON audit_log(event_type);
CREATE INDEX idx_audit_created_at ON audit_log(created_at);



-- =====================================================================
-- 5. Table: listener_log (low-level technical trace)
-- =====================================================================
CREATE TABLE listener_log (
    log_id BIGSERIAL PRIMARY KEY,
    log_guid UUID DEFAULT gen_random_uuid(),

    meter_id INT REFERENCES meter(meter_id) ON DELETE SET NULL,
    push_id INT REFERENCES push_message_raw(id) ON DELETE SET NULL,
    tenant_id INT,  -- optional, no FK unless needed

    event_type VARCHAR(50) NOT NULL CHECK (
        event_type IN (
            'authentication_attempt',
            'authentication_failed',
            'key_mismatch_encryption',
            'key_mismatch_authentication',
            'key_mismatch_broadcast',
            'key_mismatch_lls',
            'unexpected_push',
            'parse_error',
            'frame_received',
            'frame_discarded',
            'other'
        )
    ),

    severity VARCHAR(20) NOT NULL DEFAULT 'info' CHECK (
        severity IN ('info', 'warning', 'error', 'critical')
    ),

    event_timestamp TIMESTAMP DEFAULT NOW(),
    source_ip INET,
    message TEXT NOT NULL,

    auth_status VARCHAR(32),        -- SUCCESS / FAILURE / MISMATCH
    attempted_key VARCHAR(256),
    expected_key VARCHAR(256),

    created_at TIMESTAMP DEFAULT NOW(),
    created_by VARCHAR(64) DEFAULT 'listener',
    is_active BOOLEAN DEFAULT TRUE
);

-- Listener log indexes
CREATE INDEX idx_listener_log_event_type ON listener_log(event_type);
CREATE INDEX idx_listener_log_event_timestamp ON listener_log(event_timestamp);
CREATE INDEX idx_listener_log_meter_id ON listener_log(meter_id);
CREATE INDEX idx_listener_log_tenant_id ON listener_log(tenant_id);
CREATE INDEX idx_listener_log_auth_status ON listener_log(auth_status);



-- =====================================================================
-- 6. Sample meter inserts (management + operator keys)
-- =====================================================================

INSERT INTO meter (
    ldn, device_id, serial_number, module_type, ip_module, meter_type,
    encryption_key, authentification_key, broadcast_key, lls_key,
    created_at, changed_at, key_type
)
VALUES (
    'DLMS_METER_12582573',
    542708,
    12582573,
    'M3-100',
    '10.22.0.14',
    'eRS301 - Voltenic',
    '2d3d3b80-c4f7-d0a6-c510-9d838c9bed74'::uuid,
    '30a372d1-6c11-b852-91bb-1f7958c07914'::uuid,
    'edd5b10c-7ebd-4bf6-b3de-6f50d54ed32a'::uuid,
    '45354736-6233-3730-0000-000000000000'::uuid,
    NOW(),
    NOW(),
    'management'
);

INSERT INTO meter (
    ldn, device_id, serial_number, module_type, ip_module, meter_type,
    encryption_key, authentification_key, broadcast_key, lls_key,
    created_at, changed_at, key_type
)
VALUES (
    'DLMS_METER_12582573',
    542708,
    12582573,
    'M3-100',
    '10.22.0.14',
    'eRS301 - Voltenic',
    'b179803d-2bcc-ed93-6f9c-4c11e1a943cf'::uuid,
    '7addf47f-9ee1-090a-077d-f959678a25fc'::uuid,
    '8ce60e4a-45c4-6898-fafd-dd2df3b7a6a3'::uuid,
    '434e6d79-4268-6c63-0000-000000000000'::uuid,
    NOW(),
    NOW(),
    'operator'
);
