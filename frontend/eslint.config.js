import js from "@eslint/js";
import hooks from "eslint-plugin-react-hooks";
import globals from "globals";
import ts from "typescript-eslint";

export default ts.config(
  { ignores: ["dist", "src/api/schema.ts"] },
  js.configs.recommended,
  ...ts.configs.strict,
  hooks.configs.flat.recommended,
  { languageOptions: { globals: globals.browser } },
  {
    // Street plans and meshes walk through arrays by index all the time; with noUncheckedIndexedAccess every step needs the mark.
    files: ["src/world/**"],
    rules: { "@typescript-eslint/no-non-null-assertion": "off" },
  },
  {
    // Frame loops move cameras, meshes and materials in place: React never renders these values.
    files: ["src/world/**/*.tsx"],
    ignores: ["src/world/ui/**"],
    rules: { "react-hooks/immutability": "off" },
  },
);
