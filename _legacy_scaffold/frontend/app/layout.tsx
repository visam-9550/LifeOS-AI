import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { title: "LifeOS AI", description: "Your intelligent personal assistant" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
