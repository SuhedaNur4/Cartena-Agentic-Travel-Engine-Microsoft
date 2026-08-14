// Minimal type declaration for three module to satisfy strict TypeScript
// without requiring the full @types/three package.
// This covers only what InteractiveGlobe uses for the globe material override.
declare module 'three' {
  export class Color {
    constructor(color: string | number)
  }
  export class MeshPhongMaterial {
    constructor(params: {
      color?: Color
      emissive?: Color
      shininess?: number
      specular?: Color
    })
  }
  export interface Object3D {
    traverse(callback: (object: Object3D) => void): void
  }
  export interface Mesh extends Object3D {
    isMesh: boolean
    geometry: {
      parameters?: { radius?: number }
    }
    material: unknown
  }
}
