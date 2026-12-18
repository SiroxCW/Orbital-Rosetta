import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { RefObject } from "react";
import {
  BackSide,
  BufferAttribute,
  BufferGeometry,
  Color,
  Line,
  LineBasicMaterial,
  Points,
  PointsMaterial,
  ShaderMaterial,
  Sprite,
  SpriteMaterial,
  Vector3,
} from "three";
import type { Camera, CanvasTexture } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import { CHART } from "../shared/chartTheme";
import { formatUtc } from "../shared/format";
import { dotPicture, earthPicture, markerPicture } from "./globeLook";
import { LIGHTS } from "./Lights";
import type { LightKey } from "./Lights";
import { breakText, isGap, momentAt, onArc, onGlobe, passStarts } from "./replay";
import type { Vector } from "./replay";

/** The moment of the replay. It is read in every drawn frame, so it is not React state. */
export interface Clock {
  /** Counts messages. The fraction is the share of the way to the next message. */
  playhead: number;
  /** The camera keeps the satellite in the middle. Dragging the globe ends it. */
  follow: boolean;
}

/** The messages with a usable position, oldest first. */
export interface GlobeTrack {
  count: number;
  time: number[];
  /** [longitude, latitude] of the satellite. */
  position: [number, number][];
  height: (number | null)[];
  /** [latitude, longitude] of the place that has the sun straight overhead. */
  sun: [number, number][];
  light: LightKey[];
}

const CAMERA_DISTANCE = 3.05;
/** Looking straight down on a pole would spin the picture, so the camera stays below this latitude. */
const CAMERA_MAX_LATITUDE = (55 * Math.PI) / 180;
/** How fast the camera closes in on the satellite: the share of the way per second, roughly. */
const FOLLOW_RATE = 1.6;
/** The trail between two messages is drawn in this many pieces, so it bends around the globe. */
const ARC_PIECES = 6;

const SURFACE_VERTEX = `
  varying vec2 vUv;
  varying vec3 vOut;
  void main() {
    vUv = uv;
    vOut = normalize(position);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;
// Day where the sun is above the horizon, night where it is below, with a
// soft edge in between.
const SURFACE_FRAGMENT = `
  uniform sampler2D day;
  uniform sampler2D night;
  uniform vec3 sun;
  varying vec2 vUv;
  varying vec3 vOut;
  void main() {
    float lit = smoothstep(-0.07, 0.07, dot(normalize(vOut), sun));
    gl_FragColor = mix(texture2D(night, vUv), texture2D(day, vUv), lit);
    #include <colorspace_fragment>
  }
