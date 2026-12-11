import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#202326",
        sidebar: "#171a1d",
        panel: "#262a2e",
        panelHover: "#2d3238",
        borderSubtle: "#32373d",
        textPrimary: "#e5e7eb",
        textMuted: "#9ca3af",
        accentPurple: "#7c3aed",
        accentGreen: "#16a34a",
        accentOrange: "#ea580c"
      }
    }
  },
  plugins: []
};
export default config;
