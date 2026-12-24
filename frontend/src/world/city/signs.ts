/** All lettering in the city comes from one texture, drawn with the dashboard's own typeface. */
import { BufferGeometry, CanvasTexture, Float32BufferAttribute, SRGBColorSpace } from "three";
import type { Sign } from "./buildings.ts";

const SIZE = 2048;
const ROW = 64;
const FONT = "\"Archivo Variable\", system-ui, sans-serif";

export function drawSigns(signs: readonly Sign[]): { geometry: BufferGeometry; texture: CanvasTexture } {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = SIZE;
  const c = canvas.getContext("2d");
  const slots = new Map<string, { u0: number; u1: number; v0: number; v1: number; ratio: number }>();
  let [x, y] = [0, 0];
  if (c) {
    c.textBaseline = "middle";
    c.textAlign = "center";
    c.font = `700 40px ${FONT}`;
    for (const s of signs) {
      const key = `${s.text}|${s.board}|${s.ink}`;
      if (slots.has(key)) continue;
      const width = Math.min(1000, Math.ceil(c.measureText(s.text).width) + 28);
      if (x + width > SIZE) [x, y] = [0, y + ROW];
      if (y + ROW > SIZE) break;
      c.fillStyle = s.board;
      c.fillRect(x, y, width, ROW);
      c.fillStyle = s.ink;
      c.fillText(s.text, x + width / 2, y + ROW / 2 + 2, width - 16);
      slots.set(key, { u0: (x + 1) / SIZE, u1: (x + width - 1) / SIZE, v0: 1 - (y + ROW - 1) / SIZE, v1: 1 - (y + 1) / SIZE, ratio: width / ROW });
      x += width;
    }
  }
  const [positions, normals, uvs]: [number[], number[], number[]] = [[], [], []];
  for (const s of signs) {
    const slot = slots.get(`${s.text}|${s.board}|${s.ink}`);
    if (!slot) continue;
    const h = Math.min(s.height, s.width / slot.ratio);
    const w = h * slot.ratio;
    const [sin, cos] = [Math.sin(s.heading), Math.cos(s.heading)];
    for (const [i, j] of [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]] as const) {
      const lx = s.x + (i - 0.5) * w;
      positions.push(s.origin[0] + lx * cos + s.z * sin, s.y + (j - 0.5) * h, s.origin[1] - lx * sin + s.z * cos);
      normals.push(sin, 0, cos);
      uvs.push(i ? slot.u1 : slot.u0, j ? slot.v1 : slot.v0);
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setAttribute("normal", new Float32BufferAttribute(normals, 3));
  geometry.setAttribute("uv", new Float32BufferAttribute(uvs, 2));
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 8;
  return { geometry, texture };
}
