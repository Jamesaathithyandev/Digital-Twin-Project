-- Migration 008: Tenant-Scoped Factories, Floor Zones, and Equipment Layouts
-- Feature owner: assets (multi-factory hierarchy and floor coordinates)

CREATE TABLE IF NOT EXISTS factories (
    factory_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    display_name TEXT NOT NULL,
    plant_type TEXT NOT NULL DEFAULT 'general',
    description TEXT NOT NULL DEFAULT '',
    floor_columns INTEGER NOT NULL DEFAULT 12,
    floor_rows INTEGER NOT NULL DEFAULT 8,
    zones_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_factories_tenant_id
    ON factories (tenant_id);

CREATE TABLE IF NOT EXISTS factory_equipment (
    equipment_id TEXT PRIMARY KEY,
    factory_id TEXT NOT NULL REFERENCES factories(factory_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    display_name TEXT NOT NULL,
    equipment_type TEXT NOT NULL,
    zone_id TEXT NOT NULL,
    zone_label TEXT NOT NULL DEFAULT '',
    pos_x DOUBLE PRECISION NOT NULL,
    pos_y DOUBLE PRECISION NOT NULL,
    rotation_deg INTEGER NOT NULL DEFAULT 0,
    twin_machine_id TEXT REFERENCES machines(machine_id) ON DELETE SET NULL,
    twin_role_note TEXT NOT NULL DEFAULT '',
    is_illustrative BOOLEAN NOT NULL DEFAULT FALSE,
    supported_channels_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_factory_equipment_factory_id
    ON factory_equipment (factory_id);

CREATE INDEX IF NOT EXISTS idx_factory_equipment_tenant_id
    ON factory_equipment (tenant_id);
