import { CHART } from "../shared/chartTheme";

/** How a dot is coloured by the lighting of the satellite, the same in every chart. */
export const LIGHTS = [
  { key: "sunlit", name: "In sunlight", colour: CHART.sunlit },
  { key: "penumbra", name: "In half shadow", colour: CHART.penumbra },
  { key: "eclipse", name: "In shadow", colour: CHART.eclipse },
  { key: "unknown", name: "Lighting not known", colour: CHART.neutral },
] as const;

export type LightKey = (typeof LIGHTS)[number]["key"];

/** Which colour means which lighting. */
export function LightLegend() {
  return (
    <ul className="mb-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
      {LIGHTS.map((light) => (
        <li key={light.key} className="flex items-center gap-1.5">
          <span className="inline-block size-2.5 rounded-full" style={{ backgroundColor: light.colour }} />
          {light.name}
        </li>
      ))}
    </ul>
  );
}
