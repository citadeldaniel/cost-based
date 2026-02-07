import { compat, types as T } from "../deps.ts";

export const migration: T.ExpectedExports.migration = compat.migrations
  .fromMapping(
    {
      "0.1.4": {
        up: compat.migrations.updateConfig(
          (config: Record<string, unknown>) => ({
            currency: config.currency ?? "USD",
            gap_limit: config.gap_limit ?? 20,
          }),
          true,
          { version: "0.1.4", type: "up" }
        ),
        down: compat.migrations.updateConfig(
          (_config: Record<string, unknown>) => ({}),
          true,
          { version: "0.1.4", type: "down" }
        ),
      },
      "0.1.7": {
        up: compat.migrations.updateConfig(
          (config: Record<string, unknown>) => ({
            currency: config.currency ?? "USD",
            gap_limit: config.gap_limit ?? 20,
            cost_basis_method: "HIFO",
          }),
          true,
          { version: "0.1.7", type: "up" }
        ),
        down: compat.migrations.updateConfig(
          (config: Record<string, unknown>) => ({
            currency: config.currency ?? "USD",
            gap_limit: config.gap_limit ?? 20,
          }),
          true,
          { version: "0.1.7", type: "down" }
        ),
      },
    },
    "0.1.0"
  );
