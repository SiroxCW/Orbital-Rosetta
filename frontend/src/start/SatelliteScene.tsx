import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import { CanvasTexture, MathUtils, SRGBColorSpace, type Group } from "three";

const alloy = "#c2d5e8";
const foil = "#f5a447";
const graphite = "#29314e";

function solarCells() {
  const canvas = document.createElement("canvas");
  canvas.width = 480;
  canvas.height = 360;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas unavailable");
  ctx.fillStyle = "#131b39";
  ctx.fillRect(0, 0, 480, 360);
  for (let x = 0; x < 480; x += 40) {
    for (let y = 0; y < 360; y += 60) {
      const cell = ctx.createLinearGradient(x, y, x + 40, y + 60);
      cell.addColorStop(0, "#5565df");
      cell.addColorStop(0.55, "#233a9a");
      cell.addColorStop(1, "#14679f");
      ctx.fillStyle = cell;
      ctx.beginPath();
      ctx.roundRect(x + 1, y + 1, 38, 58, 5);
      ctx.fill();
      ctx.fillStyle = "#b2dfff88";
      ctx.fillRect(x + 19, y, 1.5, 60);
    }
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

type XYZ = [number, number, number];

function Part({ at, size, color = alloy }: { at: XYZ; size: XYZ; color?: string }) {
  return (
    <mesh position={at}>
      <boxGeometry args={size} />
      <meshStandardMaterial color={color} metalness={0.38} roughness={0.42} />
    </mesh>
  );
}

function Model({ angles }: { angles: { x: number; y: number } }) {
  const body = useRef<Group>(null);
  const cells = useMemo(solarCells, []);
  useEffect(() => () => cells.dispose(), [cells]);
  const phase = useRef(0);
  useFrame(({ frameloop, invalidate }, delta) => {
    if (!body.current) return;
    if (frameloop === "always") phase.current += Math.min(delta, 0.05) * 0.65;
    const drift = Math.sin(phase.current);
    body.current.position.y = drift * 0.065;
    const rotation = body.current.rotation;
    rotation.x = MathUtils.damp(rotation.x, angles.x, 17, delta);
    rotation.y = MathUtils.damp(rotation.y, angles.y + drift * 0.14, 17, delta);
    if (frameloop === "demand" && Math.abs(rotation.x - angles.x) + Math.abs(rotation.y - angles.y - drift * 0.14) > 0.001) invalidate();
  });
  return (
    <group rotation-z={0.25}>
      <group ref={body} rotation={[0.32, -0.47, 0]}>
        <Part at={[0, 0, 0]} size={[1.14, 1.12, 1.55]} color={foil} />
        <Part at={[0, 0, 0]} size={[2.3, 0.1, 0.1]} />
        {[-1, 1].map((side) => (
          <group key={side}>
            <Part at={[0, 0, side * 0.78]} size={[1.22, 1.2, 0.08]} />
            <Part at={[side * 0.58, 0, 0]} size={[0.025, 0.69, 1.25]} color={graphite} />
            {[-0.54, 0.54].map((y) => (
              <Part key={y} at={[side * 0.56, y, 0]} size={[0.09, 0.09, 1.6]} />
            ))}
            <group position={[side * 0.45, 0.54, -0.57]} rotation-z={-side * 0.42}>
              <Part at={[0, 0.4, 0]} size={[0.018, 0.85, 0.018]} />
              <Part at={[0, 0.09, 0]} size={[0.085, 0.24, 0.085]} color={graphite} />
            </group>
            {[1.64, 3.08].map((x) => (
              <group key={x} position={[side * x, 0, 0]}>
                <Part at={[0, 0, 0]} size={[1.41, 1.14, 0.05]} />
                <mesh>
                  <boxGeometry args={[1.35, 1.08, 0.055]} />
                  <meshStandardMaterial map={cells} roughness={0.32} />
                </mesh>
              </group>
            ))}
          </group>
        ))}
        <Part at={[0, 0.57, 0]} size={[0.83, 0.05, 1.18]} color={graphite} />
        {[-0.4, -0.2, 0, 0.2, 0.4].map((z) => (
          <Part key={z} at={[0, 0.61, z]} size={[0.72, 0.04, 0.07]} />
        ))}
        {[graphite, foil, graphite, alloy, graphite, "#378def"].map((color, i) => (
          <mesh key={i} position={[0, 0, 0.86 + i * 0.08]} rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.49 - i * 0.043, 0.49 - i * 0.043, 0.095, 48]} />
            <meshStandardMaterial color={color} roughness={0.2} metalness={0.4} />
          </mesh>
        ))}
        <mesh position={[0, 0, 1.31]} scale={[1, 1, 0.32]}>
          <sphereGeometry args={[0.25, 32, 20]} />
          <meshPhongMaterial color="#101e54" specular="#ccf5ff" shininess={35} />
        </mesh>
      </group>
    </group>
  );
}

export default function SatelliteScene() {
  const angles = useRef({ x: 0.32, y: -0.47 });
  const [moving, setMoving] = useState(() => !matchMedia("(prefers-reduced-motion: reduce)").matches);
  const drag = useRef<XYZ | null>(null);
  const redraw = useRef<() => void>(() => {});
  return (
    <figure>
      <div className="space-stage" role="group" aria-label="Illustrative satellite. Drag or use arrow keys to rotate."
        tabIndex={0}
        onKeyDown={(event) => {
          if (!event.key.startsWith("Arrow")) return;
          event.preventDefault();
          if (event.key === "ArrowLeft") angles.current.y -= 0.2;
          if (event.key === "ArrowRight") angles.current.y += 0.2;
          if (event.key === "ArrowUp") angles.current.x -= 0.2;
          if (event.key === "ArrowDown") angles.current.x += 0.2;
          redraw.current();
        }}
        onPointerDown={(event) => {
          if (!event.isPrimary || event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          drag.current = [event.pointerId, event.clientX, event.clientY];
        }}
        onPointerMove={(event) => {
          if (drag.current?.[0] !== event.pointerId) return;
          angles.current.y += (event.clientX - drag.current[1]) * 0.012;
          angles.current.x += (event.clientY - drag.current[2]) * 0.012;
          drag.current = [event.pointerId, event.clientX, event.clientY];
          redraw.current();
        }}
        onLostPointerCapture={() => { drag.current = null; }}>
        <Canvas camera={{ position: [0, 0, 8], fov: 36 }} dpr={[1, 2]} frameloop={moving ? "always" : "demand"}
          onCreated={({ invalidate }) => { redraw.current = invalidate; }}>
          <hemisphereLight intensity={1.65} color="#fff6e9" groundColor="#709aff" />
          <directionalLight position={[-4, 5, 4]} color="#ffdfac" intensity={3.3} />
          <directionalLight position={[3, -1, 2]} color="#86dfff" intensity={1.6} />
          <directionalLight position={[0, 4, -4]} color="#baa4ff" intensity={4} />
          <Model angles={angles.current} />
        </Canvas>
      </div>
      <figcaption className="flex flex-wrap items-center justify-center gap-x-4 text-xs text-muted">
        Illustrative model · Drag to rotate
        <button className="py-2 text-accent-strong" onClick={() => setMoving(!moving)}>
          {moving ? "Pause motion" : "Resume motion"}
        </button>
      </figcaption>
    </figure>
  );
}
