/** Small repeating patterns, drawn once in the browser. They only vary brightness around white; colours come from the mesh. */
import { CanvasTexture, RepeatWrapping, SRGBColorSpace } from "three";
import { randomFor } from "../layout/geometry.ts";

function pattern(name: string, metres: number, draw: (c: CanvasRenderingContext2D, size: number, random: () => number) => void): CanvasTexture {
  const size = 512;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const context = canvas.getContext("2d");
  if (context) draw(context, size, randomFor(name));
  const texture = new CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 8;
  texture.repeat.set(1 / metres, 1 / metres);
  return texture;
}
const grey = (v: number) => `rgb(${v},${v},${v})`;

function speckle(c: CanvasRenderingContext2D, size: number, random: () => number, count: number, low: number, high: number, radius: number) {
  for (let i = 0; i < count; i += 1) {
    c.globalAlpha = 0.25 + random() * 0.35;
    c.fillStyle = grey(low + random() * (high - low));
    const [x, y, r] = [random() * size, random() * size, 0.6 + random() * radius];
    for (const dx of [-size, 0, size]) for (const dy of [-size, 0, size]) c.fillRect(x + dx, y + dy, r, r);
  }
  c.globalAlpha = 1;
}

function stones(c: CanvasRenderingContext2D, size: number, random: () => number, w: number, h: number, spread: number, joint: string) {
  c.fillStyle = joint;
  c.fillRect(0, 0, size, size);
  for (let row = 0; row * h < size; row += 1) {
    for (let x = row % 2 ? -w / 2 : 0; x < size; x += w) {
      c.fillStyle = grey(255 - random() * spread);
      c.fillRect(x + 1, row * h + 1, w - 2, h - 2);
      if (x < 0) c.fillRect(size + x + 1, row * h + 1, w - 2, h - 2);
    }
  }
}

export const patterns = {
  asphalt: () => pattern("asphalt", 9, (c, s, r) => {
    c.fillStyle = grey(236);
    c.fillRect(0, 0, s, s);
    speckle(c, s, r, 9000, 170, 255, 2.2);
  }),
  paving: () => pattern("paving", 4.8, (c, s, r) => {
    stones(c, s, r, 64, 32, 22, grey(206));
    speckle(c, s, r, 1500, 190, 255, 1.6);
  }),
  plaza: () => pattern("plaza", 5.6, (c, s, r) => {
    stones(c, s, r, 32, 32, 26, grey(204));
    speckle(c, s, r, 1200, 180, 255, 1.6);
  }),
  grass: () => pattern("grass", 14, (c, s, r) => {
    c.fillStyle = grey(222);
    c.fillRect(0, 0, s, s);
    speckle(c, s, r, 26000, 150, 255, 3.2);
  }),
};
