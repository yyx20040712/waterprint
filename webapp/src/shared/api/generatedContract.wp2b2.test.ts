/**
 * 生成树契约口径测试（WP2-b2 波次 3 再生后）：判别键必选＋联合根形态＋
 * 脱敏投影封闭＋单一客户端源级断言。
 *
 * 输入:  webapp/src/shared/api/generated 生成树文件文本（node fs 只读——
 *        生成物禁手改，本测试只读不写）
 * 输出:  七面断言——①旧 28 判别器逐一判别键必选（S4c 精化判据清单保持）
 *        ②新四 options 分支 kind 必选（含 Spatial/Export kind 别名文件）
 *        ③设置写两分支 action 必选 ④两判别联合根形态（四支/两支）
 *        ⑤kind?: 全树恰 1 处＝listRunsParams ⑥RuntimeSettingsDetail
 *        键全集封闭必填、无 api_key 回显 ⑦单一客户端（customInstance
 *        导入说明符惟一 '../../http'、生成树零直接 fetch）
 *
 * 规格说明（WP2-b2 design §4／b1 evidence §4 判别键口径）：28 判别器=
 * S4c C-14 冻结面清单（判别字段必填核验清单，非 OAS discriminator 对象
 * 计数——基准 JSON 显式 discriminator 次数为 0）；新分支在 28 组旧断言
 * 之上显式逐支验证（不拿 0→2 或 +6 代替旧 28 逐一过检）。
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const GENERATED_DIR = fileURLToPath(
  new URL("./generated", import.meta.url),
);
const MODEL_DIR = join(GENERATED_DIR, "model");

const readModel = (file: string): string =>
  readFileSync(join(MODEL_DIR, file), "utf8");

/** 断言模型文件中判别键必选（`\n  key:` 在场且 `\n  key?:` 不在场）。 */
const expectDiscriminantRequired = (file: string, key: string): void => {
  const source = readModel(file);
  expect(source, `${file} 缺判别键 ${key}:`).toMatch(
    new RegExp(`\\n  ${key}: `),
  );
  expect(source, `${file} 判别键 ${key} 不得可选（? 后缀）`).not.toMatch(
    new RegExp(`\\n  ${key}\\?:`),
  );
};

/** 旧 28 判别器（S4c C-14 冻结面清单——b1 evidence §4 同源）。 */
const LEGACY_DISCRIMINANTS: ReadonlyArray<readonly [string, string]> = [
  ["baseCondition", "entry_type"],
  ["circle2", "kind"],
  ["constraintEntry", "kind"],
  ["coordinateBasis", "kind"],
  ["elevationPair", "kind"],
  ["exportMeta", "kind"],
  ["exportOptions", "kind"],
  ["geometrySlot", "slot_key"],
  ["nMinusOneCondition", "entry_type"],
  ["opsTaskModel", "kind"],
  ["pointPrimitive", "kind"],
  ["polygon2", "kind"],
  ["polyline2", "kind"],
  ["primitive", "kind"],
  ["rectEnvelope2", "kind"],
  ["resultDetail", "result_type"],
  ["resultSourceSet", "kind"],
  ["run", "kind"],
  ["runCreateRequest", "kind"],
  ["runCreated", "kind"],
  ["runFingerprintSlots", "kind"],
  ["runSummary", "kind"],
  ["spatialOptions", "kind"],
  ["taskStatus", "kind"],
  ["toleranceSpec", "kind"],
  ["unitMetaEntry", "kind"],
  ["unresolvedDependency", "kind"],
  ["verificationSnapshotEntry", "kind"],
];

/** 递归收集生成树相对路径（稳定排序）。 */
function walk(dir: string, base = ""): string[] {
  const entries: string[] = [];
  for (const name of readdirSync(dir).sort()) {
    const full = join(dir, name);
    const rel = base === "" ? name : `${base}/${name}`;
    if (statSync(full).isDirectory()) {
      entries.push(...walk(full, rel));
    } else {
      entries.push(rel);
    }
  }
  return entries;
}

