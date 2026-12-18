import { useEffect, useMemo, useRef, useState } from "react";
import { degreesLat, degreesLong } from "satellite.js";

import EarthScene from "../shared/EarthScene";
import type { Satellite } from "../shared/api";
import { Button } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { formatCount, formatUtc, formatValue } from "../shared/format";
import { FORECAST_MINUTES, forecast, forecastTime, positions } from "./positions";

interface GlobeProps {
  satellites: Satellite[];
  selected: number;
  select: (norad: number) => void;
}

export default function Globe({ satellites, selected, select }: GlobeProps) {
  const [start, setStart] = useState(() => new Date());
  const [minutes, setMinutes] = useState(0);
  const [playing, setPlaying] = useState(false);
  const playFrom = useRef(0);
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
    const startTime = performance.now();
    let id: number;
    let last = -Infinity;
    function tick(now: number) {
      // Keep the 120× forecast tied to elapsed time without propagating every display frame.
      if (now - last >= 32) {
        last = now;
        const next = Math.min(FORECAST_MINUTES, playFrom.current + Math.max(0, now - startTime) / 500);
        setMinutes(next);
        if (next === FORECAST_MINUTES) {
          setPlaying(false);
          return;
        }
      }
      id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [playing]);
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
      <div className="earth-view mx-auto aspect-square w-full max-w-[min(53vh,34rem)]">
        <EarthScene dots={dots} selected={selected} select={select} center={center} track={track} />
      </div>
      <figcaption className="space-y-3 text-sm text-muted">
        {current ? (
          <dl className="grid grid-cols-3 divide-x divide-line border-y border-line py-3 tabular-nums">
            <div><dt>Latitude</dt><dd className="text-ink">{formatValue(degreesLat(current.latitude))}°</dd></div>
            <div><dt>Longitude</dt><dd className="text-ink">{formatValue(degreesLong(current.longitude))}°</dd></div>
            <div><dt>Altitude</dt><dd className="text-ink">{formatCount(Math.round(current.height))} km</dd></div>
          </dl>
        ) : <p>No orbit position available for this satellite.</p>}
        <p className="text-xs">Orbit estimates · Drag to rotate or select a dot</p>
        <label className="mt-3 block">
          <span className="flex justify-between font-mono text-xs">
            <span>Forecast · +{Math.floor(minutes)} min {Math.floor((minutes % 1) * 60)} s</span>
            <span>+{FORECAST_MINUTES} min</span>
          </span>
          <input type="range" min={0} max={FORECAST_MINUTES} step={0.01} value={minutes}
            aria-valuetext={`${formatValue(minutes)} minutes ahead`} className="h-6 w-full cursor-pointer accent-accent"
            onChange={(event) => {
              setPlaying(false);
              setMinutes(event.target.valueAsNumber);
            }}
          />
        </label>
        <div className="flex flex-wrap justify-center gap-2">
          <Button onClick={() => {
            playFrom.current = minutes >= FORECAST_MINUTES ? 0 : minutes;
            setPlaying(!playing);
          }}>{playing ? "Pause" : minutes === FORECAST_MINUTES ? "Replay" : "Play forecast"}</Button>
          <Button disabled={live} onClick={() => { setPlaying(false); setMinutes(0); }}>Back to now</Button>
          <Button disabled={!current} onClick={() => setCenter(center + 1)}>Recenter</Button>
        </div>
      </figcaption>
    </figure>
  );
}
