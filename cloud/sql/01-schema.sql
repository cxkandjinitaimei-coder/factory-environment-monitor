USE factory_monitor;

CREATE TABLE IF NOT EXISTS workshops (
    id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS devices (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    device_code VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
    workshop_id SMALLINT UNSIGNED NOT NULL,
    FOREIGN KEY (workshop_id) REFERENCES workshops(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS device_events (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    device_id INT UNSIGNED NOT NULL,
    workshop_id SMALLINT UNSIGNED NOT NULL,
    boot_id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    seq INT UNSIGNED NOT NULL,
    uptime_ms INT UNSIGNED NOT NULL,
    event_type ENUM('environment', 'smoke', 'access') NOT NULL,
    occurred_at DATETIME(3) NULL,
    received_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    event_at DATETIME(3) NOT NULL,
    valid_mask TINYINT UNSIGNED NULL,
    temp_mc INT NULL,
    rh_mpercent INT NULL,
    dust_mug_m3 INT NULL,
    smoke_active BOOLEAN NULL,
    card_id VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NULL,
    direction ENUM('in', 'out') NULL,
    payload_hash BINARY(32) NOT NULL,
    UNIQUE KEY uq_device_boot_seq (device_id, boot_id, seq),
    KEY ix_workshop_type_time (workshop_id, event_type, event_at, id),
    FOREIGN KEY (device_id) REFERENCES devices(id),
    FOREIGN KEY (workshop_id) REFERENCES workshops(id),
    CONSTRAINT chk_mask CHECK (valid_mask BETWEEN 0 AND 7),
    CONSTRAINT chk_event_fields CHECK (
        (event_type = 'environment' AND valid_mask IS NOT NULL AND smoke_active IS NULL
                                    AND card_id IS NULL AND direction IS NULL)
        OR (event_type = 'smoke' AND valid_mask IS NULL AND smoke_active IN (0, 1)
                                AND smoke_active IS NOT NULL AND card_id IS NULL AND direction IS NULL)
        OR (event_type = 'access' AND valid_mask IS NULL AND smoke_active IS NULL
                                 AND card_id IS NOT NULL AND direction IS NOT NULL)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO workshops (code, name) VALUES ('workshop-01', '演示车间')
ON DUPLICATE KEY UPDATE code = workshops.code;

INSERT INTO devices (device_code, workshop_id)
VALUES ('factory-node-01', (SELECT id FROM workshops WHERE code = 'workshop-01'))
ON DUPLICATE KEY UPDATE device_code = devices.device_code;
