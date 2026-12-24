/** What moves on the minimap. Whoever draws the people and the camera says where they are; the map asks four times a second. */
export type MinimapMarkers = { x: number; z: number; colour: string }[];
export type MinimapCamera = { x: number; z: number; heading: number } | null;

let markers: () => MinimapMarkers = () => [];
let camera: () => MinimapCamera = () => null;

export const setMinimapSource = (fn: () => MinimapMarkers): void => void (markers = fn);
export const setCameraSource = (fn: () => MinimapCamera): void => void (camera = fn);
export const readMinimap = () => ({ markers: markers(), camera: camera() });
