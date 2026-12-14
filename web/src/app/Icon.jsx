import React from 'react';

const paths = {
  factory: 'm3 9 9-6 9 6v10l-9 3-9-3V9Zm0 0 9 4 9-4m-9 4v9',
  play: 'm8 5 11 7-11 7V5Z',
  cases: 'M3 7V5h7l2 2h9v12H3V7Z',
  search: 'M15.5 15.5 21 21M18 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
  user: 'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 8 0 0 1 16 0',
  pin: 'M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 0 1 14 0Zm-5 0a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z',
  focus: 'M3 9V4h5m8 0h5v5m0 6v5h-5m-8 0H3v-5',
  arrow: 'm9 5 7 7-7 7',
  layers: 'm3 8 9-5 9 5-9 5-9-5Zm0 5 9 5 9-5m-18 5 9 5 9-5',
  manuals: 'M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5a2.5 2.5 0 0 0-2.5 2.5V5.5Zm0 0V19a2 2 0 0 0 2 2h14',
  chat: 'M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10Z',
  report: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6Zm0 0v6h6M8 13h8M8 17h5',
};
export function Icon({name, size = 18}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}
