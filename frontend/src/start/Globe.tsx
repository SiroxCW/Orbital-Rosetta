import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import { degreesLat, degreesLong } from "satellite.js";
import type { Texture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import { positions } from "./positions";
import type { Satellite } from "./satellites";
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

function Scene({ dots, selected, select, style }: SceneProps & { style: CSSStyleDeclaration }) {
  const maps = useMemo(() => ({
    surface: earth(style),
    active: marker(style, true),
    normal: marker(style, false),
  }), [style]);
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
  const style = useMemo(() => element && getComputedStyle(element), [element]);
  const [time, setTime] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setTime(new Date()), 5000);
    return () => clearInterval(timer);
  }, []);
  const dots = useMemo(() => positions(satellites, time), [satellites, time]);
  const current = dots.find((dot) => dot.norad === selected);
  return (
    <figure ref={setElement} className="border-neutral-200 bg-white text-center text-neutral-900">
      <div className="mx-auto aspect-square max-w-md cursor-grab active:cursor-grabbing">
        {style && (
          <Canvas camera={initialCamera} frameloop="demand" dpr={[1, 2]}>
            <Scene dots={dots} selected={selected} select={select} style={style} />
          </Canvas>
        )}
      </div>
      <figcaption className="space-y-1 text-sm text-neutral-600">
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
