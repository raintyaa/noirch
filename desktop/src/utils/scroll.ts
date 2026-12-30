import { type RefObject, useEffect } from "react";

/**
 * Attaches a non-passive native wheel listener so preventDefault() is honored
 * by Chromium/WebView2 (React JSX onWheel listeners are passive by default).
 */
export function useContainWheelScroll(
  ref: RefObject<HTMLElement | null>,
  enabled: boolean = true,
): void {
  useEffect(() => {
    const el = ref.current;
    if (!el || !enabled) {
      return;
    }

    const handleWheel = (event: WheelEvent) => {
      event.stopPropagation();
      const maxScroll = el.scrollHeight - el.clientHeight;
      if (maxScroll <= 1) {
        event.preventDefault();
        return;
      }
      const atTop = event.deltaY < 0 && el.scrollTop <= 0;
      const atBottom = event.deltaY > 0 && el.scrollTop >= maxScroll - 1;
      if (atTop || atBottom) {
        event.preventDefault();
      }
    };

    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => {
      el.removeEventListener("wheel", handleWheel);
    };
  }, [ref, enabled]);
}

/**
 * Prevents wheel events directly on a modal backdrop from scrolling content behind it.
 */
export function useStopBackdropWheel(
  ref: RefObject<HTMLElement | null>,
  enabled: boolean = true,
): void {
  useEffect(() => {
    const el = ref.current;
    if (!el || !enabled) {
      return;
    }

    const handleWheel = (event: WheelEvent) => {
      if (event.target === el) {
        event.preventDefault();
        event.stopPropagation();
      }
    };

    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => {
      el.removeEventListener("wheel", handleWheel);
    };
  }, [ref, enabled]);
}
