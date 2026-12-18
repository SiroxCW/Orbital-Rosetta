import { useEffect, useMemo, useState } from "react";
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
