import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import { degreesLat, degreesLong } from "satellite.js";
import type { Texture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import type { Satellite } from "../shared/api";
import { EmptyState } from "../shared/EmptyState";
import { formatCount, formatValue } from "../shared/format";
import { positions } from "./positions";
import { earth, marker } from "./textures";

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

function Earth() {
  const surface = useMemo(earth, []);
  useEffect(() => () => surface.dispose(), [surface]);
  return (
    <mesh onClick={(event) => event.stopPropagation()}>
      <sphereGeometry args={[1, 96, 64]} />
      <meshBasicMaterial map={surface} toneMapped={false} />
    </mesh>
  );
}

function Scene({ dots, selected, select }: SceneProps) {
  const maps = useMemo(() => ({ active: marker(true), normal: marker(false) }), []);
  useEffect(() => () => Object.values(maps).forEach((map) => map.dispose()), [maps]);

  return (
    <>
      <Camera focus={dots.find((dot) => dot.norad === selected) ?? dots[0]} />
      <Earth />
      <SatelliteDots dots={dots} selected={selected} select={select} maps={maps} />
    </>
  );
}

/** An unmarked Earth for the no-orbit state. No position can be inferred from this view. */
export function Basemap() {
  return (
    <div className="globe">
      <Canvas camera={{ fov: 40, position: [3.15, 1.65, -0.55] }} frameloop="demand" dpr={[1, 2]}>
        <Earth />
      </Canvas>
      <OrbitMark />
    </div>
  );
}

/**
 * The radius of the planet in the units of the ring's drawing, which is 500
 * wide: where the camera above shows the edge of a ball of radius 1.
 */
const PLANET = 199;

/** A ring around the planet echoes the wordmark. It does not represent a calculated trajectory. */
function OrbitMark() {
  return (
    <svg viewBox="0 0 500 500" className="orbit-mark" aria-hidden="true">
      <defs>
        <mask id="orbit-behind" maskUnits="userSpaceOnUse" x="-100" y="-100" width="700" height="700">
          <rect x="-100" y="-100" width="700" height="700" fill="white" />
          {/*
            The far half of the ring is hidden exactly where the planet is in
            front of it. A ring that simply stopped somewhere near the edge
            looked cut off on top of the planet.
          */}
          <path d={`M${250 - PLANET} 250 A${PLANET} ${PLANET} 0 0 1 ${250 + PLANET} 250 Z`} fill="black" />
        </mask>
      </defs>
      <g transform="rotate(-32 250 250)" fill="none" mask="url(#orbit-behind)">
        <ellipse cx="250" cy="250" rx="310" ry="83" stroke="var(--color-page)" strokeWidth="8" />
        <ellipse cx="250" cy="250" rx="310" ry="83" stroke="var(--color-ink)" strokeWidth="2.5" />
      </g>
    </svg>
  );
}

export default function Globe({ satellites, selected, select }: GlobeProps) {
  const [time, setTime] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setTime(new Date()), 5000);
    return () => clearInterval(timer);
  }, []);
  const dots = useMemo(() => positions(satellites, time), [satellites, time]);
  if (!dots.length) return <EmptyState>No current positions could be calculated.</EmptyState>;
  const current = dots.find((dot) => dot.norad === selected);
  return (
    <figure className="text-center">
      <div className="globe cursor-grab active:cursor-grabbing">
        <Canvas camera={initialCamera} frameloop="demand" dpr={[1, 2]}>
          <Scene dots={dots} selected={selected} select={select} />
        </Canvas>
        <OrbitMark />
      </div>
      <figcaption className="space-y-1 text-sm text-muted">
        <p className="text-ink font-mono">
          {current
            ? `${formatValue(degreesLat(current.latitude))}° lat · ${formatValue(degreesLong(current.longitude))}° lon · ${formatCount(Math.round(current.height))} km`
            : "No orbit position available for this satellite."}
        </p>
        <p>Estimated from orbit records. Drag to rotate.</p>
      </figcaption>
    </figure>
  );
}
