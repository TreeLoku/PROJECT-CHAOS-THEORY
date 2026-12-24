/**
 * The seam between the city (this folder) and the people (`people/`). docs/WORLD_3D.md explains the idea:
 * the backend says who is where, why and when; the browser knows what a place looks like and how to walk there.
 *
 * 1 unit is 1 metre, y is up, the ground is y = 0. A heading of 0 faces +z and turns towards +x.
 */

/** Virtual hours since the start of the world, with a fraction. Hour N to N+1 shows what tick N recorded. */
export type Hours = number;

/** `property:12`, `supplier:3`, `arcade:1`, `park:1`, `bank`, `city_hall`, `home:40`, `home:ceo:2`. */
export type PlaceId = string;

export type Point = readonly [x: number, z: number];

export interface Spot {
  at: Point;
  heading: number;
}

export interface Place {
  id: PlaceId;
  regionId: number;
  /** On the pavement in front of the entrance. The heading looks at the door. */
  door: Spot;
  /** Where people can stand outside, away from the walking line. */
  standing: readonly Spot[];
  /** Benches nearby; the seat is 0.45 m high. The heading looks the way a sitting person faces. */
  seats: readonly Spot[];
  /** Centre of the building and the height of its roof, for cameras and labels. */
  centre: Point;
  height: number;
  /** Only of a park: the way round it, from the door back to the door. */
  loop?: readonly Point[];
}

export interface Leg {
  /** A ride is by car: the city draws the car, the person is hidden. */
  mode: "walk" | "ride";
  points: readonly Point[];
  length: number;
}

export interface Route {
  legs: readonly Leg[];
  length: number;
}

export interface WorldMap {
  place(id: PlaceId): Place | null;
  /** Stable for the same pair. Null when either place is unknown. */
  route(from: PlaceId, to: PlaceId): Route | null;
}

/** Read inside useFrame; never causes a render. */
export type Clock = () => Hours;

export type Selection =
  | { type: "ceo"; id: number }
  | { type: "resident"; id: number }
  | { type: "place"; id: PlaceId }
  | { type: "delivery"; id: number };

export type FollowMode = "close" | "cinematic";

export interface Pose {
  x: number;
  z: number;
  heading: number;
  /** Metres per real second, for the camera and the gait. */
  speed: number;
  state: "walk" | "ride" | "still" | "inside";
}

/** One colour per CEO. Their company's awnings, signs and vans use the same one. */
export const SIGNATURE: Record<string, string> = {
  Marcus: "#c8322b",
  Sophia: "#0f8a80",
  Alex: "#e0a320",
  Victor: "#8c1f38",
  Isabella: "#23457f",
  Daniel: "#e8832a",
  Elena: "#cb7280",
  Oliver: "#2f7d43",
  Victoria: "#6a3a9a",
  Ethan: "#56677a",
  Charlotte: "#e0409a",
  Adrian: "#b2cf2f",
};

export const signature = (ceoName: string): string => SIGNATURE[ceoName] ?? "#98a3ac";
