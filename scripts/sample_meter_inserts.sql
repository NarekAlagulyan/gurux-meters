-- Sample inserts derived from the client Gurux test setup v1.2.
-- Keys are provided as hex; client DB schema stores keys as UUID.
-- Conversion rule: insert hyphens into the 32-hex AES keys as 8-4-4-4-12.
-- LLS password is 8 bytes (16 hex chars); it is padded with 8 zero bytes.

-- ESR1030612305275 / serial 12305275
INSERT INTO meter (
  ldn, serial_number, key_type,
  encryption_key, authentification_key, broadcast_key, lls_key
) VALUES (
  'ESR1030612305275',
  12305275,
  'management',
  'd98bcbda-1b35-79a2-7c4f-d8fa10dba67c'::uuid,  -- GUEK
  'b6b21bdb-6566-93c3-67b4-e8957ee47180'::uuid,  -- GAK
  '3380e861-e987-014a-1687-16a93c05f750'::uuid,  -- GBEK
  '44796876-344f-3058-0000-000000000000'::uuid   -- LLS padded
);

-- ESR1030612305276 / serial 12305276
INSERT INTO meter (
  ldn, serial_number, key_type,
  encryption_key, authentification_key, broadcast_key, lls_key
) VALUES (
  'ESR1030612305276',
  12305276,
  'management',
  '38031f93-3c5a-3f45-d24c-ce05c276b9d9'::uuid,  -- GUEK
  'e8bd416a-99e8-00b6-002c-3ae8a55d75ce'::uuid,  -- GAK
  'd9875b2c-e642-fd06-b3ad-73109ad95d58'::uuid,  -- GBEK
  '776d4559-3754-784a-0000-000000000000'::uuid   -- LLS padded
);


