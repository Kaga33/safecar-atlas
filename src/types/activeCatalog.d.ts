declare module 'virtual:active-catalog' {
  const catalog: import('./car').CarCatalogData;
  export const sharedPhotos: ReadonlySet<string>;
  export default catalog;
}
