import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "QuantBot | Quantitative Trading",
  description: "QuantBot development dashboard",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
