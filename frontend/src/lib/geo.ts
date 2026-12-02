export const AIRPORTS: Record<string, { city: string; lat: number; lon: number }> = {
  BOM: { city: 'Mumbai', lat: 19.09, lon: 72.87 },
  DEL: { city: 'Delhi', lat: 28.56, lon: 77.1 },
  BLR: { city: 'Bengaluru', lat: 13.2, lon: 77.71 },
  HYD: { city: 'Hyderabad', lat: 17.24, lon: 78.43 },
  MAA: { city: 'Chennai', lat: 12.99, lon: 80.17 },
  CCU: { city: 'Kolkata', lat: 22.65, lon: 88.45 },
  DXB: { city: 'Dubai', lat: 25.25, lon: 55.36 },
  AUH: { city: 'Abu Dhabi', lat: 24.43, lon: 54.65 },
  DOH: { city: 'Doha', lat: 25.27, lon: 51.61 },
  LHR: { city: 'London', lat: 51.47, lon: -0.45 },
  CDG: { city: 'Paris', lat: 49.01, lon: 2.55 },
  FRA: { city: 'Frankfurt', lat: 50.04, lon: 8.56 },
  SIN: { city: 'Singapore', lat: 1.36, lon: 103.99 },
  BKK: { city: 'Bangkok', lat: 13.69, lon: 100.75 },
  KUL: { city: 'Kuala Lumpur', lat: 2.75, lon: 101.71 },
  JFK: { city: 'New York', lat: 40.64, lon: -73.78 },
  SFO: { city: 'San Francisco', lat: 37.62, lon: -122.38 },
  SYD: { city: 'Sydney', lat: -33.94, lon: 151.18 },
  HKG: { city: 'Hong Kong', lat: 22.31, lon: 113.92 },
  NRT: { city: 'Tokyo', lat: 35.77, lon: 140.39 },
};

export const AIRLINES: Record<string, { name: string; color: string }> = {
  EK: { name: 'Emirates', color: '#d71a21' },
  AI: { name: 'Air India', color: '#e2231a' },
  '6E': { name: 'IndiGo', color: '#1d3d8f' },
  QR: { name: 'Qatar Airways', color: '#5c0632' },
  BA: { name: 'British Airways', color: '#2a5caa' },
  SQ: { name: 'Singapore Airlines', color: '#f2a900' },
  LH: { name: 'Lufthansa', color: '#05164d' },
  EY: { name: 'Etihad', color: '#bd8b13' },
  UK: { name: 'Vistara', color: '#5f2a62' },
  CX: { name: 'Cathay Pacific', color: '#006564' },
};

export const VIEW = { lon0: -92, lon1: 162, lat0: 60, lat1: -44 };

/** Equirectangular projection cropped to the operating region. */
export function project(lat: number, lon: number, w: number, h: number) {
  const { lon0, lon1, lat0, lat1 } = VIEW;
  const x = ((lon - lon0) / (lon1 - lon0)) * w;
  const y = ((lat0 - lat) / (lat0 - lat1)) * h;
  return { x, y };
}

/** Quadratic arc path between two points, bulging "up" proportional to distance. */
export function arcPath(a: { x: number; y: number }, b: { x: number; y: number }) {
  const mx = (a.x + b.x) / 2;
  const my = (a.y + b.y) / 2;
  const d = Math.hypot(b.x - a.x, b.y - a.y);
  return `M${a.x.toFixed(1)},${a.y.toFixed(1)} Q${mx.toFixed(1)},${(my - d * 0.28).toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`;
}
