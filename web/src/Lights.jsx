import { useState } from "react";
import { keepTheme, savedTheme } from "./theme.js";

/* A small wall switch: dark mode on or off. */
export default function Lights() {
  const [dark, setDark] = useState(() => savedTheme() === "dark");
  const flip = () => { keepTheme(dark ? "light" : "dark"); setDark(!dark); };
  return (
    <button className="lights" role="switch" aria-checked={dark} onClick={flip}>
      <i aria-hidden="true"><b /></i>
      Dark
    </button>
  );
}
