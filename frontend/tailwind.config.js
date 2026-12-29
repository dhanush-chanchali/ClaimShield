/** Theme colours are CSS variables (see src/index.css), so `class="dark"` on <html> switches them all. */
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

/** Line height and headline size scale with the script; <html lang> sets the variables. */
const lineHeight = (value) => ({ lineHeight: `calc(${value} * var(--script-leading))` });
const display = (size) => [
  `calc(${size} * var(--display-scale))`,
  { lineHeight: "var(--display-leading)" },
];

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)"],
      },
      // Telugu and Hindi need more line height, and a little more size, than Latin text.
      fontSize: {
        "3xs": "var(--text-3xs)",
        "2xs": "var(--text-2xs)",
        xs: ["var(--text-xs)", lineHeight("1rem")],
        sm: ["0.875rem", lineHeight("1.25rem")],
        base: ["1rem", lineHeight("1.5rem")],
        lg: ["1.125rem", lineHeight("1.75rem")],
        "2xl": ["1.5rem", lineHeight("2rem")],
        "3xl": ["1.875rem", lineHeight("2.25rem")],
        "4xl": display("2.25rem"),
        "5xl": display("3rem"),
        "6xl": display("3.75rem"),
      },
      colors: {
        canvas: token("canvas"),
        card: token("card"),
        "card-hover": token("card-hover"),
        line: token("line"),
        ink: token("ink"),
        muted: token("muted"),
        accent: token("accent"),
        "accent-hover": token("accent-hover"),
        "accent-strong": token("accent-strong"),
        "accent-strong-hover": token("accent-strong-hover"),
        "on-accent": token("on-accent"),
      },
      boxShadow: {
        card: "var(--shadow-card)",
        raised: "var(--shadow-raised)",
        control: "var(--shadow-control)",
      },
      transitionTimingFunction: {
        out: "var(--ease-out)",
      },
    },
  },
  plugins: [],
};
