import type { Pose } from "./contract.ts";

type Source = (id: string) => Pose | null | undefined;
let source: Source = () => null;

/** `people/` fills this in once its characters are on their way; until then nobody has a position. */
export const setPoseSource = (next: Source | null) => {
  source = next ?? (() => null);
};
/** Live position of `ceo:3` or `resident:40`; read inside the frame loop. */
export const poseOf: Source = (id) => source(id);
