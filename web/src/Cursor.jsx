import { useEffect, useRef } from "react";

/* A playhead that follows the pointer and widens over anything that can be pressed. */
export default function Cursor() {
  const ref = useRef(null);
  useEffect(() => {
    if (!matchMedia("(pointer: fine)").matches) return;
    const el = ref.current;
    document.documentElement.classList.add("own-cursor");
    const move = (e) => {
      el.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`;
      el.dataset.on = e.target.closest?.("button, a, label, summary, [role=button]") ? "press"
        : e.target.closest?.("textarea, input[type=text], pre") ? "text" : "";
      el.style.opacity = 1;
    };
    const leave = () => (el.style.opacity = 0);
    addEventListener("pointermove", move);
    document.documentElement.addEventListener("pointerleave", leave);
    return () => {
      removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
      document.documentElement.classList.remove("own-cursor");
    };
  }, []);
  return <div ref={ref} className="cursor" aria-hidden="true"><i /></div>;
}
