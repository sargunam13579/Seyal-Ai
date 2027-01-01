import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { VoiceStateType } from '../../context/VoiceContext';

interface ArcReactor3DCanvasProps {
  voiceState: VoiceStateType;
  glbBlobUrl?: string | null;
  wireframe?: boolean;
  autoRotate?: boolean;
}

export const ArcReactor3DCanvas: React.FC<ArcReactor3DCanvasProps> = ({
  voiceState,
  glbBlobUrl = null,
  wireframe = false,
  autoRotate = true,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [webglError, setWebglError] = useState<string | null>(null);

  const voiceStateRef = useRef<VoiceStateType>(voiceState);
  const wireframeRef = useRef<boolean>(wireframe);
  const autoRotateRef = useRef<boolean>(autoRotate);
  useEffect(() => {
    voiceStateRef.current = voiceState;
  }, [voiceState]);
  useEffect(() => {
    wireframeRef.current = wireframe;
  }, [wireframe]);
  useEffect(() => {
    autoRotateRef.current = autoRotate;
  }, [autoRotate]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setWebglError('WebGL is unavailable in this window.');
      return;
    }

    const width = Math.max(container.clientWidth, 320);
    const height = Math.max(container.clientHeight, 260);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0x04070d, 1);
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x04070d, 0.08);

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
    camera.position.set(0, 0.35, 5.2);

    // Lighting
    const ambient = new THREE.AmbientLight(0x94a3b8, 0.85);
    scene.add(ambient);
    const keyLight = new THREE.PointLight(0x22d3ee, 28, 30);
    keyLight.position.set(3.2, 3.5, 4.2);
    scene.add(keyLight);
    const rimLight = new THREE.PointLight(0x38bdf8, 16, 25);
    rimLight.position.set(-3.5, -2.5, -2.0);
    scene.add(rimLight);
    const warmAccent = new THREE.PointLight(0xf59e0b, 8, 18);
    warmAccent.position.set(0, -3.0, 2.5);
    scene.add(warmAccent);

    const rootGroup = new THREE.Group();
    scene.add(rootGroup);

    // Track disposable objects cleanly
    const disposables: Array<{ dispose: () => void }> = [];
    const materials: THREE.MeshStandardMaterial[] = [];

    // Arc Reactor HUD Geometry
    const reactorGroup = new THREE.Group();
    const outerRingGeo = new THREE.TorusGeometry(1.55, 0.16, 18, 64);
    const outerRingMat = new THREE.MeshStandardMaterial({
      color: 0x0f172a,
      metalness: 0.9,
      roughness: 0.22,
      emissive: 0x083344,
      emissiveIntensity: 0.5,
    });
    reactorGroup.add(new THREE.Mesh(outerRingGeo, outerRingMat));
    disposables.push(outerRingGeo, outerRingMat);
    materials.push(outerRingMat);

    // 12 radial plasma coil housings
    const coilGeo = new THREE.BoxGeometry(0.18, 0.36, 0.36);
    const coilMat = new THREE.MeshStandardMaterial({
      color: 0x22d3ee,
      emissive: 0x06b6d4,
      emissiveIntensity: 1.4,
      metalness: 0.3,
      roughness: 0.2,
    });
    disposables.push(coilGeo, coilMat);
    materials.push(coilMat);
    for (let i = 0; i < 12; i++) {
      const ang = (Math.PI * 2 * i) / 12;
      const coil = new THREE.Mesh(coilGeo, coilMat);
      coil.position.set(Math.cos(ang) * 1.55, Math.sin(ang) * 1.55, 0);
      coil.rotation.z = ang + Math.PI / 2;
      reactorGroup.add(coil);
    }

    // Counter-rotating inner holo ring
    const innerRingGroup = new THREE.Group();
    const innerGeo = new THREE.TorusGeometry(1.02, 0.055, 16, 48);
    const innerMat = new THREE.MeshStandardMaterial({
      color: 0x67e8f9,
      emissive: 0x22d3ee,
      emissiveIntensity: 1.8,
      roughness: 0.15,
    });
    innerRingGroup.add(new THREE.Mesh(innerGeo, innerMat));
    const holoTickGeo = new THREE.TorusGeometry(1.22, 0.018, 12, 64);
    const holoTickMat = new THREE.MeshStandardMaterial({
      color: 0xf59e0b,
      emissive: 0xf59e0b,
      emissiveIntensity: 1.1,
    });
    const holoTick = new THREE.Mesh(holoTickGeo, holoTickMat);
    holoTick.rotation.x = Math.PI / 3;
    innerRingGroup.add(holoTick);
    reactorGroup.add(innerRingGroup);
    disposables.push(innerGeo, innerMat, holoTickGeo, holoTickMat);
    materials.push(innerMat, holoTickMat);

    // Central plasma energy core
    const coreGeo = new THREE.IcosahedronGeometry(0.46, 2);
    const coreMat = new THREE.MeshStandardMaterial({
      color: 0xe0f2fe,
      emissive: 0x22d3ee,
      emissiveIntensity: 2.2,
      roughness: 0.1,
      metalness: 0.1,
    });
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);
    reactorGroup.add(coreMesh);
    disposables.push(coreGeo, coreMat);
    materials.push(coreMat);

    // Orbiting hologram particle cloud
    const pCount = 240;
    const pPositions = new Float32Array(pCount * 3);
    for (let i = 0; i < pCount; i++) {
      const r = 2.0 + Math.random() * 1.4;
      const theta = Math.random() * Math.PI * 2;
      const phi = (Math.random() - 0.5) * Math.PI;
      pPositions[i * 3] = r * Math.cos(theta) * Math.cos(phi);
      pPositions[i * 3 + 1] = r * Math.sin(theta) * Math.cos(phi);
      pPositions[i * 3 + 2] = r * Math.sin(phi);
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(pPositions, 3));
    const pMat = new THREE.PointsMaterial({
      color: 0x22d3ee,
      size: 0.04,
      transparent: true,
      opacity: 0.7,
    });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);
    disposables.push(pGeo, pMat);

    rootGroup.add(reactorGroup);

    // GLB Model Loader when inspecting a generated 3D asset
    let loadedModelGroup: THREE.Group | null = null;
    if (glbBlobUrl) {
      reactorGroup.visible = false;
      const loader = new GLTFLoader();
      loader.load(
        glbBlobUrl,
        (gltf) => {
          const obj = gltf.scene;
          const box = new THREE.Box3().setFromObject(obj);
          const center = box.getCenter(new THREE.Vector3());
          const size = box.getSize(new THREE.Vector3());
          const maxDim = Math.max(size.x, size.y, size.z, 0.001);
          const scaleFactor = 2.8 / maxDim;
          obj.scale.setScalar(scaleFactor);
          obj.position.sub(center.multiplyScalar(scaleFactor));
          obj.traverse((child) => {
            if ((child as THREE.Mesh).isMesh) {
              const m = (child as THREE.Mesh).material;
              if (m instanceof THREE.MeshStandardMaterial) {
                materials.push(m);
              }
            }
          });
          loadedModelGroup = obj;
          rootGroup.add(obj);
        },
        undefined,
        () => {
          reactorGroup.visible = true;
        }
      );
    }

    // Simple mouse-drag orbit & wheel zoom
    let isDragging = false;
    let lastX = 0;
    let lastY = 0;
    let targetRotX = 0.25;
    let targetRotY = 0;
    let zoomZ = 5.2;

    const onDown = (e: PointerEvent) => {
      isDragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onMove = (e: PointerEvent) => {
      if (!isDragging) return;
      targetRotY += (e.clientX - lastX) * 0.008;
      targetRotX += (e.clientY - lastY) * 0.008;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onUp = () => {
      isDragging = false;
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoomZ = Math.max(2.6, Math.min(10.0, zoomZ + e.deltaY * 0.003));
    };

    const dom = renderer.domElement;
    dom.addEventListener('pointerdown', onDown);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    dom.addEventListener('wheel', onWheel, { passive: false });

    const resizeObserver = new ResizeObserver(() => {
      const w = Math.max(container.clientWidth, 320);
      const h = Math.max(container.clientHeight, 260);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(container);

    let rafId = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      rafId = window.requestAnimationFrame(animate);
      const elapsed = clock.getElapsedTime();
      const state = voiceStateRef.current;

      // Sync wireframe toggle
      for (const m of materials) {
        if (m.wireframe !== wireframeRef.current) {
          m.wireframe = wireframeRef.current;
        }
      }

      // Voice-reactive speed & glow intensity
      let spinSpeed = 0.25;
      let pulseAmp = 0.04;
      let coreHex = 0x22d3ee;
      if (state === 'listening') {
        spinSpeed = 0.7;
        pulseAmp = 0.1;
        coreHex = 0x10b981;
      } else if (state === 'processing') {
        spinSpeed = 1.9;
        pulseAmp = 0.08;
        coreHex = 0x38bdf8;
      } else if (state === 'speaking') {
        spinSpeed = 1.05;
        pulseAmp = 0.18;
        coreHex = 0x67e8f9;
      }

      if (autoRotateRef.current && !isDragging) {
        targetRotY += 0.004 * (spinSpeed * 2.2);
      }

      rootGroup.rotation.x += (targetRotX - rootGroup.rotation.x) * 0.08;
      rootGroup.rotation.y += (targetRotY - rootGroup.rotation.y) * 0.08;
      camera.position.z += (zoomZ - camera.position.z) * 0.1;

      if (reactorGroup.visible) {
        innerRingGroup.rotation.z -= 0.015 * spinSpeed * 2.2;
        innerRingGroup.rotation.y += 0.008 * spinSpeed * 2.0;
        const pulse = 1.0 + Math.sin(elapsed * (state === 'speaking' ? 9.0 : 3.0)) * pulseAmp;
        coreMesh.scale.setScalar(pulse);
        coreMat.emissive.setHex(coreHex);
        coreMat.emissiveIntensity = state === 'idle' ? 1.9 : 3.0;
      }

      particles.rotation.y = elapsed * 0.06;
      particles.rotation.x = Math.sin(elapsed * 0.15) * 0.08;

      renderer.render(scene, camera);
    };
    animate();

    return () => {
      window.cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      dom.removeEventListener('pointerdown', onDown);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      dom.removeEventListener('wheel', onWheel);
      if (loadedModelGroup) {
        loadedModelGroup.traverse((child) => {
          if ((child as THREE.Mesh).isMesh) {
            const mesh = child as THREE.Mesh;
            mesh.geometry?.dispose();
            const mat = mesh.material;
            if (Array.isArray(mat)) mat.forEach((mm) => mm.dispose());
            else mat?.dispose();
          }
        });
      }
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
    };
  }, [glbBlobUrl]);

  if (webglError) {
    return (
      <div className="w-full h-full flex items-center justify-center bg-[#04070d] text-xs text-slate-400">
        {webglError}
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="w-full h-full cursor-grab active:cursor-grabbing select-none"
      title="Drag to rotate · Scroll to zoom"
    />
  );
};
