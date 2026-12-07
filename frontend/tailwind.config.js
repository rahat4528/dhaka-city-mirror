/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        cmd: {
          bg: "#060a12",
          panel: "#0c1322",
          card: "#111b2e",
          border: "#1e2e4a",
          accent: "#38bdf8",
          danger: "#ef4444",
          warn: "#f59e0b",
          ok: "#10b981",
        },
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
