import { DoubleSide, MeshPhysicalMaterial, MeshStandardMaterial, type Texture } from "three";

/** Shared by every material that has lit windows or lamps; the sky sets the values once per frame. */
export const night = {
  /** Share of windows with the light on: home, work, shop, street lamps. */
  lit: { value: [0, 0, 0, 0] as [number, number, number, number] },
  /** 0 by day, 1 in the dark. */
  dark: { value: 0 },
  time: { value: 0 },
};

/** Lets a mesh glow where its `lamp` attribute says so. */
function withLamps<T extends MeshStandardMaterial>(material: T, strength: number): T {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uLit = night.lit;
    shader.uniforms.uDark = night.dark;
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec2 lamp;\nvarying vec2 vLamp;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvLamp = lamp;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform vec4 uLit;\nuniform float uDark;\nvarying vec2 vLamp;")
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
        if (vLamp.x > 0.5) {
          float share = vLamp.x < 1.5 ? uLit.x : vLamp.x < 2.5 ? uLit.y : vLamp.x < 3.5 ? uLit.z : uLit.w;
          float on = smoothstep(vLamp.y, vLamp.y + 0.03, share * 1.03);
          vec3 warm = mix(vec3(1.0, 0.42, 0.12), vec3(1.0, 0.6, 0.28), fract(vLamp.y * 7.3));
          totalEmissiveRadiance += (vLamp.x > 2.5 ? mix(diffuseColor.rgb, warm, 0.45) : warm) * on * (0.08 + 0.92 * uDark) * ${strength.toFixed(2)};
        }`);
  };
  material.customProgramCacheKey = () => `lamps-${strength}`;
  return material;
}

export const solid = withLamps(new MeshStandardMaterial({ vertexColors: true, roughness: 0.88, metalness: 0 }), 0.62);
export const glass = withLamps(new MeshStandardMaterial({ vertexColors: true, roughness: 0.12, metalness: 0.35, envMapIntensity: 1.3 }), 0.95);
/** Shop windows: you can look inside. */
export const pane = new MeshPhysicalMaterial({
  color: "#dfeaec", roughness: 0.04, metalness: 0, transparent: true, opacity: 0.16, side: DoubleSide, depthWrite: false, envMapIntensity: 1.6,
});

export const surface = (map: Texture, roughness = 0.95) => new MeshStandardMaterial({ map, vertexColors: true, roughness });

/** A shared material remembers every renderer that used it. Letting go when the page closes keeps the old scene from staying in memory. */
export const releaseMaterials = () => [solid, glass, pane].forEach((m) => m.dispose());
