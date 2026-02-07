import { types as T, healthUtil } from "../deps.ts";

export const health: T.ExpectedExports.health = {
  async "api"(effects, duration) {
    return healthUtil
      .checkWebUrl("http://btc-xpub-cost-basis.embassy:5000/api/health")(effects, duration)
      .catch(healthUtil.catchError(effects));
  },
};
