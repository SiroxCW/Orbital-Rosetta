// The pictures the globe of the orbit replay is made of. They are painted
// with the colours of the charts, so the globe and the flat map look alike.

import { CanvasTexture, SRGBColorSpace } from "three";

import { CHART } from "../shared/chartTheme";
import { flatLand } from "../shared/land";

function painted(width: number, height: number, paint: (context: CanvasRenderingContext2D) => void): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (context === null) {
    throw new Error("This browser cannot paint the pictures of the globe.");
  }
  paint(context);
  const picture = new CanvasTexture(canvas);
  picture.colorSpace = SRGBColorSpace;
  return picture;
}

/**
 * The Earth from 180 degrees west to 180 degrees east, as it is laid around
 * the globe. With `night` the same picture under the shade of the night.
 */
export function earthPicture(night: boolean): CanvasTexture {
  return painted(2048, 1024, (context) => {
    const { width, height } = context.canvas;
    // The day side is bright and warm, the night side almost black, so the
    // two halves of the globe are told apart at a glance.
    context.fillStyle = night ? CHART.night : CHART.axis;
    context.fillRect(0, 0, width, height);
    context.fillStyle = night ? CHART.raised : CHART.accent;
    for (const polygon of flatLand()) {
      context.beginPath();
      for (const ring of polygon) {
        ring.forEach(([longitude, latitude], index) => {
          const x = (width * (longitude + 180)) / 360;
          const y = (height * (90 - latitude)) / 180;
          if (index === 0) {
            context.moveTo(x, y);
          } else {
            context.lineTo(x, y);
          }
        });
        context.closePath();
      }
      context.fill("evenodd");
    }
  });
}

/** The satellite: a ring around a dot, with a dark edge so it stands out on land and sea. */
export function markerPicture(): CanvasTexture {
  return painted(128, 128, (context) => {
    const ring = (width: number, colour: string) => {
      context.beginPath();
      context.arc(64, 64, 44, 0, Math.PI * 2);
      context.lineWidth = width;
      context.strokeStyle = colour;
      context.stroke();
    };
    ring(18, CHART.surface);
    ring(9, CHART.ink);
    context.beginPath();
    context.arc(64, 64, 17, 0, Math.PI * 2);
    context.fillStyle = CHART.ink;
    context.fill();
  });
}

/**
 * A white disc with a black edge. A dot that takes it is round and in the
 * colour of the dot, and the edge keeps it visible on the bright land.
 */
export function dotPicture(): CanvasTexture {
  return painted(64, 64, (context) => {
    const disc = (radius: number, colour: string) => {
      context.beginPath();
      context.arc(32, 32, radius, 0, Math.PI * 2);
      context.fillStyle = colour;
      context.fill();
    };
    disc(31, "#000000");
    disc(22, "#ffffff");
  });
}
