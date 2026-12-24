/** One harbour town, five quarters. Walls are muted so that company colours and people stand out. */
export interface Style {
  walls: readonly string[];
  roofs: readonly string[];
  trim: string;
  frames: string;
  doors: readonly string[];
  /** How roofs end: a gable to the street, a ridge along the street, one slope, or flat with a parapet. */
  roof: "gable" | "ridge" | "shed" | "flat";
  pitch: number;
}

export const STYLES: Record<string, Style> = {
  // Merchants' houses on the harbour: tall, plastered, gables to the street.
  solhaven: {
    walls: ["#e6dccb", "#d6bd9e", "#bf8f7c", "#ece7dd", "#b4c1c0", "#dccfae"], roofs: ["#4b4f55", "#8f4b38", "#565a5e"],
    trim: "#f3eee4", frames: "#f3eee4", doors: ["#27434d", "#7b2d28", "#2f4b3a", "#38322e"], roof: "gable", pitch: 0.95,
  },
  // The university valley: pale timber, lots of glass, green roofs.
  kessler: {
    walls: ["#cdb693", "#d9d6cf", "#b89c78", "#e4e2dc", "#a9b1ad"], roofs: ["#6f7f56", "#59636a", "#7d8a63"],
    trim: "#4c4a46", frames: "#3b3f42", doors: ["#3b3f42", "#8a6a45"], roof: "flat", pitch: 0,
  },
  // Foundry town: red and brown brick, steel windows.
  ironvale: {
    walls: ["#8d4a39", "#7a4336", "#9c5a43", "#6b4a40", "#a56a4e"], roofs: ["#43474b", "#54443d", "#3c4145"],
    trim: "#c9b9a2", frames: "#2e3336", doors: ["#2c4a42", "#3a3f43", "#6e2f27"], roof: "ridge", pitch: 0.7,
  },
  // Market town in the plains: whitewash, ochre and red tiles.
  meridia: {
    walls: ["#f0e6d2", "#e3c58e", "#e8d8bd", "#d6a877", "#f3eee2"], roofs: ["#a4553a", "#b5653f", "#8e4a35"],
    trim: "#fbf6ea", frames: "#5d7468", doors: ["#3f6b5c", "#7a4a2c", "#38586b"], roof: "ridge", pitch: 0.85,
  },
  // Up north: tarred and red-painted boards, steep roofs.
  northreach: {
    walls: ["#7d3329", "#34383a", "#8f8a7c", "#4a4f4d", "#a3967c"], roofs: ["#3a3d40", "#6b7350", "#474441"],
    trim: "#e9e4d6", frames: "#e9e4d6", doors: ["#c79a3f", "#e9e4d6", "#36525c"], roof: "gable", pitch: 1.15,
  },
};
export const styleOf = (key: string): Style => STYLES[key] ?? STYLES.solhaven!;

export const GROUND = {
  asphalt: "#5b5e60", kerb: "#b5b0a4", paving: "#b3ada2", yard: "#a39b8d", grass: "#71824a", plaza: "#c4b9a5", brick: "#a5806b",
  marking: "#d9d5c8", quay: "#8b8578", soil: "#6a5a45",
};
export const GLASS = "#33434c";
export const VACANT = "#8a8d8c";
