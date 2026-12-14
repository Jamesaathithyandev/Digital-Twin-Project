import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { FactoryFloorCanvas } from '../factory_floor/FactoryFloorCanvas';
import { RenderedFloor } from '../factory_floor/RenderedFloor';
import { floorArtwork } from '../factory_floor/floorArtwork';
import { FactorySwitcher } from './FactorySwitcher';
import { EquipmentListPanel } from './EquipmentListPanel';
import { EquipmentDetailPanel } from './EquipmentDetailPanel';
import './FactoryOverview.css';

function authHeaders(sessionToken) {
  const headers = { Accept: 'application/json' };
  const clean = (sessionToken || '').trim();
  if (clean) {
    headers['Authorization'] = clean.toLowerCase().startsWith('bearer ')
      ? clean
      : `Bearer ${clean}`;
  }
  return headers;
}

async function safeFetch(url, options) {
  try {
    return await fetch(url, options);
  } catch (err) {
    if (err instanceof TypeError && String(err).includes('AbortSignal')) {
      const { signal: _ignored, ...rest } = options || {};
      return await fetch(url, rest);
    }
    throw err;
  }
}

function deriveStatusTone(item, twinSnapshot) {
  if (item.is_illustrative || !item.twin_machine_id) return 'illustrative';
  if (!twinSnapshot || !twinSnapshot.channels) return 'connected';
  const chans = Object.values(twinSnapshot.channels);
  if (chans.length === 0) return 'awaiting';
  const hasRealSample = chans.some((c) => c.value !== null && c.value !== undefined);
  if (!hasRealSample || chans.every((c) => c.freshness === 'awaiting_data')) {
    return 'awaiting';
  }
  const temp = twinSnapshot.channels.temperature;
  const vib = twinSnapshot.channels.vibration;
  if (
    (temp && temp.value !== null && temp.value >= 75) ||
    (vib && vib.value !== null && vib.value >= 6.0)
  ) {
    return 'fault';
  }
  if (chans.some((c) => c.freshness === 'stale')) {
    return 'stale';
  }
  return 'connected';
}

