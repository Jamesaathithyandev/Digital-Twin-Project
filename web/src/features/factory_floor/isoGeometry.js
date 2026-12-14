/**
 * Lightweight 2:1 isometric projection helpers for industrial floor layouts and 3D equipment solids.
 */

export const ISO_TILE_W = 38;
export const ISO_TILE_H = 21;
export const ISO_Z_SCALE = 26;

/**
 * Project 3D world coordinates (x, y, z) into 2D SVG viewport coordinates.
 * World origin (0, 0, 0) maps cleanly near the top-center of the canvas.
 */
export function isoProject(x, y, z = 0, originX = 480, originY = 110) {
  return {
    x: originX + (x - y) * ISO_TILE_W,
    y: originY + (x + y) * ISO_TILE_H - z * ISO_Z_SCALE,
  };
}

/**
 * Convert an array of {x, y} points into an SVG polygon `points` string.
 */
export function toSvgPoints(pts) {
  return pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
}

/**
 * Project an array of 3D vertices [{x, y, z}] to a 2D SVG polygon points string.
 */
export function projectPoly(vertices, originX, originY) {
  return toSvgPoints(vertices.map((v) => isoProject(v.x, v.y, v.z || 0, originX, originY)));
}

/**
 * Build isometric top, left (front-west), and right (front-east) faces for a 3D box
 * spanning [x..x+w], [y..y+d], [z..z+h].
 */
export function isoBoxFaces(x, y, z, w, d, h, originX = 0, originY = 0) {
  const p = (vx, vy, vz) => isoProject(vx, vy, vz, originX, originY);

  // Top face (z + h)
  const top = toSvgPoints([
    p(x, y, z + h),
    p(x + w, y, z + h),
    p(x + w, y + d, z + h),
    p(x, y + d, z + h),
  ]);

  // Front-left face (+Y facing south-west in screen space: x..x+w at y+d)
  const left = toSvgPoints([
    p(x, y + d, z + h),
    p(x + w, y + d, z + h),
    p(x + w, y + d, z),
    p(x, y + d, z),
  ]);

  // Front-right face (+X facing south-east in screen space: y..y+d at x+w)
  const right = toSvgPoints([
    p(x + w, y, z + h),
    p(x + w, y + d, z + h),
    p(x + w, y + d, z),
    p(x + w, y, z),
  ]);

  return { top, left, right };
}
