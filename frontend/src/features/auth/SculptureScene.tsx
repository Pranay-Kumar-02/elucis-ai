import { Component, lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";

import darkStill from "@/assets/sign-in-sculpture-dark.webp";
import lightStill from "@/assets/sign-in-sculpture-light.webp";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

const Sculpture = lazy(() => import("@/features/auth/sculpture/Sculpture"));

const WIDE = "(min-width: 1024px)";
const REDUCED = "(prefers-reduced-motion: reduce)";

/** A graphics card that can draw the scene smoothly; software rendering does not count. */
function hasWebGL(): boolean {
  try {
    const gl = document
      .createElement("canvas")
      .getContext("webgl2", { failIfMajorPerformanceCaveat: true });
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return gl !== null;
  } catch {
    return false;
  }
}

/** How long the page must be quiet before the 3D scene starts, in milliseconds. */
const QUIET = 900;

/**
 * True once the still is on screen and the person has paused, on a wide screen that allows
 * motion and can draw 3D. Setting up a graphics context can hold the page for a moment, so it
 * must not land before the first paint or in the middle of typing a password.
 */
function useLiveScene(painted: boolean): boolean {
  const [live, setLive] = useState(false);
  useEffect(() => {
    if (!painted) return;
    const wide = window.matchMedia(WIDE);
    const reduced = window.matchMedia(REDUCED);
    let timer: number | undefined;
    let started = false;
    const wait = () => {
      window.clearTimeout(timer);
      if (started || !wide.matches || reduced.matches) return;
      timer = window.setTimeout(() => {
        started = true;
        setLive(hasWebGL());
      }, QUIET);
    };
    const changed = () => {
      started = false;
      if (!wide.matches || reduced.matches) setLive(false);
      wait();
    };
    wait();
    wide.addEventListener("change", changed);
    reduced.addEventListener("change", changed);
    window.addEventListener("keydown", wait);
    window.addEventListener("pointerdown", wait);
    return () => {
      window.clearTimeout(timer);
      wide.removeEventListener("change", changed);
      reduced.removeEventListener("change", changed);
      window.removeEventListener("keydown", wait);
      window.removeEventListener("pointerdown", wait);
    };
  }, [painted]);
  return live;
}

/** If the 3D code cannot load or draw, the still image simply stays. */
class StillOnError extends Component<{ children: ReactNode; onError: () => void }> {
  override state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  override componentDidCatch() {
    this.props.onError();
  }
  override render() {
    return this.state.failed ? null : this.props.children;
  }
}

/**
 * The picture beside the sign-in form. A rendered still shows at once and is all that phones,
 * reduced motion and machines without WebGL get; elsewhere the live scene fades in over it.
 * With `still`, the page never starts 3D: setting it up can block the page for a second or more.
 * Decorative, so hidden from assistive technology.
 */
export function SculptureScene({
  className,
  still = false,
}: {
  className?: string;
  still?: boolean;
}) {
  const [painted, setPainted] = useState(false);
  const live = useLiveScene(painted && !still);
  const [drawn, setDrawn] = useState(false);
  const [lost, setLost] = useState(false);
  const [visible, setVisible] = useState(true);
  const [awake, setAwake] = useState(true);
  const theme = useTheme();
  const box = useRef<HTMLDivElement>(null);
  const showing = live && drawn && !lost;

  useEffect(() => {
    if (!box.current || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      setVisible(entry?.isIntersecting ?? true);
    });
    observer.observe(box.current);
    return () => {
      observer.disconnect();
    };
  }, []);

  useEffect(() => {
    const changed = () => {
      setAwake(!document.hidden);
    };
    document.addEventListener("visibilitychange", changed);
    return () => {
      document.removeEventListener("visibilitychange", changed);
    };
  }, []);

  return (
    <div ref={box} aria-hidden className={cn("relative aspect-square", className)}>
      <img
        src={theme === "dark" ? darkStill : lightStill}
        alt=""
        width={1100}
        height={1100}
        data-testid="sculpture-still"
        onLoad={() => {
          setPainted(true);
        }}
        className={cn(
          "size-full object-contain transition-opacity duration-700",
          showing && "opacity-0",
        )}
      />
      {live && !lost && (
        <div
          data-testid="sculpture-live"
          className={cn(
            "absolute inset-0 transition-opacity duration-700",
            !showing && "opacity-0",
          )}
        >
          <StillOnError
            onError={() => {
              setLost(true);
            }}
          >
            <Suspense fallback={null}>
              <Sculpture
                theme={theme}
                active={visible && awake}
                onReady={() => {
                  setDrawn(true);
                }}
                onLost={() => {
                  setLost(true);
                }}
              />
            </Suspense>
          </StillOnError>
        </div>
      )}
    </div>
  );
}
