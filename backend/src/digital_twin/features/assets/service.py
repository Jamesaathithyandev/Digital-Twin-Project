"""Asset and source binding feature service.

CDT Checkpoint 01C.
Includes TestOnlyInMemoryAssetRepository for unit tests and polymorphic repository methods.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class Machine:
    """Registered industrial asset."""

    machine_id: str
    tenant_id: str
    display_name: str


@dataclass(frozen=True)
class SourceBinding:
    """Binding between a telemetry source and an asset."""

    source_id: str
    machine_id: str
    source_type: str  # e.g. "simulated" or "physical"
    permitted_channels: Tuple[str, ...] = ("rpm",)


@dataclass(frozen=True)
class FactoryZone:
    """Data-driven zone footprint on an isometric factory floor."""

    zone_id: str
    name: str
    zone_type: str = "production"
    grid_x: float = 0.0
    grid_y: float = 0.0
    width: float = 4.0
    depth: float = 3.0


@dataclass(frozen=True)
class Factory:
    """Tenant-scoped factory site owning floor zones and equipment layouts."""

    factory_id: str
    tenant_id: str
    display_name: str
    plant_type: str = "general"
    description: str = ""
    floor_columns: int = 12
    floor_rows: int = 8
    zones: Tuple[FactoryZone, ...] = ()


@dataclass(frozen=True)
class FloorEquipment:
    """Equipment item rendered on a factory floor, optionally backed by a twin."""

    equipment_id: str
    factory_id: str
    tenant_id: str
    display_name: str
    equipment_type: str
    zone_id: str
    zone_label: str = ""
    pos_x: float = 0.0
    pos_y: float = 0.0
    rotation_deg: int = 0
    twin_machine_id: Optional[str] = None
    twin_role_note: str = ""
    is_illustrative: bool = False
    supported_channels: Tuple[str, ...] = ()


class TestOnlyInMemoryAssetRepository:
    """Test-only in-memory storage for assets and source bindings.

    WARNING: Non-persistent storage for test and checkpoint verification only.
    """

    def __init__(self) -> None:
        self.machines: Dict[str, Machine] = {}
        self.bindings: Dict[str, SourceBinding] = {}
        self.factories: Dict[str, Factory] = {}
        self.equipment: Dict[str, FloorEquipment] = {}

    def save_machine(self, machine: Machine) -> None:
        self.machines[machine.machine_id] = machine

    def get_machine(self, machine_id: str) -> Optional[Machine]:
        return self.machines.get(machine_id)

    def list_machines(self, tenant_id: Optional[str] = None) -> List[Machine]:
        if tenant_id is not None:
            return [m for m in self.machines.values() if m.tenant_id == tenant_id]
        return list(self.machines.values())

    def save_binding(self, binding: SourceBinding) -> None:
        self.bindings[binding.source_id] = binding

    def get_binding(self, source_id: str) -> Optional[SourceBinding]:
        return self.bindings.get(source_id)

    def get_bindings_for_machine(self, machine_id: str) -> List[SourceBinding]:
        return [b for b in self.bindings.values() if b.machine_id == machine_id]

    def save_factory(self, factory: Factory) -> None:
        self.factories[factory.factory_id] = factory

    def get_factory(self, factory_id: str) -> Optional[Factory]:
        return self.factories.get(factory_id)

    def list_factories(self, tenant_id: Optional[str] = None) -> List[Factory]:
        items = (
            [f for f in self.factories.values() if f.tenant_id == tenant_id]
            if tenant_id is not None
            else list(self.factories.values())
        )
        return sorted(items, key=lambda f: f.factory_id)

    def save_equipment(self, item: FloorEquipment) -> None:
        self.equipment[item.equipment_id] = item

    def get_equipment(self, equipment_id: str) -> Optional[FloorEquipment]:
        return self.equipment.get(equipment_id)

    def list_factory_equipment(
        self, factory_id: str, tenant_id: Optional[str] = None
    ) -> List[FloorEquipment]:
        items = [
            e
            for e in self.equipment.values()
            if e.factory_id == factory_id and (tenant_id is None or e.tenant_id == tenant_id)
        ]
        return sorted(items, key=lambda e: e.equipment_id)


class AssetService:
    """Public in-process interface for asset registration and source binding."""

    def __init__(self, repository: Optional[object] = None) -> None:
        self._repo = repository or TestOnlyInMemoryAssetRepository()

    def register_machine(
        self, machine_id: str, tenant_id: str, display_name: str
    ) -> Machine:
        """Register a machine asset within a tenant."""
        if self._repo.get_machine(machine_id) is not None:
            raise ValueError("Machine identifier already exists")

        machine = Machine(
            machine_id=machine_id,
            tenant_id=tenant_id,
            display_name=display_name,
        )
        self._repo.save_machine(machine)
        return machine

    def bind_source(
        self,
        source_id: str,
        machine_id: str,
        source_type: str = "simulated",
        permitted_channels: Tuple[str, ...] = ("rpm",),
    ) -> SourceBinding:
        """Bind a source identity to a registered machine."""
        if self._repo.get_binding(source_id) is not None:
            raise ValueError("Source identifier already exists")

        if self._repo.get_machine(machine_id) is None:
            raise ValueError(f"Cannot bind source to unknown machine: {machine_id}")

        binding = SourceBinding(
            source_id=source_id,
            machine_id=machine_id,
            source_type=source_type,
            permitted_channels=tuple(c.lower() for c in permitted_channels),
        )
        self._repo.save_binding(binding)
        return binding

    def get_machine(self, machine_id: str) -> Optional[Machine]:
        """Retrieve registered machine by ID."""
        return self._repo.get_machine(machine_id)

    def list_machines(self, tenant_id: Optional[str] = None) -> List[Machine]:
        """List registered machines, optionally filtered by tenant ID."""
        return self._repo.list_machines(tenant_id=tenant_id)

    def get_binding(self, source_id: str) -> Optional[SourceBinding]:
        """Retrieve registered source binding by source ID."""
        return self._repo.get_binding(source_id)

    def get_bindings_for_machine(self, machine_id: str) -> List[SourceBinding]:
        """Retrieve all registered source bindings for a machine."""
        return self._repo.get_bindings_for_machine(machine_id)

    def register_factory(
        self,
        factory_id: str,
        tenant_id: str,
        display_name: str,
        *,
        plant_type: str = "general",
        description: str = "",
        floor_columns: int = 12,
        floor_rows: int = 8,
        zones: Sequence[FactoryZone] = (),
    ) -> Factory:
        """Register a tenant-scoped factory site."""
        if not factory_id or not factory_id.strip():
            raise ValueError("Factory identifier is required")
        if self._repo.get_factory(factory_id) is not None:
            raise ValueError("Factory identifier already exists")
        factory = Factory(
            factory_id=factory_id,
            tenant_id=tenant_id,
            display_name=display_name,
            plant_type=plant_type,
            description=description,
            floor_columns=int(floor_columns),
            floor_rows=int(floor_rows),
            zones=tuple(zones),
        )
        self._repo.save_factory(factory)
        return factory

    def get_factory(self, factory_id: str) -> Optional[Factory]:
        """Retrieve a factory by ID."""
        return self._repo.get_factory(factory_id)

    def list_factories(self, tenant_id: Optional[str] = None) -> List[Factory]:
        """List registered factories, optionally filtered by tenant ID."""
        return self._repo.list_factories(tenant_id=tenant_id)

    def register_floor_equipment(
        self,
        equipment_id: str,
        factory_id: str,
        display_name: str,
        equipment_type: str,
        zone_id: str,
        *,
        zone_label: str = "",
        pos_x: float = 0.0,
        pos_y: float = 0.0,
        rotation_deg: int = 0,
        twin_machine_id: Optional[str] = None,
        twin_role_note: str = "",
        is_illustrative: bool = False,
        supported_channels: Tuple[str, ...] = (),
    ) -> FloorEquipment:
        """Register equipment positioned on a factory floor with strict tenant alignment."""
        factory = self._repo.get_factory(factory_id)
        if factory is None:
            raise ValueError(f"Unknown factory: {factory_id}")
        if self._repo.get_equipment(equipment_id) is not None:
            raise ValueError("Equipment identifier already exists")

        if is_illustrative and twin_machine_id is not None:
            raise ValueError("Illustrative equipment cannot bind a connected twin_machine_id")

        norm_channels: Tuple[str, ...] = ()
        if twin_machine_id is not None:
            machine = self._repo.get_machine(twin_machine_id)
            if machine is None:
                raise ValueError(f"Unknown twin machine: {twin_machine_id}")
            if machine.tenant_id != factory.tenant_id:
                raise PermissionError("Cross-tenant machine link rejected for factory equipment")
            norm_channels = tuple(ch.lower() for ch in supported_channels)
        elif not is_illustrative:
            raise ValueError("Equipment without a connected twin must be explicitly marked illustrative")

        resolved_label = zone_label
        if not resolved_label:
            for zone in factory.zones:
                if zone.zone_id == zone_id:
                    resolved_label = zone.name
                    break

        item = FloorEquipment(
            equipment_id=equipment_id,
            factory_id=factory_id,
            tenant_id=factory.tenant_id,
            display_name=display_name,
            equipment_type=equipment_type,
            zone_id=zone_id,
            zone_label=resolved_label,
            pos_x=float(pos_x),
            pos_y=float(pos_y),
            rotation_deg=int(rotation_deg),
            twin_machine_id=twin_machine_id,
            twin_role_note=twin_role_note,
            is_illustrative=bool(is_illustrative),
            supported_channels=norm_channels,
        )
        self._repo.save_equipment(item)
        return item

    def list_factory_equipment(
        self, factory_id: str, tenant_id: Optional[str] = None
    ) -> List[FloorEquipment]:
        """List equipment belonging to a factory."""
        return self._repo.list_factory_equipment(factory_id, tenant_id=tenant_id)

    def get_factory_ids_for_machine(
        self, machine_id: str, tenant_id: Optional[str] = None
    ) -> Tuple[str, ...]:
        """Return factory identifiers that contain floor equipment linked to twin_machine_id."""
        matched: List[str] = []
        for factory in self._repo.list_factories(tenant_id=tenant_id):
            items = self._repo.list_factory_equipment(factory.factory_id, tenant_id=factory.tenant_id)
            if any(item.twin_machine_id == machine_id for item in items):
                matched.append(factory.factory_id)
        return tuple(sorted(matched))
