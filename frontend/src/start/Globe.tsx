import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import { degreesLat, degreesLong } from "satellite.js";
import type { Texture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import { positions } from "./positions";
import type { Satellite } from "./satellites";
import { earth, marker, type GlobeColours } from "./textures";

interface GlobeProps {
  satellites: Satellite[];
  selected: number;
  select: (norad: number) => void;
}

type Dot = ReturnType<typeof positions>[number];

const initialCamera = { fov: 40, position: [0, 0, 3.6] as [number, number, number] };

function Camera({ focus }: { focus?: Dot }) {
  const { camera, gl, invalidate } = useThree();
  const lastFocus = useRef<number>(undefined);
  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement);
    controls.enablePan = false;
    controls.enableZoom = false;
    const redraw = () => invalidate();
    controls.addEventListener("change", redraw);
    return () => {
      controls.removeEventListener("change", redraw);
      controls.dispose();
    };
  }, [camera, gl, invalidate]);

  useEffect(() => {
    // Recenter on selection, but don't undo a user's drag on each orbit update.
    if (focus && lastFocus.current !== focus.norad) {
      camera.position.set(...focus.point).setLength(initialCamera.position[2]);
      camera.lookAt(0, 0, 0);
      invalidate();
    }
    lastFocus.current = focus?.norad;
  }, [camera, focus, invalidate]);
  return null;
}

interface SceneProps extends Pick<GlobeProps, "selected" | "select"> {
  dots: Dot[];
}

export function SatelliteDots({ dots, selected, select, maps }: SceneProps & {
  maps: { active: Texture; normal: Texture };
}) {
  return dots.map(({ norad, point }) => (
    <sprite
      key={norad}
      position={point}
      scale={0.17}
      onClick={(event) => {
        event.stopPropagation();
        if (event.delta < 5) select(norad);
      }}
    >
      <spriteMaterial map={norad === selected ? maps.active : maps.normal} toneMapped={false} />
    </sprite>
  ));
}

interface Theme {
  colours: GlobeColours;
  /** For the marker of the selected satellite. */
  accent: string;
}

// The colours of src/index.css. The globe is a drawing, so it cannot use
// CSS classes and reads the values instead.
function readTheme(element: HTMLElement): Theme {
  const theme = getComputedStyle(element);
  const colour = (name: string) => {
    const value = theme.getPropertyValue(`--color-${name}`).trim();
    if (value === "") throw new Error(`The theme has no colour "${name}".`);
    return value;
  };
  return {
    // Lighter than on the flat maps: the light on the sphere darkens them,
    // and the sea has to stand out from the page behind it.
    colours: { backgroundColor: colour("axis"), borderTopColor: colour("muted"), color: colour("ink") },
    accent: colour("accent"),
  };
}

function Scene({ dots, selected, select, theme }: SceneProps & { theme: Theme }) {
  const maps = useMemo(() => ({
    surface: earth(theme.colours),
    active: marker({ ...theme.colours, color: theme.accent }, true),
    normal: marker(theme.colours, false),
  }), [theme]);
  useEffect(() => () => Object.values(maps).forEach((map) => map.dispose()), [maps]);

  return (
    <>
      <Camera focus={dots.find((dot) => dot.norad === selected) ?? dots[0]} />
      <ambientLight intensity={2.3} />
      <directionalLight position={[3, 4, 2]} intensity={1.1} />
      <mesh onClick={(event) => event.stopPropagation()}>
        <sphereGeometry args={[1, 96, 64]} />
        <meshLambertMaterial map={maps.surface} />
      </mesh>
      <SatelliteDots dots={dots} selected={selected} select={select} maps={maps} />
    </>
  );
}

export default function Globe({ satellites, selected, select }: GlobeProps) {
  const [element, setElement] = useState<HTMLElement | null>(null);
  const theme = useMemo(() => element && readTheme(element), [element]);
  const [time, setTime] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setTime(new Date()), 5000);
    return () => clearInterval(timer);
  }, []);
  const dots = useMemo(() => positions(satellites, time), [satellites, time]);
  const current = dots.find((dot) => dot.norad === selected);
  return (
    <figure ref={setElement} className="text-center">
      <div className="mx-auto aspect-square max-w-md cursor-grab active:cursor-grabbing">
        {theme && (
          <Canvas camera={initialCamera} frameloop="demand" dpr={[1, 2]}>
            <Scene dots={dots} selected={selected} select={select} theme={theme} />
          </Canvas>
        )}
      </div>
      <figcaption className="space-y-1 text-sm text-muted">
        <p className="tabular-nums">
          {current
            ? `${degreesLat(current.latitude).toFixed(2)}° lat · ${degreesLong(current.longitude).toFixed(2)}° lon · ${Math.round(current.height)} km`
            : "No orbit position available for this satellite."}
        </p>
        <p>Estimated from orbit records. Drag to rotate.</p>
      </figcaption>
    </figure>
  );
}
