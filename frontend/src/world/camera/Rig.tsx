/**
 * The visitor's camera. In the city it circles a point on the ground: drag to move, right-drag or Q/E to turn, wheel to zoom.
 * In the street it stands at eye height: WASD to walk, drag to look around. Following a CEO is done by the camera in `people/`.
 */
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { MathUtils, Vector3 } from "three";
import type { City } from "../layout/map.ts";
import type { Focus } from "../city/Sky.tsx";
import { poseOf } from "../poses.ts";
import { getFlight, getView } from "../store.ts";
import { blocked, roofAt } from "./walls.ts";

const EYE = 1.68;
const { clamp, damp } = MathUtils;

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName));

export function Rig({ city, focus }: { city: City; focus: Focus }) {
  const { camera, gl } = useThree();
  const { plan } = city;
  const s = useMemo(() => {
    const start = plan.districts.find((d) => d.key === "solhaven")?.centre ?? [0, 0];
    const state = {
      // Where the camera is heading, and where it is now.
      to: { x: start[0], z: start[1] - 30, distance: 300, turn: -0.5, tilt: 0.72 },
      now: { x: start[0], z: start[1] - 60, distance: 520, turn: -0.9, tilt: 0.9 },
      walk: { x: start[0], z: start[1] + 12, turn: Math.PI, pitch: 0, vx: 0, vz: 0 },
      mode: "city" as string, flight: 0, roof: -1, keys: new Set<string>(), blend: 1, from: new Vector3(), look: new Vector3(), lookFrom: new Vector3(),
    };
    // While developing, /world?cam=x,z,distance,turn,tilt opens on a fixed view.
    const view = import.meta.env.DEV ? new URLSearchParams(location.search).get("cam")?.split(",").map(Number) : undefined;
    if (view?.length === 5) {
      const [x, z, distance, turn, tilt] = view as [number, number, number, number, number];
      Object.assign(state.to, { x, z, distance, turn, tilt });
      Object.assign(state.now, state.to);
    }
    return state;
  }, [plan]);

  useEffect(() => {
    const canvas = gl.domElement;
    const pointers = new Map<number, { x: number; y: number; button: number }>();
    let pinch = 0;
    const down = (e: PointerEvent) => {
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, button: e.button });
      canvas.setPointerCapture(e.pointerId);
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    };
    const move = (e: PointerEvent) => {
      const last = pointers.get(e.pointerId);
      if (!last || getView().mode === "follow") return;
      const [dx, dy] = [e.clientX - last.x, e.clientY - last.y];
      pointers.set(e.pointerId, { ...last, x: e.clientX, y: e.clientY });
      if (getView().mode === "street") {
        s.walk.turn += dx * 0.0042;
        s.walk.pitch = clamp(s.walk.pitch + dy * 0.0036, -1.1, 1.2);
        return;
      }
      if (pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        if (!a || !b) return;
        const spread = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinch > 0) s.to.distance = clamp(s.to.distance * (pinch / spread), 14, 900);
        pinch = spread;
        s.to.turn -= dx * 0.002;
      } else if (last.button === 2 || last.button === 1 || e.shiftKey) {
        s.to.turn -= dx * 0.005;
        s.to.tilt = clamp(s.to.tilt + dy * 0.004, 0.08, 1.5);
      } else {
        const k = (s.to.distance * 1.15) / canvas.clientHeight;
        shift(-dx * k, -dy * k * (1 / Math.max(0.45, Math.sin(s.to.tilt))));
      }
    };
    const up = (e: PointerEvent) => {
      pointers.delete(e.pointerId);
      pinch = 0;
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (getView().mode === "city") s.to.distance = clamp(s.to.distance * Math.exp(clamp(e.deltaY, -120, 120) * 0.0016), 14, 900);
    };
    /** Moves the point the camera circles, in the direction of the screen. */
    function shift(right: number, back: number) {
      const [sin, cos] = [Math.sin(s.to.turn), Math.cos(s.to.turn)];
      const { west, east, north, south } = plan.bounds;
      s.to.x = clamp(s.to.x + right * cos + back * sin, west - 60, east + 60);
      s.to.z = clamp(s.to.z - right * sin + back * cos, north - 60, south + 60);
    }
    const key = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.type === "keydown") s.keys.add(e.code);
      else s.keys.delete(e.code);
      if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.code) && e.target === document.body) e.preventDefault();
    };
    const clear = () => s.keys.clear();
    const menu = (e: Event) => e.preventDefault();
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("wheel", wheel, { passive: false });
    canvas.addEventListener("contextmenu", menu);
    window.addEventListener("keydown", key);
    window.addEventListener("keyup", key);
    window.addEventListener("blur", clear);
    return () => {
      canvas.removeEventListener("pointerdown", down);
      canvas.removeEventListener("pointermove", move);
      canvas.removeEventListener("pointerup", up);
      canvas.removeEventListener("pointercancel", up);
      canvas.removeEventListener("wheel", wheel);
      canvas.removeEventListener("contextmenu", menu);
      window.removeEventListener("keydown", key);
      window.removeEventListener("keyup", key);
      window.removeEventListener("blur", clear);
    };
  }, [gl, plan, s]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.1);
    const { mode } = getView();
    if (mode !== s.mode) {
      // Changing cameras is a short journey, not a cut.
      s.from.copy(camera.position);
      s.lookFrom.copy(camera.getWorldDirection(s.look)).multiplyScalar(20).add(camera.position);
      s.blend = 0;
      if (mode === "street") {
        const place = nearestStreet(city, s.to.x, s.to.z);
        Object.assign(s.walk, { x: place.x, z: place.z, turn: place.turn, pitch: 0, vx: 0, vz: 0 });
      } else if (mode === "city") {
        Object.assign(s.to, { x: focus.x, z: focus.z, distance: Math.max(70, s.mode === "city" ? s.to.distance : 110), tilt: 0.62 });
        Object.assign(s.now, s.to);
      }
      s.mode = mode;
    }
    const flight = getFlight();
    if (flight && flight.n !== s.flight) {
      s.flight = flight.n;
      if (mode === "street") {
        const place = nearestStreet(city, flight.to[0], flight.to[1]);
        s.from.copy(camera.position);
        s.lookFrom.copy(camera.getWorldDirection(s.look)).multiplyScalar(20).add(camera.position);
        s.blend = 0;
        Object.assign(s.walk, { x: place.x, z: place.z, turn: place.turn, pitch: 0 });
      } else Object.assign(s.to, { x: flight.to[0], z: flight.to[1], distance: flight.distance, tilt: clamp(s.to.tilt, 0.5, 0.95) });
    }
    if (mode === "follow") {
      // `people/` moves the camera; shadows and the arrow on the map go along.
      const pose = poseOf(`ceo:${getView().follow?.id ?? 0}`);
      camera.getWorldDirection(s.look);
      if (pose) Object.assign(focus, { x: pose.x, z: pose.z, distance: 60, heading: Math.atan2(s.look.x, s.look.z) });
      return;
    }

    const held = (...codes: string[]) => (codes.some((c) => s.keys.has(c)) ? 1 : 0);
    const ahead = held("KeyW", "ArrowUp") - held("KeyS", "ArrowDown");
    const right = held("KeyD", "ArrowRight") - held("KeyA", "ArrowLeft");
    const spin = held("KeyQ") - held("KeyE");
    const fast = held("ShiftLeft", "ShiftRight");

    if (mode === "street") {
      const w = s.walk;
      w.turn += spin * dt * 1.6;
      const pace = fast ? 8 : 3.4;
      const [sin, cos] = [Math.sin(w.turn), Math.cos(w.turn)];
      const n = Math.hypot(ahead, right) || 1;
      w.vx = damp(w.vx, ((ahead * sin - right * cos) / n) * pace, 9, dt);
      w.vz = damp(w.vz, ((ahead * cos + right * sin) / n) * pace, 9, dt);
      // Slide along walls and the water's edge.
      if (!blocked(plan, w.x + w.vx * dt, w.z)) w.x += w.vx * dt;
      if (!blocked(plan, w.x, w.z + w.vz * dt)) w.z += w.vz * dt;
      camera.position.set(w.x, EYE, w.z);
      const level = Math.cos(w.pitch);
      s.look.set(w.x + sin * level, EYE + Math.sin(w.pitch), w.z + cos * level);
      Object.assign(focus, { x: w.x + sin * 25, z: w.z + cos * 25, distance: 60, heading: w.turn });
    } else {
      s.to.turn += spin * dt * 1.4;
      const pace = s.to.distance * (fast ? 1.5 : 0.75) * dt;
      if (ahead || right) {
        const [sin, cos] = [Math.sin(s.to.turn), Math.cos(s.to.turn)];
        const { west, east, north, south } = plan.bounds;
        s.to.x = clamp(s.to.x + (right * cos - ahead * sin) * pace, west - 60, east + 60);
        s.to.z = clamp(s.to.z + (-right * sin - ahead * cos) * pace, north - 60, south + 60);
      }
      const c = s.now;
      for (const k of ["x", "z", "turn", "tilt"] as const) c[k] = damp(c[k], s.to[k], 5, dt);
      c.distance = Math.exp(damp(Math.log(c.distance), Math.log(s.to.distance), 5, dt));
      const flat = Math.cos(c.tilt) * c.distance;
      const [x, z] = [c.x + Math.sin(c.turn) * flat, c.z + Math.cos(c.turn) * flat];
      // Over the roofs, not through them.
      s.roof = s.roof < 0 ? roofAt(plan, x, z) : damp(s.roof, roofAt(plan, x, z), 6, dt);
      camera.position.set(x, Math.max(1.5, s.roof, Math.sin(c.tilt) * c.distance), z);
      s.look.set(c.x, 1.5, c.z);
      Object.assign(focus, { x: c.x, z: c.z, distance: c.distance, heading: c.turn + Math.PI });
    }
    if (s.blend < 1) {
      s.blend = Math.min(1, s.blend + dt / 0.9);
      const t = MathUtils.smootherstep(s.blend, 0, 1);
      camera.position.lerpVectors(s.from, camera.position.clone(), t);
      s.look.lerpVectors(s.lookFrom, s.look.clone(), t);
    }
    camera.lookAt(s.look);
  });
  return null;
}

/** A spot on the pavement near a point, looking along the street. */
function nearestStreet(city: City, x: number, z: number): { x: number; z: number; turn: number } {
  let best = { x, z, turn: 0 };
  let nearest = Infinity;
  for (const cell of city.plan.cells) {
    if (cell.use === "canal") continue;
    for (let i = 0; i < 4; i += 1) {
      const [a, b] = [cell.walk[i]!, cell.walk[(i + 1) % 4]!];
      const [dx, dz] = [b[0] - a[0], b[1] - a[1]];
      const t = clamp(((x - a[0]) * dx + (z - a[1]) * dz) / (dx * dx + dz * dz), 0.05, 0.95);
      const [px, pz] = [a[0] + dx * t, a[1] + dz * t];
      const d = Math.hypot(px - x, pz - z);
      if (d < nearest) [best, nearest] = [{ x: px, z: pz, turn: Math.atan2(dx, dz) + (t > 0.5 ? Math.PI : 0) }, d];
    }
  }
  return best;
}
