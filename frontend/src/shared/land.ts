// The outline of the land, ready for a flat map or a texture that is laid
// around a globe: both are a rectangle from -180 to 180 degrees.

import { feature } from "topojson-client";
import land from "world-atlas/land-110m.json";

/** Points as [longitude, latitude] in degrees. */
export type Ring = number[][];
/** The outer ring first, then the holes. */
export type Polygon = Ring[];

type Topology = Parameters<typeof feature>[0];

interface Shapes {
  features: { geometry: { type: string; coordinates: unknown } }[];
}

// The outlines in world-atlas are made for a globe: a coast that crosses the
// 180th meridian jumps from one edge of a flat map to the other, and the
// coast of Antarctica runs once around the pole without ever closing. The
// three functions below turn them into outlines for a rectangle.

/** The same ring without a jump between 180 and -180 degrees. It may reach beyond them. */
function withoutJumps(ring: Ring): Ring {
  let shift = 0;
  return ring.map((point, index) => {
    if (index > 0) {
      const step = point[0] - ring[index - 1][0];
      if (step > 180) {
        shift -= 360;
      } else if (step < -180) {
        shift += 360;
      }
    }
    return [point[0] + shift, point[1]];
  });
}

/** A ring that runs around a pole is closed along that pole. */
function closedAtPole(ring: Ring): Ring {
  const first = ring[0];
  const last = ring[ring.length - 1];
  if (Math.abs(last[0] - first[0]) < 180) {
    return ring;
  }
  const pole = first[1] < 0 ? -90 : 90;
  return [...ring, [last[0], pole], [first[0], pole]];
}

/** What reaches beyond one edge is drawn again at the other edge. */
function onRectangle(polygon: Polygon): Polygon[] {
  const rings = polygon.map((ring) => closedAtPole(withoutJumps(ring)));
  const longitudes = rings[0].map((point) => point[0]);
  const west = Math.min(...longitudes);
  const east = Math.max(...longitudes);
  return [-360, 0, 360]
    .filter((shift) => east + shift > -180 && west + shift < 180)
    .map((shift) => rings.map((ring) => ring.map(([longitude, latitude]) => [longitude + shift, latitude])));
}

function read(): Polygon[] {
  const topology = land as unknown as Topology;
  const shapes = feature(topology, topology.objects.land) as unknown as Shapes;
  return shapes.features
    .flatMap(({ geometry }) => {
      if (geometry.type === "Polygon") {
        return [geometry.coordinates as Polygon];
      }
      if (geometry.type === "MultiPolygon") {
        return geometry.coordinates as Polygon[];
      }
      throw new Error(`The world map holds a shape of type ${geometry.type}, which cannot be drawn.`);
    })
    .flatMap(onRectangle);
}

let polygons: Polygon[] | null = null;

/**
 * The land of the Earth (Natural Earth, 1:110 million) as polygons. A
 * polygon may reach beyond -180 or 180 degrees: cut it off at the edge of
 * the drawing. What is cut off there appears again at the other edge.
 */
export function flatLand(): Polygon[] {
  polygons ??= read();
  return polygons;
}
