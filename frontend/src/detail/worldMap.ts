// The flat world map that the orbit views draw on.

import { feature } from "topojson-client";
import land from "world-atlas/land-110m.json";

import { echarts } from "../shared/Chart";
import { CHART } from "../shared/chartTheme";

const WORLD = "world";

type Topology = Parameters<typeof feature>[0];
type Ring = number[][];
type Polygon = Ring[];

interface Shapes {
  features: { geometry: { type: string; coordinates: unknown } }[];
}

// The outlines in world-atlas are made for a globe: a coast that crosses the
// 180th meridian jumps from one edge of a flat map to the other, and the
// coast of Antarctica runs once around the pole without ever closing. The
// three functions below turn them into outlines for a flat map.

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

/** What reaches beyond one edge of the map is drawn again at the other edge. */
function onFlatMap(polygon: Polygon): Polygon[] {
  const rings = polygon.map((ring) => closedAtPole(withoutJumps(ring)));
  const longitudes = rings[0].map((point) => point[0]);
  const west = Math.min(...longitudes);
  const east = Math.max(...longitudes);
  return [-360, 0, 360]
    .filter((shift) => east + shift > -180 && west + shift < 180)
    .map((shift) => rings.map((ring) => ring.map(([longitude, latitude]) => [longitude + shift, latitude])));
}

function flatLand(): object {
  const topology = land as unknown as Topology;
  const shapes = feature(topology, topology.objects.land) as unknown as Shapes;
  const polygons = shapes.features.flatMap(({ geometry }) => {
    if (geometry.type === "Polygon") {
      return [geometry.coordinates as Polygon];
    }
    if (geometry.type === "MultiPolygon") {
      return geometry.coordinates as Polygon[];
    }
    throw new Error(`The world map holds a shape of type ${geometry.type}, which cannot be drawn.`);
  });
  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: { name: "Land" },
        geometry: { type: "MultiPolygon", coordinates: polygons.flatMap(onFlatMap) },
      },
    ],
  };
}

// Natural Earth land at 1:110 million, registered once for all charts.
echarts.registerMap(WORLD, flatLand() as Parameters<typeof echarts.registerMap>[1]);

/**
 * The map as the "geo" part of a chart option: the whole world, longitude
 * and latitude drawn to the same scale, twice as wide as high. Put the chart
 * into a box with `aspect={2}` and the colour of the sea as background.
 */
export function worldLook() {
  return {
    map: WORLD,
    roam: false,
    silent: true,
    aspectScale: 1,
    boundingCoords: [
      [-180, 90],
      [180, -90],
    ],
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    itemStyle: { areaColor: CHART.axis, borderWidth: 0 },
    emphasis: { disabled: true },
  };
}
