import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import { degreesLat, degreesLong } from "satellite.js";
import { CatmullRomCurve3, Spherical, Vector3, type Texture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import type { Satellite } from "../shared/api";
import { Button } from "../shared/Button";
import { CHART } from "../shared/chartTheme";
import { EmptyState } from "../shared/EmptyState";
import { formatCount, formatUtc, formatValue } from "../shared/format";
import { FORECAST_MINUTES, forecast, forecastTime, positions } from "./positions";
import { earth, marker } from "./textures";

interface GlobeProps {
  satellites: Satellite[];
  selected: number;
  select: (norad: number) => void;
}

type Dot = ReturnType<typeof positions>[number];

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

function Scene({ dots, selected, select, center, track }: SceneProps & {
  center: number;
  track: ReturnType<typeof forecast>;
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

export default function Globe({ satellites, selected, select }: GlobeProps) {
  const [start, setStart] = useState(() => new Date());
  const [minutes, setMinutes] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [center, setCenter] = useState(0);
  const live = !playing && minutes === 0;
  useEffect(() => {
    if (!live) return;
    setStart(new Date());
    const timer = setInterval(() => setStart(new Date()), 5000);
    return () => clearInterval(timer);
  }, [live]);
  useEffect(() => {
    if (!playing) return;
    if (minutes >= FORECAST_MINUTES) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => setMinutes(minutes + 0.25), 125);
    return () => clearTimeout(timer);
  }, [minutes, playing]);
  const satellite = satellites.find((item) => item.norad === selected);
  const track = useMemo(() => forecast(satellite?.tle ?? null, start), [satellite?.tle, start]);
  const time = useMemo(() => forecastTime(start, minutes), [start, minutes]);
  const dots = useMemo(() => positions(satellites, time), [satellites, time]);
  if (!dots.length && live) return <EmptyState>No current positions could be calculated.</EmptyState>;
  const current = dots.find((dot) => dot.norad === selected);
  return (
    <figure className="text-center">
      <div className="flex flex-wrap justify-between gap-1 text-sm tabular-nums">
        <span className="text-accent-strong">{live ? "Now" : "Orbit forecast"}</span>
        <time dateTime={time.toISOString()}>{formatUtc(time.toISOString().slice(0, 19) + "Z")}</time>
      </div>
      <div className="mx-auto aspect-square w-full max-w-[min(48vh,28rem)] cursor-grab active:cursor-grabbing">
        <Canvas camera={initialCamera} frameloop="demand" dpr={[1, 2]}>
          <Scene dots={dots} selected={selected} select={select} center={center} track={track} />
        </Canvas>
      </div>
      <figcaption className="space-y-3 text-sm text-muted">
        <p className="font-semibold text-ink wrap-anywhere">{satellite?.name}</p>
        {current ? (
          <dl className="grid grid-cols-3 divide-x divide-line border-y border-line py-3 tabular-nums">
            <div><dt>Latitude</dt><dd className="text-ink">{formatValue(degreesLat(current.latitude))}°</dd></div>
            <div><dt>Longitude</dt><dd className="text-ink">{formatValue(degreesLong(current.longitude))}°</dd></div>
            <div><dt>Altitude</dt><dd className="text-ink">{formatCount(Math.round(current.height))} km</dd></div>
          </dl>
        ) : <p>No orbit position available for this satellite.</p>}
        <p>Estimated from orbit records. Drag to rotate or select a dot.</p>
        <label className="mt-3 block">
          <span className="flex justify-between text-xs">
            <span>Forecast · +{Math.floor(minutes)} min {(minutes % 1) * 60} s</span>
            <span>+{FORECAST_MINUTES} min</span>
          </span>
          <input type="range" min={0} max={FORECAST_MINUTES} step={0.25} value={minutes}
            aria-valuetext={`${minutes} minutes ahead`} className="w-full cursor-pointer accent-accent"
            onChange={(event) => {
              setPlaying(false);
              setMinutes(event.target.valueAsNumber);
            }}
          />
        </label>
        <div className="flex flex-wrap justify-center gap-2">
          <Button onClick={() => {
            if (minutes >= FORECAST_MINUTES) setMinutes(0);
            setPlaying(!playing);
          }}>{playing ? "Pause" : minutes === FORECAST_MINUTES ? "Replay" : "Play forecast"}</Button>
          <Button disabled={live} onClick={() => { setPlaying(false); setMinutes(0); }}>Back to now</Button>
          <Button disabled={!current} onClick={() => setCenter(center + 1)}>Recenter</Button>
        </div>
      </figcaption>
    </figure>
  );
}
