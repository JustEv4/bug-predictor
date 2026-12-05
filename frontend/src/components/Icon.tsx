import type { ReactNode, SVGProps } from 'react';

const paths: Record<string, ReactNode> = {
  grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></>,
  file: <><path d="M7 3.75h7l4.25 4.5v12A1.75 1.75 0 0 1 16.5 22h-9A1.75 1.75 0 0 1 5.75 20.25v-14A2.5 2.5 0 0 1 8.25 3.75Z"/><path d="M14 4v5h4.5M9 13h6M9 16.5h6"/></>,
  clock: <><circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/></>,
  chart: <><path d="M4 19.5h16M6.5 16v-5M12 16V6M17.5 16v-8"/><circle cx="6.5" cy="9.5" r="1"/><circle cx="12" cy="4.5" r="1"/><circle cx="17.5" cy="6.5" r="1"/></>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.1.9-1.5 2.6-1.4-.6a7.5 7.5 0 0 1-1.7 1l-.2 1.5h-3l-.2-1.5a7.5 7.5 0 0 1-1.7-1l-1.4.6L8 16l1.1-.9a7.4 7.4 0 0 1 0-2l-1.1-.9 1.5-2.6 1.4.6a7.5 7.5 0 0 1 1.7-1l.2-1.5h3l.2 1.5a7.5 7.5 0 0 1 1.7 1l1.4-.6 1.5 2.6-1.1.9a7.4 7.4 0 0 1 0 2Z" transform="translate(-1 -1) scale(.95)"/></>,
  upload: <><path d="M12 15V4M8 8l4-4 4 4M4 15v4.25c0 .97.78 1.75 1.75 1.75h12.5c.97 0 1.75-.78 1.75-1.75V15"/></>,
  arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
  moon: <path d="M20.5 15.5A8.5 8.5 0 0 1 8.5 3.6 8.7 8.7 0 1 0 20.5 15.5Z"/>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></>,
  chevron: <path d="m8 10 4 4 4-4"/>,
  check: <path d="m5 12 4 4L19 6"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  search: <><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></>,
};

export function Icon({ name, size = 18, ...props }: SVGProps<SVGSVGElement> & { name: keyof typeof paths; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name]}</svg>;
}
