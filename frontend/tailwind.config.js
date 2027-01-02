// Lets `bg-brand/15` work: the colours are CSS variables, so the opacity has to be mixed in.
const tint = (name) => ({ opacityValue: o }) =>
  o === undefined || String(o).startsWith("var(") ? `var(${name})` : `color-mix(in srgb, var(${name}) ${Number(o) * 100}%, transparent)`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        page: tint("--page"),
        surface: tint("--surface-1"),
        raised: tint("--surface-2"),
        hover: tint("--surface-3"),
        line: tint("--line"),
        ink: tint("--text-primary"),
        dim: tint("--text-secondary"),
        mute: tint("--text-muted"),
        brand: tint("--brand"),
        "brand-ink": tint("--brand-ink"),
        accent: tint("--series-1"),
        good: tint("--good"),
        warn: tint("--warning"),
        bad: tint("--critical"),
      },
      fontFamily: {
        sans: ['system-ui', '-apple-system', '"Segoe UI"', "sans-serif"],
      },
    },
  },
  plugins: [],
};
