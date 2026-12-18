import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { CatmullRomCurve3, Spherical, Vector3, type Texture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import { CHART } from "./chartTheme";
import { earth, marker } from "./textures";

type Point = [number, number, number];
interface Dot {
  norad: number;
  point: Point;
}

const initialCamera = { fov: 40, position: [0, 0, 3.6] as [number, number, number] };

function Camera({ focus, center }: { focus?: Dot; center: number }) {
  const { camera, gl, invalidate } = useThree();
  const tracking = useRef(true);
  const target = useRef(new Spherical());
  const view = useRef(new Spherical());
  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement);
    controls.enablePan = false;
    controls.enableZoom = false;
    const release = () => { tracking.current = false; };
    controls.addEventListener("start", release);
    const redraw = () => invalidate();
    controls.addEventListener("change", redraw);
    return () => {
      controls.removeEventListener("start", release);
      controls.removeEventListener("change", redraw);
      controls.dispose();
    };
  }, [camera, gl, invalidate]);

  useEffect(() => {
    tracking.current = true;
    invalidate();
  }, [focus?.norad, center, invalidate]);

  useFrame((_, delta) => {
    if (!tracking.current || !focus) return;
    const next = target.current.setFromCartesianCoords(...focus.point).makeSafe();
    const now = view.current.setFromVector3(camera.position);
    // Take the short way around the longitude seam, keeping north upright.
    const angle = next.theta - now.theta;
    const turn = Math.atan2(Math.sin(angle), Math.cos(angle));
    const tilt = next.phi - now.phi;
    const distance = Math.max(initialCamera.position[2], next.radius + 1.5) - now.radius;
    const settled = Math.abs(turn) + Math.abs(tilt) + Math.abs(distance) < 0.0001;
    const instant = settled || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const amount = instant ? 1 : 1 - Math.exp(-10 * Math.min(delta, 0.05));
    now.theta += turn * amount;
    now.phi += tilt * amount;
    now.radius += distance * amount;
    camera.position.setFromSpherical(now);
    camera.lookAt(0, 0, 0);
    if (!instant) invalidate();
  });
  return null;
}

interface SceneProps {
  selected: number;
  select?: (norad: number) => void;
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
        if (event.delta < 5) select?.(norad);
      }}
    >
      <spriteMaterial map={norad === selected ? maps.active : maps.normal} toneMapped={false} />
    </sprite>
  ));
}

function Scene({ dots, selected, select, center, track }: SceneProps & {
  center: number;
  track: Point[];
}) {
  const curve = useMemo(() => track.length > 1
    ? new CatmullRomCurve3(track.map((point) => new Vector3(...point)))
    : null, [track]);
  const maps = useMemo(() => ({
    surface: earth(),
    active: marker(true),
    normal: marker(false),
  }), []);
  useEffect(() => () => Object.values(maps).forEach((map) => map.dispose()), [maps]);

  return (
    <>
      <Camera focus={dots.find((dot) => dot.norad === selected)} center={center} />
      <ambientLight intensity={1.5} />
      <directionalLight position={[4, 5, 3]} intensity={2.5} color={CHART.ink} />
      <directionalLight position={[-4, 2, -3]} intensity={3} color={CHART.accent} />
      <mesh onClick={(event) => event.stopPropagation()}>
        <sphereGeometry args={[1, 96, 64]} />
        <meshPhongMaterial map={maps.surface} specular={CHART.axis} shininess={16} />
      </mesh>
      {curve && (
        <mesh>
          <tubeGeometry args={[curve, 120, 0.006, 6, false]} />
          <meshBasicMaterial color={CHART.accent} toneMapped={false} />
        </mesh>
      )}
      <SatelliteDots dots={dots} selected={selected} select={select} maps={maps} />
    </>
  );
}


const emptyTrack: Point[] = [];

export default function EarthScene({ track = emptyTrack, ...props }: SceneProps & { center: number; track?: Point[] }) {
  return (
    <Canvas camera={initialCamera} frameloop="demand" dpr={[1, 2]}>
      <Scene {...props} track={track} />
    </Canvas>
  );
}
