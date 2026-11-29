import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "VALORO — Everyday Gourmet",
  description: "Thoughtfully crafted sauces and pizza bases, made for everyday gourmet cooking.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-scroll-behavior="smooth">
      <body>{children}</body>
    </html>
  );
}
