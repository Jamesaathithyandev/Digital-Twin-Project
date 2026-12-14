import React from 'react';

export function FactorySwitcher({
  factories = [],
  selectedFactoryId = null,
  loading = false,
  onSelectFactory,
}) {
  return (
    <div
      className="factory-switcher-bar"
      role="region"
      aria-label="Factory selection"
      data-testid="factory-switcher"
    >
      <span className="site-select-label">{loading ? 'Loading…' : 'Factory'}</span>
      <div className="switcher-pills" role="group" aria-label="Select factory">
        {factories.map((fac) => {
          const active = fac.factory_id === selectedFactoryId;
          return (
            <button
              key={fac.factory_id}
              type="button"
              aria-pressed={active}
              className={`factory-pill ${active ? 'is-active' : ''}`}
              data-testid={`factory-tab-${fac.factory_id}`}
              onClick={() => onSelectFactory(fac.factory_id)}
            >
              <span data-testid={active ? 'floor-factory-name' : undefined} className="factory-pill-name">{fac.display_name}</span>

            </button>
          );
        })}
      </div>
    </div>
  );
}
