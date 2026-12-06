/*
 * The globe (React Three Fiber + drei). Earth is a dark sphere with a faint graticule and a rim
 * glow; the catalog is one Points cloud coloured by object kind. Selecting a conjunction draws
 * both ±48 min tracks, marks the TCA and eases the camera over it.
 */
import { useEffect, useMemo, useRef } from "react"
import { Canvas, useFrame, useThree } from "@react-three/fiber"
import { Line, OrbitControls } from "@react-three/drei"
import * as THREE from "three"
import type { Catalog, EventDetail, Vec3 } from "@/lib/api"
import { KIND_HEX, RE } from "@/lib/format"

const toV = (p: Vec3 | number[]) => new THREE.Vector3(p[0] / RE, p[2] / RE, -p[1] / RE)

const earthVert = /* glsl */ `varying vec3 vN; varying vec3 vP;
void main(){ vN = normalize(normalMatrix*normal); vP = position; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }`
const earthFrag = /* glsl */ `varying vec3 vN; varying vec3 vP;
void main(){
  float lat = asin(clamp(vP.y, -1., 1.)), lon = atan(vP.z, vP.x);
  float g = max(smoothstep(.988, 1., cos(lat*18.)), smoothstep(.988, 1., cos(lon*18.)));
  float rim = pow(1. - abs(vN.z), 3.);
  vec3 base = vec3(.035,.055,.085) + g*vec3(.05,.09,.12) + rim*vec3(.10,.30,.40);
  gl_FragColor = vec4(base, 1.);
}`

function Earth() {
  return (
    <>
      <mesh>
        <sphereGeometry args={[1, 96, 96]} />
        <shaderMaterial vertexShader={earthVert} fragmentShader={earthFrag} />
      </mesh>
      <mesh>
        <sphereGeometry args={[1.06, 64, 64]} />
        <meshBasicMaterial color="#7dd3e8" transparent opacity={0.03} side={THREE.BackSide} />
      </mesh>
    </>
  )
}

function CatalogPoints({ cat }: { cat: Catalog }) {
  const geo = useRef<THREE.BufferGeometry>(null)
  const n = cat.n
  const colors = useMemo(() => {
    const out = new Float32Array(n * 3)
    cat.kind.forEach((k, i) => { const c = new THREE.Color(KIND_HEX[k]); out.set([c.r, c.g, c.b], i * 3) })
    return out
  }, [n, cat.kind])
  const positions = useMemo(() => new Float32Array(n * 3), [n])

  useEffect(() => {
    for (let i = 0; i < n; i++) {
      positions[i * 3] = cat.pos[i * 3] / RE
      positions[i * 3 + 1] = cat.pos[i * 3 + 2] / RE
      positions[i * 3 + 2] = -cat.pos[i * 3 + 1] / RE
    }
    const a = geo.current?.getAttribute("position")
    if (a) a.needsUpdate = true
  }, [cat, n, positions])

  return (
    <points>
      <bufferGeometry ref={geo}>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
        <bufferAttribute attach="attributes-color" args={[colors, 3]} />
      </bufferGeometry>
      <pointsMaterial size={0.013} vertexColors transparent opacity={0.92} sizeAttenuation />
    </points>
  )
}

function Encounter({ ev }: { ev: EventDetail }) {
  const tracks = useMemo(() => ev.tracks.map((t) => t.map(toV)), [ev])
  const tca = useMemo(() => toV(ev.r1), [ev])
  return (
    <group>
      <Line points={tracks[0]} color={KIND_HEX[ev.kinds[0]]} lineWidth={1.6} transparent opacity={0.95} />
      <Line points={tracks[1]} color={KIND_HEX[ev.kinds[1]]} lineWidth={1.6} transparent opacity={0.95} />
      <mesh position={tca}>
        <sphereGeometry args={[0.016, 20, 20]} />
        <meshBasicMaterial color="#ff5c6c" />
      </mesh>
      <mesh position={tca}>
        <ringGeometry args={[0.03, 0.036, 48]} />
        <meshBasicMaterial color="#ff5c6c" transparent opacity={0.6} side={THREE.DoubleSide} />
      </mesh>
    </group>
  )
}

/** Ease the camera to look down on the TCA whenever the selection changes. */
function FlyTo({ target }: { target: THREE.Vector3 | null }) {
  const { camera } = useThree()
  const goal = useRef<THREE.Vector3 | null>(null)
  useEffect(() => { goal.current = target ? target.clone().normalize().multiplyScalar(2.5) : null }, [target])
  useFrame((_, dt) => {
    if (!goal.current) return
    camera.position.lerp(goal.current, 1 - Math.exp(-dt * 3))
    if (camera.position.distanceTo(goal.current) < 0.005) goal.current = null
  })
  return null
}

export function Globe({ cat, ev }: { cat?: Catalog; ev?: EventDetail }) {
  const target = useMemo(() => (ev ? toV(ev.r1) : null), [ev])
  return (
    <Canvas camera={{ position: [2.2, 1.6, 3.4], fov: 45, near: 0.01, far: 100 }} dpr={[1, 2]} gl={{ antialias: true }}>
      <Earth />
      {cat && <CatalogPoints cat={cat} />}
      {ev && <Encounter ev={ev} />}
      <FlyTo target={target} />
      <OrbitControls enableDamping minDistance={1.3} maxDistance={9} enablePan={false} />
    </Canvas>
  )
}
