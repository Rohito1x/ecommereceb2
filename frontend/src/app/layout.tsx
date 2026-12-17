import type { Metadata, Viewport } from "next";
import { Noto_Sans, Noto_Sans_Devanagari } from "next/font/google";

import { Shell } from "@/components/Layout";

import "./globals.css";

const notoSans = Noto_Sans({
  subsets: ["latin"],
  variable: "--font-noto-sans",
  display: "swap",
});

const notoDevanagari = Noto_Sans_Devanagari({
  subsets: ["devanagari"],
  variable: "--font-noto-devanagari",
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "Himagiri", template: "%s · Himagiri" },
  description:
    "B2B trade corridor, shared-cargo LTL logistics and credit-data console for Nepal's Birgunj–Kathmandu corridor.",
  applicationName: "Himagiri",
  manifest: "/manifest.json",
};

export const viewport: Viewport = {
  themeColor: "#c8402a",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${notoSans.variable} ${notoDevanagari.variable} h-full`}
    >
      <body className="flex min-h-full flex-col">
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
