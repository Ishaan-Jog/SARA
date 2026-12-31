/**
 * Approximate centres of the 16 Nanded talukas (taluka headquarters towns), for the
 * admin impact map. SARA stores taluka and locality NAMES, not GPS points, so a
 * hotspot is drawn near its taluka centre; a locality gets a small fixed offset
 * (from its name) so places in one taluka do not sit on top of each other.
 * Nothing here geocodes a citizen's address.
 */
export const TALUKA_CENTRES: Record<string, [number, number]> = {
  Nanded: [19.1383, 77.321],
  Ardhapur: [19.288, 77.374],
  Mudkhed: [19.1636, 77.5042],
  Bhokar: [19.2128, 77.6696],
  Biloli: [18.7746, 77.7262],
  Degloor: [18.548, 77.5777],
  Kandhar: [18.8811, 77.1985],
  Loha: [18.9583, 77.1214],
  Naigaon: [18.9711, 77.4822],
  Hadgaon: [19.4969, 77.6595],
  Kinwat: [19.606, 78.2008],
  Mahur: [19.8343, 77.9233],
  Dharmabad: [18.896, 77.8483],
  Umri: [19.042, 77.644],
  Himayatnagar: [19.4282, 77.874],
  Mukhed: [18.7064, 77.3706],
};

export const DISTRICT_CENTRE: [number, number] = [19.18, 77.62];
const ALIASES: Record<string, string> = { deglur: "Degloor", mahoor: "Mahur", "naigaon bazar": "Naigaon", "himayat nagar": "Himayatnagar" };

function hash(text: string): number {
  let h = 2166136261;
  for (const ch of text.toLowerCase()) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  return h >>> 0;
}

export function talukaCentre(taluka: string): [number, number] | null {
  const key = taluka.trim().toLowerCase();
  const name = ALIASES[key] ?? Object.keys(TALUKA_CENTRES).find((t) => t.toLowerCase() === key);
  return name ? TALUKA_CENTRES[name] : null;
}

/** Where to draw a hotspot, and whether that position is only approximate. */
export function placeFor(taluka: string, locality: string): { at: [number, number]; known: boolean } {
  const centre = talukaCentre(taluka);
  if (!centre) return { at: DISTRICT_CENTRE, known: false };
  const loc = locality.trim().toLowerCase();
  if (!loc || loc.startsWith(taluka.trim().toLowerCase())) return { at: centre, known: true }; // "Bhokar Town"
  const h = hash(`${taluka}|${locality}`);
  const angle = ((h % 360) * Math.PI) / 180;
  const km = 2 + ((h >> 9) % 60) / 10; // 2–8 km from the taluka centre
  const dLat = (km / 111) * Math.sin(angle);
  const dLon = (km / (111 * Math.cos((centre[0] * Math.PI) / 180))) * Math.cos(angle);
  return { at: [centre[0] + dLat, centre[1] + dLon], known: true };
}
