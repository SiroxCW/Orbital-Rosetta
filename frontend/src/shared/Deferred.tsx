import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

interface DeferredProps {
  children: ReactNode;
  height: number;
  id?: string;
}

/** Reserve space for expensive plots and tables. Mount once, just before they scroll into view. */
export function Deferred({ children, height, id }: DeferredProps) {
  const box = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (ready || !box.current) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setReady(true);
    }, { rootMargin: "400px" });
    observer.observe(box.current);
    return () => observer.disconnect();
  }, [ready]);
  return ready ? children : <div id={id} ref={box} style={{ height }} />;
}
