/** The communities a session can search, and what each is called. */

export const COMMUNITIES = ["destiny", "hpv", "esea", "metius_gpd", "all"];

const NAMES = {
  metius_gpd: "METIUS: GPD",
  all: "ALL (every community)",
};

/** A community's name as people read it: its stored value upper-cased, unless named here. */
export const communityName = (community) => {
  const value = String(community ?? "").toLowerCase();
  return NAMES[value] ?? value.toUpperCase();
};
