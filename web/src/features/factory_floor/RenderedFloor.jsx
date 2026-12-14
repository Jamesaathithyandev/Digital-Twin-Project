import React, { useState } from 'react';
import { Icon } from '../../app/Icon';
import { equipmentName } from './floorArtwork';

export function RenderedFloor({factory, equipment, selectedEquipmentId, artwork, onSelectEquipment}) {
  const [zoom, setZoom] = useState(1);
  const [pins, setPins] = useState(true);
  const [pan, setPan] = useState({x: 0, y: 0});
  const [drag, setDrag] = useState(null);
  return (
    <section className="rendered-floor" aria-label={factory.display_name + ' interactive floor'} data-testid="factory-floor-canvas">
      <div className="scene-controls" role="group" aria-label="Floor view controls">
        <button type="button" title="Zoom out" aria-label="Zoom out" disabled={zoom <= 0.8} onClick={() => setZoom(z => Math.max(.8,z-.2))}>−</button>
        <button type="button" title="Fit to view" aria-label="Fit to view" onClick={() => {setPan({x:0,y:0});setZoom(1);}}><Icon name="focus" size={15}/></button>
        <button type="button" title="Zoom in" aria-label="Zoom in" disabled={zoom >= 1.8} onClick={() => setZoom(z => Math.min(1.8,z+.2))}>+</button>
      </div>
      <div className="model-viewport" onPointerDown={e => {
        if (e.target.closest('button') || e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        setDrag({x:e.clientX-pan.x,y:e.clientY-pan.y});
      }} onPointerMove={e => {if (drag) setPan({x:Math.max(-170,Math.min(170,e.clientX-drag.x)),y:Math.max(-170,Math.min(170,e.clientY-drag.y))});}}
      onPointerUp={() => setDrag(null)} onPointerCancel={() => setDrag(null)}>
        <div className="model-art" style={{transform:'translate('+pan.x+'px,'+pan.y+'px) scale('+zoom+')'}}>
          <img className="floor-render" src={artwork.image} draggable="false" alt={'Cutaway model of ' + factory.display_name} />
          {pins && equipment.map(item => {
            const [x,y] = artwork.pins[item.equipment_id];
            return <button type="button" className="machine-pin" style={{left:x+'%',top:y+'%'}} key={item.equipment_id}
              data-testid={'floor-node-'+item.equipment_id} aria-label={item.display_name} aria-pressed={selectedEquipmentId === item.equipment_id}
              onClick={() => onSelectEquipment(item.equipment_id)}>
              <Icon name="factory" size={15}/><span>{equipmentName(item)}</span>
            </button>;
          })}
        </div>
      </div>
      <button className="pin-switch" type="button" aria-pressed={pins} onClick={() => setPins(!pins)}><Icon name="pin"/><span>Machine pins</span><i aria-hidden="true"/></button>
    </section>
  );
}
