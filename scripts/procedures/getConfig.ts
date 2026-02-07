import { compat, types as T } from "../deps.ts";

export const getConfig: T.ExpectedExports.getConfig = compat.getConfig({
  currency: {
    type: "enum",
    name: "Default Currency",
    description:
      "The fiat currency used by default for price lookups and cost basis calculations.",
    values: ["USD", "EUR", "GBP", "CAD", "AUD", "JPY", "CHF"],
    "value-names": {
      USD: "US Dollar",
      EUR: "Euro",
      GBP: "British Pound",
      CAD: "Canadian Dollar",
      AUD: "Australian Dollar",
      JPY: "Japanese Yen",
      CHF: "Swiss Franc",
    },
    default: "USD",
  },
  cost_basis_method: {
    type: "enum",
    name: "Cost Basis Method",
    description:
      "Method for matching lots to disposals when calculating gains/losses.",
    values: ["HIFO", "FIFO", "LIFO"],
    "value-names": {
      HIFO: "Highest-In, First-Out",
      FIFO: "First-In, First-Out",
      LIFO: "Last-In, First-Out",
    },
    default: "HIFO",
  },
  gap_limit: {
    type: "number",
    name: "Gap Limit",
    description:
      "Number of consecutive unused addresses to scan before stopping. Higher values find more addresses but take longer.",
    nullable: false,
    range: "[10,200]",
    integral: true,
    default: 20,
    units: "addresses",
  },
});
