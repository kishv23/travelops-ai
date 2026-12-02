/** Hand-simplified continent outlines (lon, lat) used to render a dotted world map.
 * Coarse on purpose: the map is a backdrop for live routes, not a cartographic product. */
const LAND: [number, number][][] = [
  // North America
  [[-168, 66], [-140, 70], [-95, 72], [-80, 63], [-62, 60], [-55, 50], [-66, 44], [-75, 35], [-81, 25], [-97, 26], [-105, 20], [-95, 16], [-83, 9], [-78, 8], [-90, 14], [-105, 22], [-115, 30], [-124, 40], [-125, 49], [-135, 58], [-150, 60], [-165, 60]],
  // Greenland
  [[-55, 82], [-20, 82], [-20, 70], [-45, 60], [-55, 68]],
  // South America
  [[-80, 9], [-60, 11], [-50, 0], [-35, -6], [-40, -22], [-58, -38], [-68, -55], [-75, -50], [-72, -30], [-81, -5]],
  // Eurasia
  [[-10, 36], [-9, 43], [-2, 48], [-5, 58], [5, 62], [15, 69], [30, 71], [60, 70], [80, 73], [110, 76], [140, 72], [180, 68], [180, 62], [160, 58], [140, 52], [130, 42], [122, 40], [121, 31], [118, 24], [108, 21], [106, 11], [100, 13], [103, 1], [98, 8], [94, 16], [90, 22], [80, 15], [77, 8], [73, 17], [67, 25], [57, 25], [56, 26], [50, 30], [48, 29], [55, 23], [59, 22], [52, 16], [43, 12], [39, 20], [35, 28], [34, 31], [36, 36], [28, 36], [26, 40], [23, 36], [20, 40], [15, 38], [12, 44], [9, 44], [3, 43], [-5, 36]],
  // Africa
  [[-17, 21], [-17, 14], [-8, 5], [5, 5], [9, 4], [12, -5], [13, -17], [18, -34], [26, -34], [33, -26], [40, -15], [40, -3], [51, 11], [43, 12], [37, 22], [33, 31], [20, 32], [10, 37], [-6, 36]],
  // Australia
  [[114, -22], [122, -17], [130, -12], [137, -12], [142, -11], [146, -19], [153, -26], [150, -37], [141, -38], [131, -31], [115, -34]],
  // Japan
  [[130, 31], [141, 35], [142, 42], [140, 41], [135, 34]],
  // Great Britain
  [[-6, 50], [2, 51], [0, 54], [-3, 59], [-6, 57]],
  // Sumatra, Borneo, Java
  [[95, 5], [106, -6], [100, -1]],
  [[109, 1], [119, 6], [117, -4], [110, -3]],
  [[105, -6], [115, -8], [112, -7]],
  // Madagascar, New Zealand, Sri Lanka
  [[44, -25], [50, -15], [48, -25]],
  [[166, -46], [178, -37], [174, -41]],
  [[80, 9], [82, 7], [80, 6]],
];

function inside(lon: number, lat: number, poly: [number, number][]) {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}

/** Grid of land points inside the given lon/lat window. */
export function landDots(lon0: number, lon1: number, lat0: number, lat1: number, step = 2.2): [number, number][] {
  const out: [number, number][] = [];
  for (let lat = lat0; lat >= lat1; lat -= step) {
    for (let lon = lon0; lon <= lon1; lon += step) {
      if (LAND.some((p) => inside(lon, lat, p))) out.push([lon, lat]);
    }
  }
  return out;
}
