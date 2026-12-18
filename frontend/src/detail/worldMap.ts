// The flat world map that the orbit views draw on.

import { echarts } from "../shared/Chart";
import { CHART } from "../shared/chartTheme";
import { flatLand } from "../shared/land";

const WORLD = "world";

// Registered once for all charts.
echarts.registerMap(WORLD, {
  type: "FeatureCollection",
  features: [
    {
      type: "Feature",
      properties: { name: "Land" },
      geometry: { type: "MultiPolygon", coordinates: flatLand() },
    },
  ],
} as Parameters<typeof echarts.registerMap>[1]);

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
    itemStyle: { areaColor: CHART.land, borderColor: CHART.axis, borderWidth: 0.6 },
    emphasis: { disabled: true },
  };
}
