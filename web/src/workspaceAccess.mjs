// Profile capability plus client role fail-closed for old servers.
export const canAccessWarehouse = user => !!user && user.role !== 'DISPATCHER' && user.can_access_warehouse !== false;
export const canAccessDocumentation = user => !!user && user.role !== 'DISPATCHER' && user.can_access_documentation !== false;
export function canOpenWorkspace(user, page) {
 if (page === 'parts') return canAccessWarehouse(user);
 if (page === 'documents' || page === 'lift-documents') return canAccessDocumentation(user);
 return true;
}
