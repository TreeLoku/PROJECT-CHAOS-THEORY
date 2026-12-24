/** Light over Novara for every hour of the day. All values are read by the scene once per frame. */
import { BackSide, Color, MathUtils, ShaderMaterial, Vector3 } from "three";

export interface Daylight {
  sun: Vector3;
  /** Direction the shadows come from: the sun by day, the moon at night. */
  light: Vector3;
  lightColor: Color;
  lightPower: number;
  zenith: Color;
  horizon: Color;
  ambient: number;
  /** 0 by day, 1 at night. */
  dark: number;
  exposure: number;
}

interface Key {
  h: number;
  zenith: string;
  horizon: string;
  light: string;
  power: number;
  ambient: number;
  exposure: number;
}

const KEYS: readonly Key[] = [
  { h: 0, zenith: "#14233f", horizon: "#33496a", light: "#9db4dc", power: 0.75, ambient: 1.15, exposure: 1.2 },
  { h: 4.6, zenith: "#182a48", horizon: "#435a7a", light: "#9db4dc", power: 0.7, ambient: 1.1, exposure: 1.18 },
  { h: 6, zenith: "#4d6890", horizon: "#e6b596", light: "#ffc299", power: 1.2, ambient: 0.95, exposure: 1.05 },
  { h: 7.5, zenith: "#5c86b0", horizon: "#f0d2ae", light: "#ffd3a0", power: 2.6, ambient: 0.85, exposure: 0.95 },
  { h: 11, zenith: "#4f86bd", horizon: "#cfdfe4", light: "#fff0d8", power: 3.6, ambient: 0.95, exposure: 0.92 },
  { h: 15.5, zenith: "#5287ba", horizon: "#d9e0da", light: "#ffeac8", power: 3.4, ambient: 0.95, exposure: 0.92 },
  { h: 18.5, zenith: "#5a7ba3", horizon: "#f3c48f", light: "#ffd3a6", power: 2.5, ambient: 0.9, exposure: 0.96 },
  { h: 20.2, zenith: "#475a80", horizon: "#e3a183", light: "#ffb891", power: 1.1, ambient: 1.05, exposure: 1.08 },
  { h: 21.6, zenith: "#1c2c4d", horizon: "#55678a", light: "#9db4dc", power: 0.65, ambient: 1.05, exposure: 1.16 },
  { h: 24, zenith: "#14233f", horizon: "#33496a", light: "#9db4dc", power: 0.75, ambient: 1.15, exposure: 1.2 },
];

const SUNRISE = 5.4;
const SUNSET = 20.6;

export function newDaylight(): Daylight {
  return {
    sun: new Vector3(), light: new Vector3(), lightColor: new Color(), lightPower: 1, zenith: new Color(), horizon: new Color(),
    ambient: 1, dark: 0, exposure: 1,
  };
}

const other = new Color();
export function daylightAt(hour: number, out: Daylight): Daylight {
  const next = Math.max(1, KEYS.findIndex((k) => k.h > hour));
  const [a, b] = [KEYS[next - 1]!, KEYS[next]!];
  const t = MathUtils.smoothstep(hour, a.h, b.h);
  out.zenith.set(a.zenith).lerp(other.set(b.zenith), t);
  out.horizon.set(a.horizon).lerp(other.set(b.horizon), t);
  out.lightColor.set(a.light).lerp(other.set(b.light), t);
  out.lightPower = MathUtils.lerp(a.power, b.power, t);
  out.ambient = MathUtils.lerp(a.ambient, b.ambient, t);
  out.exposure = MathUtils.lerp(a.exposure, b.exposure, t);
  // East to west over the south, never quite overhead.
  const turn = ((hour - SUNRISE) / (SUNSET - SUNRISE)) * Math.PI;
  out.sun.set(Math.cos(turn), Math.sin(turn) * 0.92, 0.55).normalize();
  out.dark = 1 - MathUtils.smoothstep(out.sun.y, -0.12, 0.16);
  const up = out.sun.y > 0.02;
  if (up) out.light.copy(out.sun).setY(Math.max(0.16, out.sun.y)).normalize();
  else {
    out.light.set(-0.45, 0.75, 0.4).normalize();
    out.lightPower = Math.min(out.lightPower, 0.75);
  }
  // The change from sun to moon happens in the dark moment between them.
  const swap = Math.abs(out.sun.y - 0.02);
  out.lightPower *= MathUtils.smoothstep(swap, 0, 0.05);
  return out;
}

/** How many windows are lit: homes in the evening, workplaces in working hours, shops while they are open. */
export function litShare(hour: number): [number, number, number, number] {
  const s = MathUtils.smoothstep;
  const home = 0.75 * s(hour, 17, 20) * (1 - s(hour, 21.8, 24)) + 0.45 * s(hour, 5.5, 6.5) * (1 - s(hour, 7.5, 9)) + 0.05;
  const work = 0.85 * s(hour, 5.5, 7) * (1 - s(hour, 16.5, 20)) + 0.05;
  const shop = s(hour, 7.6, 8) * (1 - s(hour, 21.9, 22.4)) + 0.12;
  const street = 1 - s(hour, 5.6, 6.4) * (1 - s(hour, 19.6, 20.4));
  return [home, work, Math.min(1, shop), street];
}

export function skyMaterial(): ShaderMaterial {
  return new ShaderMaterial({
    side: BackSide, depthWrite: false, fog: false,
    uniforms: {
      uZenith: { value: new Color() }, uHorizon: { value: new Color() }, uSun: { value: new Vector3() }, uSunColor: { value: new Color() },
      uDark: { value: 0 }, uTime: { value: 0 },
    },
    vertexShader: `varying vec3 vDir;
      void main() { vDir = position; vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_Position = p.xyww; }`,
    fragmentShader: `uniform vec3 uZenith; uniform vec3 uHorizon; uniform vec3 uSun; uniform vec3 uSunColor; uniform float uDark; uniform float uTime; varying vec3 vDir;
      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
      float fbm(vec2 p) { float v = 0.0, a = 0.5; for (int i = 0; i < 5; i++) { v += a * noise(p); p = p * 2.03 + 17.0; a *= 0.5; } return v; }
      void main() {
        vec3 d = normalize(vDir);
        float up = max(d.y, 0.0);
        vec3 c = mix(uHorizon, uZenith, pow(smoothstep(0.0, 0.75, up), 0.62));
        float s = max(dot(d, normalize(uSun)), 0.0);
        c += uSunColor * (pow(s, 6.0) * 0.16 + pow(s, 60.0) * 0.35) * (1.0 - uDark);
        c += uSunColor * smoothstep(0.9994, 0.9997, s) * 5.0 * (1.0 - uDark);
        if (d.y > 0.02) {
          vec2 p = d.xz / (d.y + 0.12) * 1.1 + vec2(uTime * 0.0035, uTime * 0.001);
          float cover = smoothstep(0.5, 0.86, fbm(p)) * smoothstep(0.02, 0.22, d.y);
          float shade = fbm(p * 1.7 + 4.0);
          vec3 cloud = mix(mix(uHorizon, uZenith, 0.35), mix(vec3(1.0), uSunColor, 0.35), 0.45 + 0.55 * shade) * mix(1.0, 0.22, uDark);
          c = mix(c, cloud, cover * 0.72);
          vec2 g = d.xz / (d.y + 0.35) * 190.0;
          float star = step(0.9965, hash(floor(g))) * smoothstep(0.45, 0.1, length(fract(g) - 0.5));
          c += star * uDark * (1.0 - cover) * smoothstep(0.05, 0.3, d.y) * 0.9;
        }
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}
