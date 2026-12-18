// Where on the ground it is night, for the shading on the world map.

const radians = (degrees: number) => (degrees * Math.PI) / 180;
const degrees = (value: number) => (value * 180) / Math.PI;

/**
 * The outline of the night side of the Earth as [longitude, latitude]
 * points, for a flat map from -180 to 180 degrees.
 *
 * `sunLat` and `sunLon` say where the sun stands straight overhead. On the
 * edge of the night the sun is on the horizon, which gives for every
 * longitude one latitude: tan(latitude) = -cos(longitude - sunLon) / tan(sunLat).
 */
export function nightOutline(sunLat: number, sunLon: number): [number, number][] {
  // At an equinox the edge runs through both poles and the formula has no
  // answer. A hundredth of a degree to the side cannot be seen on the map.
  const sun = Math.abs(sunLat) < 0.01 ? (sunLat < 0 ? -0.01 : 0.01) : sunLat;
  const edge: [number, number][] = [];
  for (let longitude = -180; longitude <= 180; longitude += 2) {
    const latitude = degrees(Math.atan(-Math.cos(radians(longitude - sunLon)) / Math.tan(radians(sun))));
    edge.push([longitude, latitude]);
  }
  // The pole that points away from the sun has night all day.
  const darkPole = sun > 0 ? -90 : 90;
  return [...edge, [180, darkPole], [-180, darkPole]];
}
