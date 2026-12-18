import { CanvasTexture, SRGBColorSpace } from "three";

import { CHART } from "../shared/chartTheme";
import { flatLand } from "../shared/land";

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

export function earth() {
  return texture(2048, 1024, (context) => {
    const { width, height } = context.canvas;
    context.fillStyle = CHART.surface;
    context.fillRect(0, 0, width, height);
    const tile = document.createElement("canvas");
    tile.width = tile.height = 9;
    const dots = tile.getContext("2d");
    if (!dots) throw new Error("Cannot draw the map texture.");
    dots.fillStyle = CHART.accent;
    dots.fillRect(0, 0, 9, 9);
    dots.fillStyle = CHART.surface;
    dots.beginPath();
    dots.arc(4.5, 4.5, 2.4, 0, Math.PI * 2);
    dots.fill();
    context.fillStyle = context.createPattern(tile, "repeat") ?? CHART.accent;
    context.strokeStyle = CHART.accent;
    context.lineWidth = 2.5;
    // flatLand: a coast that crosses the 180th meridian or runs around a
    // pole would otherwise be drawn as a streak across the whole texture.
    for (const polygon of flatLand()) {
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
      context.globalAlpha = 0.85;
      context.stroke();
      context.globalAlpha = 1;
    }
    context.strokeStyle = CHART.ink;
    context.lineWidth = 1.2;
    context.globalAlpha = 0.35;
    context.beginPath();
    for (let x = 0; x < width; x += width / 24) {
      context.moveTo(x, 0);
      context.lineTo(x, height);
    }
    for (let y = 0; y < height; y += height / 12) {
      context.moveTo(0, y);
      context.lineTo(width, y);
    }
    context.stroke();
  });
}

export function marker(active: boolean) {
  return texture(128, 128, (context) => {
    function circle(radius: number, color: string) {
      context.beginPath();
      context.arc(64, 64, radius, 0, Math.PI * 2);
      context.fillStyle = color;
      context.fill();
    }
    if (active) {
      circle(54, CHART.surface);
      circle(49, CHART.ink);
      circle(42, CHART.surface);
    }
    circle(32, CHART.surface);
    circle(active ? 24 : 20, active ? CHART.ink : CHART.accent);
  });
}