describe("再生树判别键口径（S4c 精化判据＋WP2-b2 新分支）", () => {
  it("旧 28 判别器逐一判别键必选（无 ? 后缀）", () => {
    expect(LEGACY_DISCRIMINANTS).toHaveLength(28);
    for (const [file, key] of LEGACY_DISCRIMINANTS) {
      expectDiscriminantRequired(`${file}.ts`, key);
    }
  });

  it("新四 options 分支 kind 必选（含 Spatial/Export kind 别名文件）", () => {
    for (const file of [
      "calculateOptions.ts",
      "exploreOptions.ts",
      "spatialOptions.ts",
      "exportOptions.ts",
    ]) {
      expectDiscriminantRequired(file, "kind");
    }
    // kind 别名枚举文件（orval 8.52 const-object 形态）逐名在场
    const kindAliases: ReadonlyArray<readonly [string, string]> = [
      ["calculateOptionsKind.ts", "CalculateOptionsKind"],
      ["exploreOptionsKind.ts", "ExploreOptionsKind"],
      ["spatialOptionsKind.ts", "SpatialOptionsKind"],
      ["exportOptionsKind.ts", "ExportOptionsKind"],
    ];
    for (const [file, name] of kindAliases) {
      expect(readModel(file), `${file} 别名`).toMatch(
        new RegExp(`export const ${name} =`),
      );
    }
  });

  it("设置写两分支 action 必选（set/clear）", () => {
    expectDiscriminantRequired("setSettingsKey.ts", "action");
    expectDiscriminantRequired("clearSettingsKey.ts", "action");
    // api_key 字段面：writeOnly/密码字段落在 set 分支、clear 分支禁携（无属性形态——描述注释不计）
    expect(readModel("setSettingsKey.ts")).toMatch(/\n  api_key: string;/);
    expect(readModel("clearSettingsKey.ts")).not.toMatch(/api_key\s*\??\s*:/);
  });

  it("两判别联合根形态：RegisterRunOptionsRequest 四支｜SettingsWriteRequest 两支", () => {
    expect(readModel("registerRunOptionsRequest.ts")).toContain(
      "export type RegisterRunOptionsRequest = CalculateOptions | ExploreOptions | SpatialOptions | ExportOptions;",
    );
    expect(readModel("settingsWriteRequest.ts")).toContain(
      "export type SettingsWriteRequest = SetSettingsKey | ClearSettingsKey;",
    );
  });

  it("kind?: 全树恰 1 处＝listRunsParams（GET /api/v2/runs 查询过滤参数）", () => {
    const hits: string[] = [];
    for (const rel of walk(GENERATED_DIR)) {
      if (!rel.endsWith(".ts")) continue;
      const source = readFileSync(join(GENERATED_DIR, rel), "utf8");
      if (/kind\?:/.test(source)) {
        hits.push(rel);
      }
    }
    expect(hits).toEqual(["model/listRunsParams.ts"]);
  });

  it("RuntimeSettingsDetail 键全集封闭必填、无 api_key 回显", () => {
    const source = readModel("runtimeSettingsDetail.ts");
    for (const key of ["completeness", "has_api_key", "snapshot_seq", "source"]) {
      expect(source, `${key} 必填`).toMatch(new RegExp(`\\n  ${key}: `));
      expect(source, `${key} 不得可选`).not.toMatch(new RegExp(`\\n  ${key}\\?:`));
    }
    expect(source).not.toMatch(/\bapi_key\s*:/); // has_api_key 不在此列（词边界）
    expect(readModel("runtimeSettingsDetailSource.ts")).toContain(
      "os_keyring",
    );
    expect(readModel("runtimeSettingsDetailCompleteness.ts")).toContain(
      "configured",
    );
  });

  it("单一客户端：customInstance 导入说明符惟一 '../../http'、生成树零直接 fetch", () => {
    let mutatorImports = 0;
    for (const rel of walk(GENERATED_DIR)) {
      if (!rel.endsWith(".ts")) continue;
      const source = readFileSync(join(GENERATED_DIR, rel), "utf8");
      const imports = [...source.matchAll(/from\s*['"]([^'"]+)['"]/g)].map(
        (match) => match[1]!,
      );
      for (const specifier of imports) {
        if (specifier.endsWith("/http")) {
          expect(specifier, `${rel} 的 mutator 导入说明符`).toBe("../../http");
          mutatorImports += 1;
        }
      }
      expect(source, `${rel} 生成树不得直接 fetch`).not.toMatch(/\bfetch\(/);
    }
    expect(mutatorImports).toBe(24); // 24 个 tag 文件单源导入（b1 463 树 22+本批 v2-settings）
  });
});
