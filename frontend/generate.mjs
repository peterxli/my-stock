import fs from "node:fs";
import { format } from "prettier";
import { parse } from "yaml";
const {
  info,
  paths,
  components: { schemas },
} = parse(
  fs.readFileSync(
    new URL("../docs/architecture/openapi.yaml", import.meta.url),
    "utf8",
  ),
);
function type(v) {
  if (v.anyOf) return v.anyOf.map(type).join("|");
  return (
    (v.$ref?.split("/").pop() ??
      v.enum?.map((x) => JSON.stringify(x)).join("|") ??
      (v.items
        ? type(v.items) + "[]"
        : v.properties
          ? "{" +
            Object.entries(v.properties)
              .map(
                ([k, p]) =>
                  k + (v.required?.includes(k) ? "" : "?") + ":" + type(p),
              )
              .join(";") +
            "}"
          : v.type === "integer"
            ? "number"
            : v.type)) + (v.nullable ? "|null" : "")
  );
}
let output =
  "// Generated from OpenAPI v" +
  info.version +
  " by generate.mjs\n" +
  Object.entries(schemas)
    .map(([k, v]) => "export type " + k + "=" + type(v))
    .join("\n");
let routes = {};
output += "\nexport interface Operations {\n";
for (const [path, methods] of Object.entries(paths))
  for (const [method, op] of Object.entries(methods)) {
    routes[op.operationId] = [method.toUpperCase(), path];
    const input = (op.parameters ?? []).map(
      (p) => p.name + (p.required ? "" : "?") + ":" + type(p.schema),
    );
    if (op.requestBody)
      input.push(
        "body" +
          (op.requestBody.required ? "" : "?") +
          ":" +
          type(op.requestBody.content["application/json"].schema),
      );
    const schema = Object.values(op.responses)[0].content["application/json"]
      ?.schema;
    output +=
      op.operationId +
      ":{params:{" +
      input.join(";") +
      "};result:" +
      (schema ? type(schema) + '["data"]' : "Blob") +
      "}\n";
  }
fs.writeFileSync(
  "src/contract.ts",
  await format(
    output + "}\nexport const routes=" + JSON.stringify(routes) + " as const\n",
    { parser: "typescript" },
  ),
);
