import type { Metadata, Viewport } from 'next';
import localFont from 'next/font/local';

import { Providers } from './providers';
import './globals.css';

// v4 (D248): an editorial serif for headings and titles, a clean sans for everything else.
// Kept in the repo (latin, variable weight 400 to 700) so a build never has to download them.
const playfair = localFont({
  src: './fonts/playfair-display-latin-var.woff2',
  weight: '400 700',
  style: 'normal',
  variable: '--font-playfair',
  display: 'swap',
});
const inter = localFont({
  src: './fonts/inter-latin-var.woff2',
  weight: '400 700',
  style: 'normal',
  variable: '--font-inter',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'Curo',
  description: 'Know what to make next, make it, and test it before you post.',
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: '#F8F8FC',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${playfair.variable} ${inter.variable}`}>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
