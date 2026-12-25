import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import './globals.css';

export const metadata: Metadata = {
  title: 'HTF Trading Suite — Multi-Timeframe Confluence Dashboard',
  description:
    'Anti-repaint higher-timeframe confluence engine: nine-factor scoring, ATR backtests and trade analytics.',
  applicationName: 'HTF Trading Suite',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-ink-950 text-slate-100 antialiased">{children}</body>
    </html>
  );
}
