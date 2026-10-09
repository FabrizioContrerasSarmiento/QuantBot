import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        ink: "#080b12",
        panel: "#101621",
        line: "#202b3c",
        accent: "#8b5cf6",
      },
    },
  },
  plugins: [],
};

export default config;
