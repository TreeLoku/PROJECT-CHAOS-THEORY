import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { DirectionalLight, FogExp2, HemisphereLight, Mesh, PMREMGenerator, Scene, SphereGeometry, type WebGLRenderTarget } from "three";
import { hourOf, type WorldClock } from "../clock.ts";
import { useView } from "../store.ts";
import { night } from "./materials.ts";
import { daylightAt, litShare, newDaylight, skyMaterial } from "./sky.ts";

/** What the camera looks at; shadows are drawn around this point. */
export interface Focus {
  x: number;
  z: number;
  distance: number;
  /** Direction of view. */
  heading: number;
}

export function Sky({ clock, focus }: { clock: WorldClock; focus: Focus }) {
  const { scene, gl } = useThree();
  const quality = useView((v) => v.quality);
  const day = useMemo(() => newDaylight(), []);
  const material = useMemo(() => skyMaterial(), []);
  const dome = useMemo(() => new SphereGeometry(1, 32, 20), []);
  const sun = useRef<DirectionalLight>(null);
  const fill = useRef<HemisphereLight>(null);
  const sky = useRef<Mesh>(null);
  // Reflections and soft light come from a picture of the sky itself, renewed as the light changes.
  const mirror = useMemo(() => {
    const inside = new Scene();
    const mesh = new Mesh(dome, material);
    mesh.scale.setScalar(50);
    inside.add(mesh);
    return { inside, pmrem: new PMREMGenerator(gl), hour: -1, target: null as WebGLRenderTarget | null };
  }, [gl, dome, material]);

  useEffect(() => {
    scene.fog = new FogExp2("#ffffff", 0.001);
    return () => {
      scene.fog = null;
      scene.environment = null;
      mirror.target?.dispose();
      mirror.pmrem.dispose();
      dome.dispose();
      material.dispose();
    };
  }, [scene, mirror, dome, material]);

  useFrame(({ camera, clock: real }) => {
    clock.advance();
    const hour = hourOf(clock.read());
    daylightAt(hour, day);
    const u = material.uniforms;
    u.uZenith!.value.copy(day.zenith);
    u.uHorizon!.value.copy(day.horizon);
    u.uSun!.value.copy(day.sun);
    u.uSunColor!.value.copy(day.lightColor);
    u.uDark!.value = day.dark;
    u.uTime!.value = real.elapsedTime;
    sky.current?.position.copy(camera.position);
    night.dark.value = day.dark;
    night.lit.value = litShare(hour);
    if (scene.fog instanceof FogExp2) {
      scene.fog.color.copy(day.horizon).lerp(day.zenith, 0.12);
      scene.fog.density = 0.00078;
    }
    scene.environmentIntensity = day.ambient * 0.8;
    gl.toneMappingExposure = day.exposure;
    if (fill.current) {
      fill.current.color.copy(day.zenith).lerp(day.horizon, 0.55);
      fill.current.groundColor.set("#8a7a62").multiplyScalar(1 - day.dark * 0.75);
      fill.current.intensity = 0.95 * day.ambient;
    }
    if (Math.abs(hour - mirror.hour) > 0.25) {
      mirror.hour = hour;
      const before = mirror.target;
      mirror.target = mirror.pmrem.fromScene(mirror.inside, 0, 0.1, 100);
      scene.environment = mirror.target.texture;
      before?.dispose();
    }
    const light = sun.current;
    if (light) {
      light.color.copy(day.lightColor);
      light.intensity = day.lightPower;
      // The shadow map covers what is in view: small and sharp in the street, wide from above.
      const reach = Math.min(420, Math.max(55, focus.distance * 1.15));
      const texel = (reach * 2) / light.shadow.mapSize.x;
      const [x, z] = [Math.round(focus.x / texel) * texel, Math.round(focus.z / texel) * texel];
      light.position.set(x + day.light.x * 500, day.light.y * 500, z + day.light.z * 500);
      light.target.position.set(x, 0, z);
      light.target.updateMatrixWorld();
      const shot = light.shadow.camera;
      if (Math.abs(shot.right - reach) > 1) {
        shot.left = shot.bottom = -reach;
        shot.right = shot.top = reach;
        shot.updateProjectionMatrix();
      }
      light.shadow.normalBias = texel * 1.4;
    }
  }, -1);

  const size = quality === "high" ? 4096 : 2048;
  return (
    <>
      <mesh ref={sky} geometry={dome} material={material} scale={2400} frustumCulled={false} renderOrder={-1} raycast={() => null} />
      <hemisphereLight ref={fill} />
      <directionalLight key={size} ref={sun} castShadow shadow-mapSize={[size, size]} shadow-camera-near={50} shadow-camera-far={1100} shadow-bias={-0.0002} />
    </>
  );
}
