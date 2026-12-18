import { CanvasTexture, SRGBColorSpace } from "three";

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

/** The colours of the globe: the sea, the land, and the lines and markers. */
export type GlobeColours = Pick<CSSStyleDeclaration, "backgroundColor" | "borderTopColor" | "color">;

// The map and the markers take their colours from the theme, so they follow it.
export function earth(style: GlobeColours) {
  return texture(2048, 1024, (context) => {
    const { width, height } = context.canvas;
    context.fillStyle = style.backgroundColor;
    context.fillRect(0, 0, width, height);
    context.fillStyle = style.borderTopColor;
    context.strokeStyle = style.color;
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
      context.globalAlpha = 0.4;
      context.stroke();
      context.globalAlpha = 1;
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

export function marker(style: GlobeColours, active: boolean) {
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
