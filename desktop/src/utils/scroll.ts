import { type RefObject, useEffect } from "react";

function findNearestScrollable(target: EventTarget | null, boundary: HTMLElement): HTMLElement {
  let node = target instanceof HTMLElement ? target : null;
  while (node && node !== boundary) {
    const canOverflow = node.scrollHeight - node.clientHeight > 1;
    if (canOverflow) {
      const overflowY = window.getComputedStyle(node).overflowY;
      if (overflowY === "auto" || overflowY === "scroll" || overflowY === "overlay" || overflowY === "") {
        return node;
      }
    }
    node = node.parentElement;
  }
  return boundary;
}

/**
 * Attaches a non-passive native wheel listener so preventDefault() is honored
 * by Chromium/WebView2 (React JSX onWheel listeners are passive by default).
 * Respects nested scrollable containers (such as Rules & Skills lists inside modals).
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
      const scrollTarget = findNearestScrollable(event.target, el);
      const maxScroll = scrollTarget.scrollHeight - scrollTarget.clientHeight;
      if (maxScroll <= 1) {
        event.preventDefault();
        return;
      }
      const atTop = event.deltaY < 0 && scrollTarget.scrollTop <= 0;
      const atBottom = event.deltaY > 0 && scrollTarget.scrollTop >= maxScroll - 1;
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
