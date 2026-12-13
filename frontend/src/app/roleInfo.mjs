// Plain-language role badges (release 9). Permissions are enforced by the API; this only explains them.
const ROLES = {
  admin: { label: 'Admin', tone: 'admin', note: 'Usage, quality and system health. Cannot read other users’ private files.' },
  reviewer: { label: 'Reviewer', tone: 'reviewer', note: 'Can review answers and portfolio checks sent for human review.' },
  analyst: { label: 'Analyst', tone: 'analyst', note: 'Your own documents, portfolios and chats only.' },
};
export function roleInfo(profile) {
  const role = String(profile?.role || '').toLowerCase();
  if (profile?.is_admin || role === 'admin') return ROLES.admin;
  if (role === 'reviewer') return ROLES.reviewer;
  return ROLES.analyst;
}
