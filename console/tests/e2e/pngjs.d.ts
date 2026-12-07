declare module 'pngjs' {
  export const PNG: { sync: { read(data: Buffer): { width: number; height: number } } };
}
