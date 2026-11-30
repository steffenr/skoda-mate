// Which pages a car can open. Pure (no DOM, no state) so the sidebar, the tab bar, the More menu and the route guard
// share one rule and Node can test it.

// A detail view (a charge, a trip) inherits the requirement of the section it belongs to: #/charges/5 is as unavailable
// to a diesel as #/charges.
export function requirement(page, pages = []) {
  if (!page) return null;
  if (page.requires) return page.requires;
  const parent = page.section ? pages.find((p) => p.path === page.section) : null;
  return parent?.requires || null;
}

// No requirement, no profile yet or an unknown profile: allowed. Hiding a page the car does have is worse than showing
// one that stays empty.
export function allowed(page, profile, pages = []) {
  const need = requirement(page, pages);
  if (!need || !profile || profile.drivetrain === 'unknown') return true;
  return Boolean(profile[need]);
}

export const visiblePages = (pages, profile) => pages.filter((p) => allowed(p, profile, pages));
