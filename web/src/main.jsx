import "@fontsource/saira-condensed/600.css";
import "@fontsource/saira-condensed/700.css";
import "@fontsource/saira/400.css";
import "@fontsource/saira/600.css";
import { MotionConfig } from "motion/react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { savedTheme, showTheme } from "./theme.js";
import "./style.css";

showTheme(savedTheme());
createRoot(document.getElementById("root")).render(
  <MotionConfig reducedMotion="user">
    <App />
  </MotionConfig>,
);
