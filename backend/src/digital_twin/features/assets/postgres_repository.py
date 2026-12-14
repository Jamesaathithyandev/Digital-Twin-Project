"""PostgreSQL repository implementation for assets and source bindings."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Dict, List, Optional

import psycopg

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.assets.service import (
    Factory,
    FactoryZone,
    FloorEquipment,
    Machine,
    SourceBinding,
)


def _decode_json_field(raw: Any) -> Any:
    if raw is None:
        return []
    return raw if isinstance(raw, (list, dict)) else json.loads(raw)


def _row_to_factory(row: Any) -> Factory:
    raw_zones = _decode_json_field(row[6])
    zones = tuple(
        FactoryZone(
            zone_id=z["zone_id"],
            name=z["name"],
            zone_type=z.get("zone_type", "production"),
            grid_x=float(z.get("grid_x", 0.0)),
            grid_y=float(z.get("grid_y", 0.0)),
            width=float(z.get("width", 4.0)),
            depth=float(z.get("depth", 3.0)),
        )
        for z in raw_zones
    )
    return Factory(
        factory_id=row[0],
        tenant_id=row[1],
        display_name=row[2],
        plant_type=row[3],
        description=row[4],
        floor_columns=int(row[5]),
        floor_rows=int(row[7]),
        zones=zones,
    )


def _row_to_equipment(row: Any) -> FloorEquipment:
    channels = _decode_json_field(row[13])
    return FloorEquipment(
        equipment_id=row[0],
        factory_id=row[1],
        tenant_id=row[2],
        display_name=row[3],
        equipment_type=row[4],
        zone_id=row[5],
        zone_label=row[6],
        pos_x=float(row[7]),
        pos_y=float(row[8]),
        rotation_deg=int(row[9]),
        twin_machine_id=row[10],
        twin_role_note=row[11],
        is_illustrative=bool(row[12]),
        supported_channels=tuple(str(c) for c in channels),
    )


class PostgresAssetRepository:
    """PostgreSQL-backed repository for registered machines and source bindings."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def save_machine(self, machine: Machine) -> None:
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO machines (machine_id, tenant_id, display_name)
                        VALUES (%s, %s, %s)
                        """,
                        (machine.machine_id, machine.tenant_id, machine.display_name),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError("Machine identifier already exists") from exc

    def get_machine(self, machine_id: str) -> Optional[Machine]:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT machine_id, tenant_id, display_name FROM machines WHERE machine_id = %s",
                (machine_id,),
            ).fetchone()
        if row is None:
            return None
        return Machine(machine_id=row[0], tenant_id=row[1], display_name=row[2])

    def list_machines(self, tenant_id: Optional[str] = None) -> List[Machine]:
        with self._db.transaction() as conn:
            if tenant_id is not None:
                rows = conn.execute(
                    """
                    SELECT machine_id, tenant_id, display_name
                    FROM machines
                    WHERE tenant_id = %s
                    ORDER BY machine_id ASC
                    """,
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT machine_id, tenant_id, display_name
                    FROM machines
                    ORDER BY machine_id ASC
                    """
                ).fetchall()
        return [Machine(machine_id=r[0], tenant_id=r[1], display_name=r[2]) for r in rows]

    def save_binding(self, binding: SourceBinding) -> None:
        channels_json = json.dumps(list(binding.permitted_channels))
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO source_bindings (
                            source_id, machine_id, source_type, permitted_channels_json
                        )
                        VALUES (%s, %s, %s, %s::jsonb)
                        """,
                        (
                            binding.source_id,
                            binding.machine_id,
                            binding.source_type,
                            channels_json,
                        ),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError("Source identifier already exists") from exc

    def get_binding(self, source_id: str) -> Optional[SourceBinding]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT source_id, machine_id, source_type, permitted_channels_json
                FROM source_bindings
                WHERE source_id = %s
                """,
                (source_id,),
            ).fetchone()
        if row is None:
            return None
        channels = row[3] if isinstance(row[3], list) else json.loads(row[3])
        return SourceBinding(
            source_id=row[0],
            machine_id=row[1],
            source_type=row[2],
            permitted_channels=tuple(channels),
        )

    def get_bindings_for_machine(self, machine_id: str) -> List[SourceBinding]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT source_id, machine_id, source_type, permitted_channels_json
                FROM source_bindings
                WHERE machine_id = %s
                ORDER BY source_id ASC
                """,
                (machine_id,),
            ).fetchall()
        bindings: List[SourceBinding] = []
        for row in rows:
            channels = row[3] if isinstance(row[3], list) else json.loads(row[3])
            bindings.append(
                SourceBinding(
                    source_id=row[0],
                    machine_id=row[1],
                    source_type=row[2],
                    permitted_channels=tuple(channels),
                )
            )
        return bindings

    def save_factory(self, factory: Factory) -> None:
        zones_json = json.dumps([asdict(z) for z in factory.zones])
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO factories (
                            factory_id, tenant_id, display_name, plant_type,
                            description, floor_columns, floor_rows, zones_json
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                        """,
                        (
                            factory.factory_id,
                            factory.tenant_id,
                            factory.display_name,
                            factory.plant_type,
                            factory.description,
                            factory.floor_columns,
                            factory.floor_rows,
                            zones_json,
                        ),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError("Factory identifier already exists") from exc

    def get_factory(self, factory_id: str) -> Optional[Factory]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT factory_id, tenant_id, display_name, plant_type,
                       description, floor_columns, zones_json, floor_rows
                FROM factories
                WHERE factory_id = %s
                """,
                (factory_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_factory(row)

    def list_factories(self, tenant_id: Optional[str] = None) -> List[Factory]:
        with self._db.transaction() as conn:
            if tenant_id is not None:
                rows = conn.execute(
                    """
                    SELECT factory_id, tenant_id, display_name, plant_type,
                           description, floor_columns, zones_json, floor_rows
                    FROM factories
                    WHERE tenant_id = %s
                    ORDER BY factory_id ASC
                    """,
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT factory_id, tenant_id, display_name, plant_type,
                           description, floor_columns, zones_json, floor_rows
                    FROM factories
                    ORDER BY factory_id ASC
                    """
                ).fetchall()
        return [_row_to_factory(r) for r in rows]

    def save_equipment(self, item: FloorEquipment) -> None:
        channels_json = json.dumps(list(item.supported_channels))
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO factory_equipment (
                            equipment_id, factory_id, tenant_id, display_name,
                            equipment_type, zone_id, zone_label, pos_x, pos_y,
                            rotation_deg, twin_machine_id, twin_role_note,
                            is_illustrative, supported_channels_json
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                        """,
                        (
                            item.equipment_id,
                            item.factory_id,
                            item.tenant_id,
                            item.display_name,
                            item.equipment_type,
                            item.zone_id,
                            item.zone_label,
                            item.pos_x,
                            item.pos_y,
                            item.rotation_deg,
                            item.twin_machine_id,
                            item.twin_role_note,
                            item.is_illustrative,
                            channels_json,
                        ),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError("Equipment identifier already exists") from exc

    def get_equipment(self, equipment_id: str) -> Optional[FloorEquipment]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT equipment_id, factory_id, tenant_id, display_name,
                       equipment_type, zone_id, zone_label, pos_x, pos_y,
                       rotation_deg, twin_machine_id, twin_role_note,
                       is_illustrative, supported_channels_json
                FROM factory_equipment
                WHERE equipment_id = %s
                """,
                (equipment_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_equipment(row)

    def list_factory_equipment(
        self, factory_id: str, tenant_id: Optional[str] = None
    ) -> List[FloorEquipment]:
        with self._db.transaction() as conn:
            if tenant_id is not None:
                rows = conn.execute(
                    """
                    SELECT equipment_id, factory_id, tenant_id, display_name,
                           equipment_type, zone_id, zone_label, pos_x, pos_y,
                           rotation_deg, twin_machine_id, twin_role_note,
                           is_illustrative, supported_channels_json
                    FROM factory_equipment
                    WHERE factory_id = %s AND tenant_id = %s
                    ORDER BY equipment_id ASC
                    """,
                    (factory_id, tenant_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT equipment_id, factory_id, tenant_id, display_name,
                           equipment_type, zone_id, zone_label, pos_x, pos_y,
                           rotation_deg, twin_machine_id, twin_role_note,
                           is_illustrative, supported_channels_json
                    FROM factory_equipment
                    WHERE factory_id = %s
                    ORDER BY equipment_id ASC
                    """,
                    (factory_id,),
                ).fetchall()
        return [_row_to_equipment(r) for r in rows]
