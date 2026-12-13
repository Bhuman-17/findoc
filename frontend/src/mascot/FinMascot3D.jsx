// frontend/src/mascot/FinMascot3D.jsx
// npm i three@0.160.1 @react-three/fiber@8.17.10     (fiber v8 = React 18)
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Component, useEffect, useMemo, useRef, useState } from 'react';
import { Color, MathUtils } from 'three';
import { MOOD_META } from './finMood';
import {EXPR} from './finAppearance';
import FinStill from './FinStill';

const { lerp } = MathUtils;

// Expression targets. eye=[scaleX,scaleY] brow>0 = angry/inward-down, <0 = worried/inward-up
// mouth: -1 frown .. +1 smile, tilt = head roll (rad), look=[x,y] gaze, bob = idle speed, shake = jitter
const NUM_KEYS = ['ex', 'ey', 'brow', 'browY', 'mouth', 'mouthW', 'tilt', 'lx', 'ly', 'bob', 'shake'];

function Robot({ mood, calm, audioLevel = 0 }) {
  const invalidate=useThree(state=>state.invalidate);
  useEffect(()=>{invalidate();},[mood,calm,audioLevel,invalidate]);
  const head = useRef(), eyeL = useRef(), eyeR = useRef(), browL = useRef(), browR = useRef();
  const mouth = useRef(), glowA = useRef(), glowB = useRef(), glowC = useRef();
  const root = useRef(), body = useRef(), armL = useRef(), armR = useRef();
  const cur = useRef({ ...EXPR.idle });
  const colors = useMemo(() => ({ now: new Color(EXPR.idle.glow), tgt: new Color() }), []);

  useFrame((state, dt) => {
    const t = calm ? 0 : state.clock.elapsedTime;
    const tgt = EXPR[mood] || EXPR.idle;
    const k = calm ? 1 : 1 - Math.pow(0.0008, Math.min(dt, 0.05));          // frame-rate independent smoothing
    const c = cur.current;
    NUM_KEYS.forEach(key => { c[key] = lerp(c[key], tgt[key], k); });
    colors.now.lerp(colors.tgt.set(tgt.glow), k);

    const bob = calm ? 0 : c.bob, shake = calm ? 0 : c.shake;
    const blink = !calm && (t % 5.7) > 5.53 ? 0.08 : 1;
    const scan = mood==='searching'?Math.sin(t*1.8)*.55:mood==='reading'?((t*.48)%1-.5)*.65:0;
    const gazeX=c.lx+scan, gazeY=c.ly+(mood==='reading'?Math.sin(t*.7)*.04:0);                    // periodic blink

    head.current.position.y = Math.sin(t * bob * 2) * 0.035;
    head.current.rotation.z = c.tilt + Math.sin(t * 45) * 0.045 * shake;
    head.current.rotation.y = gazeX * 0.3;
    head.current.rotation.x = -gazeY * 0.18;

    [eyeL, eyeR].forEach(r => r.current.scale.set(c.ex, Math.max(c.ey * blink, 0.05), 0.5));
    eyeL.current.position.x = -0.27 + gazeX * 0.07; eyeR.current.position.x = 0.27 + gazeX * 0.07;
    eyeL.current.position.y = eyeR.current.position.y = 0.06 + gazeY * 0.05;

    browL.current.rotation.z = -c.brow;  browR.current.rotation.z = c.brow;
    browL.current.position.y = browR.current.position.y = 0.3 + c.browY;

    const speech = mood === 'speaking' ? Math.max(0, Math.min(1, calm ? 0 : audioLevel)) : 0;
    const m = mood === 'speaking' ? .12 + speech * .9 : (Math.abs(c.mouth) < 0.04 ? 0.04 : c.mouth);
    mouth.current.scale.set(c.mouthW + speech * .08, m, 1);

    if (root.current) root.current.position.y = calm ? 0 : Math.sin(t * 2.2) * .018 + (mood === 'happy' || mood === 'excited' ? Math.abs(Math.sin(t * 4)) * .025 : 0);
    if (body.current) body.current.rotation.y = mood === 'searching' ? Math.sin(t * 2.5) * .08 : mood === 'speaking' ? Math.sin(t * 3.4) * .035 : 0;
    if (armL.current && armR.current) {
      let l = -.22, r = .22;
      if (mood==='searching' || mood==='reading') {l=-.3;r=.45;}
      if (mood==='greeting') {l=-.25;r=1.9+Math.sin(t*5)*.12;}
      if (mood==='verifying') {l=-.18;r=.65;}
      if (mood === 'thinking' || mood === 'calculating') { r = .9; l = -.1; }
      else if (mood === 'confused' || mood === 'unable_to_find') { l = -.72; r = .72; }
      else if (mood === 'happy' || mood === 'excited' || mood === 'confident') { l = -.48; r = .48; }
      else if (mood === 'speaking') { l = -.28 - Math.sin(t * 5) * .12; r = .28 + Math.sin(t * 5) * .12; }
      else if (mood === 'listening') { l = -.16; r = .16; }
      armL.current.rotation.z = lerp(armL.current.rotation.z, l, calm?1:k);
      armR.current.rotation.z = lerp(armR.current.rotation.z, r, calm?1:k);
    }

    [glowA, glowB, glowC].forEach(r => { r.current.color.copy(colors.now); r.current.emissive?.copy(colors.now); });
  });

  return (
    <group ref={root} position={[0, -0.1, 0]}>
      <group ref={head}>
        <mesh position={[0,0,-.02]}><torusGeometry args={[.86,.045,12,48,Math.PI]}/><meshStandardMaterial color="#23415a" roughness={.32} metalness={.65}/></mesh>
        {[-1,1].map(side=><mesh key={side} position={[side*.91,0,.015]} rotation={[0,Math.PI/2,0]}><torusGeometry args={[.13,.025,10,24]}/><meshStandardMaterial color="#58daf0" emissive="#2780a1" emissiveIntensity={.8}/></mesh>)}
        <mesh scale={[1, .88, .9]}><sphereGeometry args={[.8, 48, 48]} /><meshStandardMaterial color="#e3ecf4" roughness={.35} metalness={.15} /></mesh>
        <mesh position={[0, .04, .45]} scale={[1, .7, .5]}><sphereGeometry args={[.66, 40, 40]} /><meshStandardMaterial color="#0a1a2c" roughness={.2} metalness={.4} /></mesh>
        <mesh ref={eyeL} position={[-.27, .06, .74]}><sphereGeometry args={[.12, 24, 24]} /><meshStandardMaterial ref={glowA} emissiveIntensity={1.6} color="#5ac8fa" emissive="#5ac8fa" /></mesh>
        <mesh ref={eyeR} position={[.27, .06, .74]}><sphereGeometry args={[.12, 24, 24]} /><meshStandardMaterial ref={glowB} emissiveIntensity={1.6} color="#5ac8fa" emissive="#5ac8fa" /></mesh>
        <mesh ref={browL} position={[-.27, .3, .68]}><boxGeometry args={[.22, .035, .03]} /><meshStandardMaterial color="#9fb6cc" /></mesh>
        <mesh ref={browR} position={[.27, .3, .68]}><boxGeometry args={[.22, .035, .03]} /><meshStandardMaterial color="#9fb6cc" /></mesh>
        <group ref={mouth} position={[0, -.2, .71]}>
          <mesh rotation={[0, 0, Math.PI]} position={[0, .08, 0]}><torusGeometry args={[.16, .022, 10, 28, Math.PI]} /><meshStandardMaterial ref={glowC} emissiveIntensity={1.2} color="#5ac8fa" emissive="#5ac8fa" /></mesh>
        </group>
        <mesh position={[-.82, 0, 0]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[.17, .17, .16, 24]} /><meshStandardMaterial color="#aabfcf" metalness={.65} roughness={.28} /></mesh>
        <mesh position={[.82, 0, 0]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[.17, .17, .16, 24]} /><meshStandardMaterial color="#aabfcf" metalness={.65} roughness={.28} /></mesh>
        <mesh position={[0, .86, 0]}><cylinderGeometry args={[.018, .018, .28, 8]} /><meshStandardMaterial color="#9fb6cc" /></mesh>
        <mesh position={[0, 1.04, 0]}><sphereGeometry args={[.065, 16, 16]} /><meshStandardMaterial color="#49e5b5" emissive="#49e5b5" emissiveIntensity={1.4} /></mesh>
      </group>
      <mesh ref={body} position={[0, -1.10, 0]} scale={[1, .78, .78]}><sphereGeometry args={[.62, 32, 32]} /><meshStandardMaterial color="#cfdbe6" roughness={.4} metalness={.15} /></mesh>
      <mesh position={[0,-1.06,.5]}><circleGeometry args={[.17,32]}/><meshStandardMaterial color="#12283c"/></mesh>
      <mesh position={[0,-1.06,.51]}><torusGeometry args={[.115,.025,12,32]}/><meshStandardMaterial color="#63dcef" emissive="#248ca7" emissiveIntensity={.9}/></mesh>
      <mesh position={[0,-1.06,.52]}><circleGeometry args={[.045,24]}/><meshStandardMaterial color="#a5f3f4" emissive="#5ac8fa" emissiveIntensity={.4}/></mesh>
      {/* full-body limbs: deliberately simple procedural geometry so expressions remain lightweight */}
      <group ref={armL} position={[-.73,-1.05,0]} rotation={[0,0,-.22]}>
        <mesh position={[0,-.28,0]}><capsuleGeometry args={[.105,.48,8,16]}/><meshStandardMaterial color="#b9cad8" roughness={.42}/></mesh>
        <mesh position={[0,-.61,.02]}><sphereGeometry args={[.14,20,20]}/><meshStandardMaterial color="#27435c" metalness={.35} roughness={.38}/></mesh>
      </group>
      <group ref={armR} position={[.73,-1.05,0]} rotation={[0,0,.22]}>
        <mesh position={[0,-.28,0]}><capsuleGeometry args={[.105,.48,8,16]}/><meshStandardMaterial color="#b9cad8" roughness={.42}/></mesh>
        <mesh position={[0,-.61,.02]}><sphereGeometry args={[.14,20,20]}/><meshStandardMaterial color="#27435c" metalness={.35} roughness={.38}/></mesh>
      </group>
      <group position={[-.26,-1.73,0]}>
        <mesh position={[0,-.25,0]}><capsuleGeometry args={[.12,.42,8,16]}/><meshStandardMaterial color="#c7d5e1" roughness={.45}/></mesh>
        <mesh position={[0,-.53,.12]} scale={[1.2,.55,1.55]}><sphereGeometry args={[.18,20,20]}/><meshStandardMaterial color="#203a58" roughness={.38}/></mesh>
      </group>
      <group position={[.26,-1.73,0]}>
        <mesh position={[0,-.25,0]}><capsuleGeometry args={[.12,.42,8,16]}/><meshStandardMaterial color="#c7d5e1" roughness={.45}/></mesh>
        <mesh position={[0,-.53,.12]} scale={[1.2,.55,1.55]}><sphereGeometry args={[.18,20,20]}/><meshStandardMaterial color="#203a58" roughness={.38}/></mesh>
      </group>
    </group>
  );
}

