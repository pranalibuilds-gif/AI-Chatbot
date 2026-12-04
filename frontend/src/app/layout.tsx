import type { Metadata } from "next";
import Script from "next/script";
import "./globals.css";

export const metadata: Metadata = {
  title: "Morrow — Your AI workspace",
  description: "A thoughtful workspace for conversations with AI.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <Script id="theme-bootstrap" strategy="beforeInteractive">
          {`try{var u=localStorage.getItem("ai-chat:last-user");var p=u&&localStorage.getItem("ai-chat:preferences:"+u);var t=p?JSON.parse(p).theme:"system";document.documentElement.classList.toggle("dark",t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches));}catch{}`}
        </Script>
      </head>
      <body>{children}</body>
    </html>
  );
}
