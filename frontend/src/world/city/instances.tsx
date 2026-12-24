import { useEffect, useRef } from "react";
import { Color, InstancedMesh, Object3D, type BufferGeometry, type Material } from "three";
import { useView } from "../store.ts";

export interface Copy {
  x: number;
  z: number;
  y?: number;
  heading?: number;
  scale?: number | readonly [number, number, number];
  colour?: string;
}

/** Many copies of one shape in a single draw call. With low quality only buildings and people cast a shadow. */
export function Copies({ of, geometry, material, castShadow = true, receiveShadow = true }: {
  of: readonly Copy[]; geometry: BufferGeometry; material: Material; castShadow?: boolean; receiveShadow?: boolean;
}) {
  const mesh = useRef<InstancedMesh>(null);
  const high = useView((v) => v.quality === "high");
  useEffect(() => {
    const m = mesh.current;
    if (!m) return;
    const [o, c] = [new Object3D(), new Color()];
    of.forEach((copy, i) => {
      o.position.set(copy.x, copy.y ?? 0, copy.z);
      o.rotation.set(0, copy.heading ?? 0, 0);
      if (typeof copy.scale === "object") o.scale.set(...(copy.scale as [number, number, number]));
      else o.scale.setScalar(copy.scale ?? 1);
      o.updateMatrix();
      m.setMatrixAt(i, o.matrix);
      if (copy.colour) m.setColorAt(i, c.set(copy.colour));
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.computeBoundingSphere();
  }, [of]);
  if (!of.length) return null;
  return <instancedMesh key={of.length} ref={mesh} args={[geometry, material, of.length]} castShadow={castShadow && high} receiveShadow={receiveShadow} raycast={() => null} />;
}