`;

interface Pictures {
  day: CanvasTexture;
  night: CanvasTexture;
  marker: CanvasTexture;
  dot: CanvasTexture;
}

/** Everything on the globe that changes while the replay runs. */
interface World {
  point: Vector[];
  sun: Vector[];
  starts: number[];
  surface: ShaderMaterial;
  cloud: Points<BufferGeometry, PointsMaterial>;
  trail: Line<BufferGeometry, LineBasicMaterial>;
  dots: Points<BufferGeometry, PointsMaterial>;
  marker: Sprite;
  /** The whole trail of the pass that is shown. On screen it is cut off at the satellite. */
  whole: Float32Array;
}

function emptyGeometry(points: number, coloured: boolean): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(new Float32Array(points * 3), 3));
  if (coloured) {
    geometry.setAttribute("color", new BufferAttribute(new Float32Array(points * 3), 3));
  }
  return geometry;
}

function buildWorld(track: GlobeTrack, pictures: Pictures): World {
  // A message without a height is drawn on the ground.
  const point = track.position.map(([longitude, latitude], index) =>
    onGlobe(latitude, longitude, track.height[index] ?? 0),
  );
  const starts = passStarts(track.time);
  const longest = starts.reduce((most, start, index) => Math.max(most, index - start + 1), 1);
  const trailPoints = (longest - 1) * ARC_PIECES + 2;

  const cloud = new Points(
    new BufferGeometry().setAttribute("position", new BufferAttribute(new Float32Array(point.flat()), 3)),
    new PointsMaterial({
      color: CHART.ink,
      size: 2,
      sizeAttenuation: false,
      transparent: true,
      opacity: 0.28,
      depthWrite: false,
      toneMapped: false,
    }),
  );
  const trail = new Line(
    emptyGeometry(trailPoints, false),
    new LineBasicMaterial({ color: CHART.ink, transparent: true, toneMapped: false }),
  );
  const dots = new Points(
    emptyGeometry(longest, true),
    new PointsMaterial({
      size: 11,
      sizeAttenuation: false,
      vertexColors: true,
      map: pictures.dot,
      alphaTest: 0.5,
      transparent: true,
      toneMapped: false,
    }),
  );
  // Their points change while the replay runs, so three.js cannot know
  // beforehand whether they are in view.
  trail.frustumCulled = false;
  dots.frustumCulled = false;
  const marker = new Sprite(new SpriteMaterial({ map: pictures.marker, transparent: true, toneMapped: false }));
  marker.scale.setScalar(0.13);
  marker.renderOrder = 1;

  return {
    point,
    sun: track.sun.map(([latitude, longitude]) => onGlobe(latitude, longitude)),
    starts,
    surface: new ShaderMaterial({
      uniforms: { day: { value: pictures.day }, night: { value: pictures.night }, sun: { value: new Vector3(1, 0, 0) } },
      vertexShader: SURFACE_VERTEX,
      fragmentShader: SURFACE_FRAGMENT,
    }),
    cloud,
    trail,
    dots,
    marker,
    whole: new Float32Array(trailPoints * 3),
  };
}

function disposeWorld(world: World): void {
  for (const part of [world.cloud, world.trail, world.dots]) {
    part.geometry.dispose();
    part.material.dispose();
  }
  world.marker.material.dispose();
  world.surface.dispose();
}

/** Puts the pass that starts at message `first` into the trail and the dots. */
function loadPass(world: World, track: GlobeTrack, first: number): void {
  let end = first;
  while (end + 1 < track.count && world.starts[end + 1] === first) {
    end += 1;
  }
  const position = world.dots.geometry.getAttribute("position") as BufferAttribute;
  const colour = world.dots.geometry.getAttribute("color") as BufferAttribute;
  const shade = new Color();
  for (let message = first; message <= end; message += 1) {
    const light = LIGHTS.find((candidate) => candidate.key === track.light[message]);
    shade.set(light?.colour ?? CHART.neutral);
    position.setXYZ(message - first, ...world.point[message]);
    colour.setXYZ(message - first, shade.r, shade.g, shade.b);
    for (let piece = 0; piece < ARC_PIECES && message < end; piece += 1) {
      world.whole.set(
        onArc(world.point[message], world.point[message + 1], piece / ARC_PIECES),
        ((message - first) * ARC_PIECES + piece) * 3,
      );
    }
  }
  world.whole.set(world.point[end], (end - first) * ARC_PIECES * 3);
  position.needsUpdate = true;
  colour.needsUpdate = true;
  (world.trail.geometry.getAttribute("position").array as Float32Array).set(world.whole);
}

/** What is on screen now, so that only what changed is written again. */
interface Shown {
  pass: number;
  /** The point of the trail that was moved to the satellite, or -1. */
  moved: number;
  text: string;
  cameraSet: boolean;
}

/** Cuts the trail off at the satellite and shows the messages of the pass up to it. */
function drawPass(world: World, track: GlobeTrack, shown: Shown, from: number, share: number, here: Vector): void {
  const first = world.starts[from];
  if (shown.pass !== first) {
    loadPass(world, track, first);
    shown.pass = first;
    shown.moved = -1;
  }
  const trail = world.trail.geometry.getAttribute("position") as BufferAttribute;
  const points = trail.array as Float32Array;
  if (shown.moved >= 0) {
    points.set(world.whole.subarray(shown.moved * 3, shown.moved * 3 + 3), shown.moved * 3);
  }
  const flown = (from - first) * ARC_PIECES + Math.floor(share * ARC_PIECES);
  points.set(here, (flown + 1) * 3);
  shown.moved = flown + 1;
  trail.needsUpdate = true;
  world.trail.geometry.setDrawRange(0, flown + 2);
  world.dots.geometry.setDrawRange(0, from - first + 1);
}

/** Turns the camera a part of the way towards the satellite. `share` 1 puts it there at once. */
function followSatellite(camera: Camera, here: Vector, share: number): void {
  const distance = camera.position.length();
  const latitude = Math.asin(camera.position.y / distance);
  const longitude = Math.atan2(-camera.position.z, camera.position.x);
  const wanted = Math.asin(here[1] / Math.hypot(...here));
  const wantedLatitude = Math.min(CAMERA_MAX_LATITUDE, Math.max(-CAMERA_MAX_LATITUDE, wanted));
  // The short way around the globe.
  const turn = ((Math.atan2(-here[2], here[0]) - longitude + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
  const nextLatitude = latitude + (wantedLatitude - latitude) * share;
  const nextLongitude = longitude + turn * share;
  const parallel = distance * Math.cos(nextLatitude);
  camera.position.set(
    parallel * Math.cos(nextLongitude),
    distance * Math.sin(nextLatitude),
    -parallel * Math.sin(nextLongitude),
  );
  camera.lookAt(0, 0, 0);
}

/** The time at the playhead, and during the change to another pass how long the break was. */
function labelText(track: GlobeTrack, playhead: number, from: number, to: number, share: number): string {
  const millis = track.time[from] + (track.time[to] - track.time[from]) * share;
  const time = formatUtc(`${new Date(millis).toISOString().slice(0, 19)}Z`);
  const step = Math.floor(playhead);
  if (step >= track.count - 1 || playhead === step || !isGap(track.time, step)) {
    return time;
  }
  const pause = breakText(track.time[step + 1] - track.time[step]);
  return from === step ? `${time}\nNext pass ${pause} later` : `${time}\n${pause} later`;
}

interface SceneProps {
  track: GlobeTrack;
  clock: RefObject<Clock>;
  label: RefObject<HTMLParagraphElement | null>;
  onDrag: () => void;
}

function Scene({ track, clock, label, onDrag }: SceneProps) {
  const { camera, gl } = useThree();
  const pictures = useMemo<Pictures>(
    () => ({ day: earthPicture(false), night: earthPicture(true), marker: markerPicture(), dot: dotPicture() }),
    [],
  );
  useEffect(() => () => Object.values(pictures).forEach((picture) => picture.dispose()), [pictures]);
  const world = useMemo(() => buildWorld(track, pictures), [track, pictures]);
  useEffect(() => () => disposeWorld(world), [world]);
  const shown = useRef<Shown>({ pass: -1, moved: -1, text: "", cameraSet: false });
  useEffect(() => {
    shown.current = { pass: -1, moved: -1, text: "", cameraSet: false };
  }, [world]);

  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement);
    controls.enablePan = false;
    // The wheel scrolls the page.
    controls.enableZoom = false;
    const dragged = () => {
      clock.current.follow = false;
      onDrag();
    };
    controls.addEventListener("start", dragged);
    return () => {
      controls.removeEventListener("start", dragged);
      controls.dispose();
    };
  }, [camera, gl, clock, onDrag]);

  // Marker, trail, night and camera are moved here, in the frame that is
  // drawn, and never through React state: that is what keeps it smooth.
  useFrame((_, seconds) => {
    const playhead = Math.min(clock.current.playhead, track.count - 1);
    const { from, to, share, opacity } = momentAt(track.time, playhead);
    const here = onArc(world.point[from], world.point[to], share);
    const now = shown.current;

    world.marker.position.set(...here);
    world.marker.material.opacity = opacity;
    world.trail.material.opacity = opacity;
    world.dots.material.opacity = opacity;
    drawPass(world, track, now, from, share, here);

    const [x, y, z] = onArc(world.sun[from], world.sun[to], share);
    (world.surface.uniforms.sun.value as Vector3).set(x, y, z).normalize();

    if (clock.current.follow) {
      followSatellite(camera, here, now.cameraSet ? 1 - Math.exp(-seconds * FOLLOW_RATE) : 1);
      now.cameraSet = true;
    }

    const text = labelText(track, playhead, from, to, share);
    if (text !== now.text && label.current !== null) {
      label.current.textContent = text;
      now.text = text;
    }
  });

  return (
    <>
      <mesh>
        <sphereGeometry args={[1, 96, 64]} />
        <primitive object={world.surface} attach="material" />
      </mesh>
      {/* Seen from inside, a slightly larger ball shows as a thin rim, so the night side has an edge. */}
      <mesh>
        <sphereGeometry args={[1.012, 96, 64]} />
        <meshBasicMaterial color={CHART.axis} side={BackSide} toneMapped={false} />
      </mesh>
      <primitive object={world.cloud} />
      <primitive object={world.trail} />
      <primitive object={world.dots} />
      <primitive object={world.marker} />
    </>
  );
}

interface ReplayGlobeProps {
  track: GlobeTrack;
  clock: RefObject<Clock>;
  /** Called when the user starts to turn the globe. */
  onDrag: () => void;
  /** What the picture shows, for people who cannot see it. */
  description: string;
}

/**
 * The orbit replay on a globe that can be turned: night where the sun is
 * below the horizon, all messages as faint points, the satellite with the
 * trail of its current pass.
 */
export default function ReplayGlobe({ track, clock, onDrag, description }: ReplayGlobeProps) {
  const label = useRef<HTMLParagraphElement>(null);
  return (
    <div
      role="img"
      aria-label={description}
      className="map-frame relative h-full min-h-[22rem] cursor-grab overflow-hidden active:cursor-grabbing"
    >
      <Canvas camera={{ fov: 40, position: [CAMERA_DISTANCE, 0, 0] }} dpr={[1, 2]}>
        <Scene track={track} clock={clock} label={label} onDrag={onDrag} />
      </Canvas>
      <p
        ref={label}
        className="pointer-events-none absolute left-3 top-3 whitespace-pre-line font-mono text-sm text-ink"
      />
    </div>
  );
}
