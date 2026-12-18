import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { CatmullRomCurve3, Quaternion, Vector3, type Group, type Texture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import { CHART } from "./chartTheme";
import { earth, marker } from "./textures";

type Point = [number, number, number];
interface Dot {
  norad: number;
  point: Point;
}

const initialCamera = { fov: 40, position: [0, 0, 3.6] as [number, number, number] };

interface Motion {
  next: Point;
  duration: number;
}

const identity = new Quaternion();

function Camera({ focus, center, motion, icon }: { focus?: Dot; center: number; motion?: Motion; icon: Texture }) {
  const { camera, gl, invalidate } = useThree();
  const tracking = useRef(true);
  const started = useRef(0);
  const marker = useRef<Group>(null);
  const { target, axis, rotation, destination } = useMemo(() => ({
    target: new Vector3(), axis: new Vector3(), rotation: new Quaternion(), destination: new Vector3(),
  }), []);
  const reduced = useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)"), []);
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

  useLayoutEffect(() => {
    started.current = performance.now();
    invalidate();
  }, [motion, invalidate]);

  useFrame((_, delta) => {
    if (!focus) return;
    target.set(...focus.point);
    const radius = Math.max(initialCamera.position[2], target.length() + 1.5);
    target.normalize();
    if (motion && !reduced.matches) {
      const fraction = Math.min(1, (performance.now() - started.current) / motion.duration);
      target.lerp(destination.set(...motion.next), fraction).normalize();
      if (fraction < 1) invalidate();
    }
    if (marker.current) marker.current.position.copy(target);
    if (!tracking.current) return;
    // Transport the camera's up vector along the orbit. North-up longitude
    // tracking spins the entire world when the path passes close to a pole.
    axis.copy(camera.position).normalize();
    const settled = axis.distanceToSquared(target) < 1e-9 && Math.abs(camera.position.length() - radius) < 0.0001;
    const amount = reduced.matches || settled ? 1 : 1 - Math.exp(-12 * Math.min(delta, 0.05));
    rotation.setFromUnitVectors(axis, target).slerp(identity, 1 - amount);
    const distance = camera.position.length();
    camera.position.applyQuaternion(rotation).setLength(distance + (radius - distance) * amount);
    camera.up.applyQuaternion(rotation).normalize();
    camera.quaternion.premultiply(rotation).normalize();
    if (amount < 1) invalidate();
  });
  return motion ? (
    <group ref={marker}>
      <sprite scale={0.17}><spriteMaterial map={icon} toneMapped={false} /></sprite>
    </group>
  ) : null;
}

interface SceneProps {
  motion?: Motion;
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

function Scene({ dots, selected, select, center, track, motion }: SceneProps & {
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
      <Camera focus={dots.find((dot) => dot.norad === selected)} center={center} motion={motion} icon={maps.active} />
      <mesh onClick={(event) => event.stopPropagation()}>
        <sphereGeometry args={[1, 96, 64]} />
        <meshBasicMaterial map={maps.surface} toneMapped={false} />
      </mesh>
      <mesh>
        <sphereGeometry args={[1.002, 96, 64]} />
        <shaderMaterial transparent depthWrite={false}
          vertexShader={`
            varying vec3 normalView, eye;
            void main() {
              vec4 p = modelViewMatrix * vec4(position, 1.);
              normalView = normalMatrix * normal;
              eye = -p.xyz;
              gl_Position = projectionMatrix * p;
            }`}
          fragmentShader={`
            varying vec3 normalView, eye;
            void main() {
              vec3 n = normalize(normalView);
              float rim = pow(1. - max(dot(n, normalize(eye)), 0.), 3.);
              float shade = smoothstep(-.35, 1., dot(n, normalize(vec3(.7, -.5, .2))));
              gl_FragColor = vec4(mix(vec3(0.), vec3(1.), rim), max(.64 * shade, .75 * rim));
            }`} />
      </mesh>
      {curve && (
        <mesh>
          <tubeGeometry args={[curve, 120, 0.004, 6, false]} />
          <meshBasicMaterial color={CHART.ink} toneMapped={false} transparent opacity={0.8} />
        </mesh>
      )}
      <SatelliteDots dots={motion ? dots.filter((dot) => dot.norad !== selected) : dots} selected={selected} select={select} maps={maps} />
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
