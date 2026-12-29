import { Reflector } from "three/examples/jsm/objects/Reflector";

const DEFAULT_MIRROR_GEOMETRY = new THREE.PlaneBufferGeometry();
const DEFAULT_TEXTURE_WIDTH = window.innerWidth * window.devicePixelRatio;
const DEFAULT_TEXTURE_HEIGHT = window.innerHeight * window.devicePixelRatio;

import { Layers } from "../camera-layers";

/**
 * Should need to entity that has geometry primitive
 *
 * @example
 * ```html
 * <a-plane mirror scale="5 5 5" position="0 3 0"></a-plane>
 * <a-circle mirror="color: #7f7f7f" scale="5 5 5" position="0 3 0"></a-circle>
 * ```
 */
// keep the reflection as sharp as the canvas, also after a window resize
function followScreenSize(reflector, renderer, size) {
  if (renderer.xr.isPresenting) return;
  renderer.getDrawingBufferSize(size);
  const target = reflector.getRenderTarget();
  if (target.width !== size.x || target.height !== size.y) target.setSize(size.x, size.y);
}

AFRAME.registerComponent("mirror", {
  schema: {
    color: { type: "color", default: "#7f7f7f" }
  },

  init() {
    const geometry = this.el.object3DMap?.mesh?.geometry || DEFAULT_MIRROR_GEOMETRY;
    const reflector = new Reflector(geometry, {
      color: this.data.color,
      textureWidth: DEFAULT_TEXTURE_WIDTH,
      textureHeight: DEFAULT_TEXTURE_HEIGHT
    });
    this.el.setObject3D("mesh", reflector);

    // HACK the first time we render this, add the appropriate camera layers to the virtual camera
    const originalOnBeforeRender = reflector.onBeforeRender;
    const size = new THREE.Vector2();
    reflector.onBeforeRender = function (renderer, scene, camera) {
      followScreenSize(reflector, renderer, size);
      const originalRender = renderer.render;
      renderer.render = function (scene, camera) {
        camera.layers.enable(Layers.CAMERA_LAYER_THIRD_PERSON_ONLY);
        camera.layers.enable(Layers.CAMERA_LAYER_VIDEO_TEXTURE_TARGET);
        reflector.onBeforeRender = function (renderer, scene, camera) {
          followScreenSize(reflector, renderer, size);
          originalOnBeforeRender(renderer, scene, camera);
        };
        originalRender.call(renderer, scene, camera);
      };
      originalOnBeforeRender(renderer, scene, camera);
      renderer.render = originalRender;
    };
  }
});
