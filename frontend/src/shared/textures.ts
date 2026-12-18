import { CanvasTexture, SRGBColorSpace } from "three";

import { CHART, RAMPS } from "./chartTheme";
import { flatLand } from "./land";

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
    const ocean = context.createLinearGradient(0, 0, 0, height);
    ocean.addColorStop(0, RAMPS.first[0]);
    ocean.addColorStop(0.5, CHART.surface);
    ocean.addColorStop(1, RAMPS.first[0]);
    context.fillStyle = ocean;
    context.fillRect(0, 0, width, height);
    const land = context.createLinearGradient(0, 0, 0, height);
    land.addColorStop(0, RAMPS.first[2]);
    land.addColorStop(0.33, RAMPS.first[1]);
    land.addColorStop(0.7, RAMPS.first[0]);
    land.addColorStop(1, RAMPS.first[2]);
    context.fillStyle = land;
    context.strokeStyle = RAMPS.first[2];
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
      context.lineWidth = 1.6;
      context.stroke();
      context.globalAlpha = 1;
    }
    context.globalAlpha = 0.2;
    context.lineWidth = 1;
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
      context.strokeStyle = CHART.ink;
      context.lineWidth = 4;
      context.beginPath();
      context.arc(64, 64, 47, 0, Math.PI * 2);
      context.stroke();
    }
    circle(active ? 29 : 23, CHART.surface);
    circle(active ? 21 : 15, active ? CHART.sunlit : CHART.ink);
  });
}