function usePrefersReducedMotion() {
  const [r, setR] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    if (!mq) return undefined;
    const on = () => setR(mq.matches); on();
    mq.addEventListener('change', on); return () => mq.removeEventListener('change', on);
  }, []);
  return r;
}

class AvatarBoundary extends Component {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  componentDidCatch(){this.props.onFailure?.();}
  render(){return this.state.failed?this.props.fallback:this.props.children;}
}
const hasWebGL=()=>{try{const canvas=document.createElement('canvas');const context=canvas.getContext('webgl2')||canvas.getContext('webgl');if(!context)return false;context.getExtension('WEBGL_lose_context')?.loseContext();return true;}catch{return false;}};

export default function FinMascot3D({mood='idle',title,caption='',size=112,active=true,audioLevel=0}) {
  const [defaultTitle,defaultCaption]=MOOD_META[mood]||MOOD_META.idle;
  const calm=usePrefersReducedMotion();
  const [visible,setVisible]=useState(()=>!document.hidden);
  const [inView,setInView]=useState(true);
  const [canvas,setCanvas]=useState(null),[failed,setFailed]=useState(false);
  const stage=useRef(null);
  const webgl=useMemo(hasWebGL,[]);
  useEffect(()=>{const change=()=>setVisible(!document.hidden);document.addEventListener('visibilitychange',change);return()=>document.removeEventListener('visibilitychange',change);},[]);
  useEffect(()=>{if(!window.IntersectionObserver)return;const observer=new IntersectionObserver(([entry])=>setInView(entry.isIntersecting));if(stage.current)observer.observe(stage.current);return()=>observer.disconnect();},[]);
  useEffect(()=>{if(!canvas||!active)return;const lost=event=>{
    // R3F deliberately loses its context when a canvas is removed. That cleanup
    // must not permanently disable the next expanded/visible robot.
    if(!canvas.isConnected)return;
    try{event.preventDefault();}catch{/* never throw from a GPU event */}setFailed(true);
  };
  // v1.4.1: when the browser gives the GPU context back, show the live robot again instead of staying on the still image.
  const restored=()=>{try{setFailed(false);}catch{/* ignore */}};
  canvas.addEventListener('webglcontextlost',lost);canvas.addEventListener('webglcontextrestored',restored);
  return()=>{canvas.removeEventListener('webglcontextlost',lost);canvas.removeEventListener('webglcontextrestored',restored);};},[canvas,active]);
  useEffect(()=>{if(active)setFailed(false);},[active]);
  const renderLive=webgl&&!failed&&active;
  const animate=renderLive&&visible&&inView&&!calm;
  const still=<FinStill mood={mood}/>;
  return <div className={`fin-3d fin-${mood}`}>
    <div ref={stage} className="fin-3d-stage" data-render-mode={renderLive?(calm?'reduced':animate?'live':'paused'):'still'} style={{width:size,height:size}}>
      {renderLive?<AvatarBoundary fallback={still} onFailure={()=>setFailed(true)}><Canvas dpr={[1,1.5]} frameloop={animate?'always':'demand'} camera={{position:[0,-.65,7.8],fov:32}} gl={{alpha:true,antialias:true,powerPreference:'low-power'}} onCreated={({gl,camera})=>{camera.lookAt(0,-.65,0);camera.updateProjectionMatrix();setCanvas(gl.domElement);}} fallback={still}>
        <ambientLight intensity={1.1}/><directionalLight position={[2.5,3,4]} intensity={2}/><pointLight position={[-3,-1,2]} intensity={.6} color="#69bff8"/>
        <Robot mood={mood} calm={calm} audioLevel={calm?0:audioLevel}/>
      </Canvas></AvatarBoundary>:still}
    </div>
    <div className="fin-3d-copy"><strong>{title||defaultTitle}</strong><span>{caption||defaultCaption}</span></div>
  </div>;
}
