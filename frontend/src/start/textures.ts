import { CanvasTexture, SRGBColorSpace } from "three";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import atlas from "world-atlas/land-110m.json";

function texture(width: number, height: number, draw: (context: CanvasRenderingContext2D) => void) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Canvas unavailable");
  draw(context);
  const map = new CanvasTexture(canvas);
  map.colorSpace = SRGBColorSpace;
  return map;
}

// Use the page's own text, background and border colors for the map and markers.
export function earth(style: CSSStyleDeclaration) {
  const topology = atlas as unknown as Topology<{ land: GeometryCollection }>;
  const land = feature(topology, topology.objects.land);
  return texture(2048, 1024, (context) => {
    const { width, height } = context.canvas;
    context.fillStyle = style.backgroundColor;
    context.fillRect(0, 0, width, height);
    context.fillStyle = style.borderTopColor;
    context.strokeStyle = style.color;
    for (const { geometry } of land.features) {
      if (geometry.type !== "MultiPolygon") continue;
      for (const polygon of geometry.coordinates) {
        context.beginPath();
        for (const ring of polygon) {
          ring.forEach(([lon, lat], index) => {
            const x = width * (lon + 180) / 360;
            const y = height * (90 - lat) / 180;
            if (index === 0) context.moveTo(x, y);
            else context.lineTo(x, y);
          });
          context.closePath();
        }
        context.fill("evenodd");
        context.globalAlpha = 0.4;
        context.stroke();
        context.globalAlpha = 1;
      }
    }
    context.globalAlpha = 0.15;
    context.beginPath();
    for (let x = 0; x < width; x += width / 12) {
      context.moveTo(x, 0);
      context.lineTo(x, height);
    }
    for (let y = 0; y < height; y += height / 6) {
      context.moveTo(0, y);
      context.lineTo(width, y);
    }
    context.stroke();
  });
}

export function marker(style: CSSStyleDeclaration, active: boolean) {
  return texture(128, 128, (context) => {
    function circle(radius: number, color: string) {
      context.beginPath();
      context.arc(64, 64, radius, 0, Math.PI * 2);
      context.fillStyle = color;
      context.fill();
    }
    if (active) circle(60, style.color);
    circle(active ? 48 : 32, style.backgroundColor);
    circle(active ? 31 : 23, style.color);
  });
}
