/** @type {import('tailwindcss').Config} */
const c = (v) => `hsl(var(--${v}) / <alpha-value>)`;

export default {
  darkMode: ["class", '[data-theme="dark"]'],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        border: c("border"),
        "border-strong": c("border-strong"),
        ring: c("ring"),
        background: c("background"),
        surface: c("surface"),
        elevated: c("elevated"),
        foreground: c("foreground"),
        muted: { DEFAULT: c("muted"), foreground: c("muted-foreground") },
        primary: { DEFAULT: c("primary"), foreground: c("primary-foreground") },
        secondary: { DEFAULT: c("secondary"), foreground: c("secondary-foreground") },
        card: { DEFAULT: c("card"), foreground: c("card-foreground") },
        danger: c("danger"),
        warn: c("warn"),
        ok: c("ok"),
        info: c("info"),
        accent: c("accent"),
      },
      fontFamily: { sans: ['"Inter Variable"', "Inter", "ui-sans-serif", "system-ui", "sans-serif"] },
      fontSize: { "2xs": ["0.6875rem", { lineHeight: "1rem" }] },
      borderRadius: { lg: "var(--radius)", md: "calc(var(--radius) - 2px)", sm: "calc(var(--radius) - 4px)" },
      keyframes: {
        "slide-in": { from: { transform: "translateY(-4px)", opacity: "0" }, to: { transform: "none", opacity: "1" } },
        pulse2: { "0%,100%": { opacity: "1" }, "50%": { opacity: ".45" } },
        float: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-6px)" } },
      },
      animation: { "slide-in": "slide-in 180ms ease-out", pulse2: "pulse2 2s ease-in-out infinite", float: "float 6s ease-in-out infinite" },
    },
  },
  plugins: [],
};