export function FactoryOverview({
  sessionToken,
  apiBaseUrl = '',
  onActiveTwinChange,
  onOpenInvestigations,
  onOpenAssistant,
}) {
  const cleanToken = (sessionToken || '').trim();

  // Synchronized list of authorized factories scoped strictly to sessionToken
  const [factoriesRecord, setFactoriesRecord] = useState({
    sessionToken: null,
    factories: [],
  });
  const [factoriesLoading, setFactoriesLoading] = useState(false);
  const [factoriesError, setFactoriesError] = useState(null);

  // Selected factory ID & floor payload scoped to both sessionToken and selectedFactoryId
  const [selectedFactoryId, setSelectedFactoryId] = useState(null);
  const [floorRecord, setFloorRecord] = useState({
    sessionToken: null,
    factoryId: null,
    factory: null,
    equipment: [],
  });
  const [floorLoading, setFloorLoading] = useState(false);
  const [floorError, setFloorError] = useState(null);

  // Synchronized selected equipment ID + live twin telemetry summaries for floor status badges
  const [selectedEquipmentId, setSelectedEquipmentId] = useState(null);
  const [focusedEquipmentId, setFocusedEquipmentId] = useState(null);
  const [twinCache, setTwinCache] = useState({});

  const factoriesReqRef = useRef(0);
  const floorReqRef = useRef(0);
  const backToFactoryRef = useRef(null);
  const overviewRef = useRef(null);
  const returningToFactory = useRef(false);

  const isSessionMatch = factoriesRecord.sessionToken === cleanToken;
  const factories = isSessionMatch ? factoriesRecord.factories : [];

  // Synchronous guard guarantees previous factory's floor & detail never flash during switching
  const isFloorMatch =
    floorRecord.factory !== null &&
    floorRecord.sessionToken === cleanToken &&
    floorRecord.factoryId === selectedFactoryId;

  const activeFactory = isFloorMatch ? floorRecord.factory : null;
  const activeEquipment = isFloorMatch ? floorRecord.equipment : [];

  const selectedEquipment = useMemo(() => {
    if (!isFloorMatch || activeEquipment.length === 0) return null;
    return (
      activeEquipment.find((eq) => eq.equipment_id === selectedEquipmentId) || activeEquipment[0]
    );
  }, [isFloorMatch, activeEquipment, selectedEquipmentId]);

  const isEquipmentFocused = Boolean(selectedEquipment && selectedEquipment.equipment_id === focusedEquipmentId);

  useEffect(() => {
    if (isEquipmentFocused) backToFactoryRef.current?.focus();
    else if (returningToFactory.current) {
      overviewRef.current?.querySelector('.workspace-right-detail .detail-jump-btn')?.focus();
      returningToFactory.current = false;
    }
  }, [isEquipmentFocused]);

  // Notify parent App which real twin machine is selected cleanly
  useEffect(() => {
    if (onActiveTwinChange) {
      onActiveTwinChange(
        selectedEquipment && !selectedEquipment.is_illustrative
          ? selectedEquipment.twin_machine_id
          : null
      );
    }
  }, [selectedEquipment, onActiveTwinChange]);

  // Fetch factory list when session changes
  useEffect(() => {
    const reqId = ++factoriesReqRef.current;
    const ControllerClass =
      (typeof globalThis !== 'undefined' && globalThis.AbortController) || AbortController;
    const controller = new ControllerClass();

    // Immediately clear prior organization's factories, floor, and equipment details
    setFactoriesRecord({ sessionToken: null, factories: [] });
    setSelectedFactoryId(null);
    setFloorRecord({ sessionToken: null, factoryId: null, factory: null, equipment: [] });
    setSelectedEquipmentId(null);
    setFocusedEquipmentId(null);
    setTwinCache({});
    setFactoriesError(null);
    setFloorError(null);

    if (!cleanToken) {
      setFactoriesLoading(false);
      setFactoriesError('No active session token configured.');
      return () => controller.abort();
    }

    setFactoriesLoading(true);
    const loadFactories = async () => {
      try {
        const res = await safeFetch(`${apiBaseUrl}/v1/factories`, {
          method: 'GET',
          headers: authHeaders(cleanToken),
          signal: controller.signal,
        });
        if (factoriesReqRef.current !== reqId) return;
        if (!res.ok) {
          setFactoriesError('Access denied or session invalid');
          setFactoriesLoading(false);
          return;
        }
        const json = await res.json();
        if (factoriesReqRef.current !== reqId) return;
        const list = Array.isArray(json.factories) ? json.factories : [];
        setFactoriesRecord({
          sessionToken: cleanToken,
          factories: list,
        });
        setSelectedFactoryId(list[0]?.factory_id || null);
        setFactoriesLoading(false);
      } catch (err) {
        if (err && err.name === 'AbortError') return;
        if (factoriesReqRef.current !== reqId) return;
        setFactoriesError('Unable to reach factory service');
        setFactoriesLoading(false);
      }
    };

    loadFactories();
    return () => {
      controller.abort();
    };
  }, [cleanToken, apiBaseUrl]);

  // Fetch floor layout & equipment whenever selectedFactoryId changes
  useEffect(() => {
    const reqId = ++floorReqRef.current;
    const ControllerClass =
      (typeof globalThis !== 'undefined' && globalThis.AbortController) || AbortController;
    const controller = new ControllerClass();

    setFloorRecord({ sessionToken: null, factoryId: null, factory: null, equipment: [] });
    setSelectedEquipmentId(null);
    setFloorError(null);

    if (!cleanToken || !selectedFactoryId) {
      setFloorLoading(false);
      return () => controller.abort();
    }

    setFloorLoading(true);
    const loadFloor = async () => {
      try {
        const res = await safeFetch(
          `${apiBaseUrl}/v1/factories/${encodeURIComponent(selectedFactoryId)}`,
          {
            method: 'GET',
            headers: authHeaders(cleanToken),
            signal: controller.signal,
          }
        );
        if (floorReqRef.current !== reqId) return;
        if (!res.ok) {
          setFloorError('Factory floor unavailable or access denied');
          setFloorLoading(false);
          return;
        }
        const json = await res.json();
        if (floorReqRef.current !== reqId) return;
        const fac = json.factory || null;
        const rawList = Array.isArray(json.equipment) ? json.equipment : [];
        const zoneOrder = new Map((fac?.zones || []).map((z, idx) => [z.zone_id, idx]));
        const eqList = [...rawList].sort((a, b) => {
          const za = zoneOrder.has(a.zone_id) ? zoneOrder.get(a.zone_id) : 999;
          const zb = zoneOrder.has(b.zone_id) ? zoneOrder.get(b.zone_id) : 999;
          if (za !== zb) return za - zb;
          return a.equipment_id.localeCompare(b.equipment_id);
        });
        setFloorRecord({
          sessionToken: cleanToken,
          factoryId: selectedFactoryId,
          factory: fac,
          equipment: eqList,
        });
        const firstConnected = eqList.find((e) => !e.is_illustrative && e.twin_machine_id);
        setSelectedEquipmentId(firstConnected?.equipment_id || eqList[0]?.equipment_id || null);
        setFloorLoading(false);
      } catch (err) {
        if (err && err.name === 'AbortError') return;
        if (floorReqRef.current !== reqId) return;
        setFloorError('Unable to load factory floor layout');
        setFloorLoading(false);
      }
    };

    loadFloor();
    return () => {
      controller.abort();
    };
  }, [cleanToken, selectedFactoryId, apiBaseUrl]);

  const handleSelectFactory = useCallback(
    (nextFactoryId) => {
      if (nextFactoryId === selectedFactoryId) return;
      // Atomically clear prior floor and asset selection immediately
      setSelectedEquipmentId(null);
      setFocusedEquipmentId(null);
      returningToFactory.current = false;
      setFloorRecord({ sessionToken: null, factoryId: null, factory: null, equipment: [] });
      setTwinCache({});
      setFloorError(null);
      setSelectedFactoryId(nextFactoryId);
    },
    [selectedFactoryId]
  );

  const handleTwinLoaded = useCallback((equipmentId, twinData) => {
    setTwinCache((prev) => ({
      ...prev,
      [equipmentId]: twinData,
    }));
  }, []);

  const statusByEquipmentId = useMemo(() => {
    const map = {};
    for (const item of activeEquipment) {
      map[item.equipment_id] = deriveStatusTone(item, twinCache[item.equipment_id]);
    }
    return map;
  }, [activeEquipment, twinCache]);

  const artwork = floorArtwork[activeFactory?.factory_id];
  const illustrated = artwork && activeEquipment.every(item => artwork.pins[item.equipment_id]);
  const Floor = illustrated ? RenderedFloor : FactoryFloorCanvas;

  const equipmentDetails = (
    <EquipmentDetailPanel
      key={selectedEquipment?.equipment_id}
      equipment={selectedEquipment}
      sessionToken={cleanToken}
      apiBaseUrl={apiBaseUrl}
      floorLoading={floorLoading || factoriesLoading}
      onTwinDataLoaded={handleTwinLoaded}
      onOpenInvestigations={onOpenInvestigations}
      onOpenAssistant={onOpenAssistant}
      onOpenMachine={isEquipmentFocused ? undefined : setFocusedEquipmentId}
    />
  );

  if (isEquipmentFocused) {
    return (
      <div className="machine-focus" data-testid="machine-focus">
        <button
          className="machine-back"
          type="button"
          ref={backToFactoryRef}
          onClick={() => {
            returningToFactory.current = true;
            setFocusedEquipmentId(null);
          }}
        >
          ← Back to factory
        </button>
        {equipmentDetails}
      </div>
    );
  }

  if (factoriesError) {
    return (
      <section className="factory-overview-error" role="alert" data-testid="factory-overview-error">
        <h2>Couldn’t open the factory</h2>
        <p>{factoriesError}</p>
      </section>
    );
  }

  if (!factoriesLoading && isSessionMatch && factories.length === 0) {
    return (
      <section className="factory-overview-empty" data-testid="factory-overview-empty">
        <h2>No factories available</h2>
        <p>This account has no factory access.</p>
      </section>
    );
  }

  return (
    <div className="factory-overview-container" ref={overviewRef} data-testid="factory-overview">
      <FactorySwitcher
        factories={factories}
        selectedFactoryId={selectedFactoryId}
        loading={factoriesLoading}
        onSelectFactory={handleSelectFactory}
      />

      {floorError ? (
        <div className="factory-overview-error" role="alert" data-testid="factory-floor-error">
          {floorError}
        </div>
      ) : (
        <div className="factory-workspace-grid">
          <div className="workspace-left-rail">
            <EquipmentListPanel
              equipment={activeEquipment}
              selectedEquipmentId={selectedEquipment?.equipment_id || null}
              statusByEquipmentId={statusByEquipmentId}
              loading={floorLoading || factoriesLoading}
              onSelectEquipment={setSelectedEquipmentId}
            />
          </div>

          <div className="workspace-center-floor">
            <Floor
              artwork={artwork}
              key={activeFactory?.factory_id}
              factory={activeFactory}
              equipment={activeEquipment}
              selectedEquipmentId={selectedEquipment?.equipment_id || null}
              statusByEquipmentId={statusByEquipmentId}
              onSelectEquipment={setSelectedEquipmentId}
            />
          </div>

          <div className="workspace-right-detail">{equipmentDetails}</div>
        </div>
      )}
    </div>
  );
}
