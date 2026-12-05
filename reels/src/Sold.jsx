// "Just sold" Story: photo slam -> SOLD stamp with shake -> packing cut scene (box closes, tape, label)
// -> "New finds every day" end card. Text is only the item title (real sale data). ~6 s.
import React from 'react';
import { AbsoluteFill, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig, Easing, Audio } from 'remotion';
import { loadFont } from '@remotion/fonts';

const GREEN = '#0B3D24', GOLD = '#FFC72C', CREAM = '#FFF6E0', RED = '#D62A1E', KRAFT = '#C9995B', KRAFT_D = '#A97A40';
loadFont({ family: 'Jakarta', url: staticFile('fonts/jakarta-800.woff2'), weight: '800' });
loadFont({ family: 'Mono', url: staticFile('fonts/mono-700.woff2'), weight: '700' });
const src = (s) => (s && /^https?:/.test(s) ? s : staticFile(s));

const A = 54, B = 72, C = 54;                       // photo+stamp, packing scene, end card (frames)
export const soldDuration = () => A + B + C;
const SAFE_TOP = 300, SAFE_BOTTOM = 440;   // inside Instagram's UI and the feed's 4:5 crop (see Reel.jsx)

const StampScene = ({ photo, title }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const zoom = interpolate(f, [0, A], [1.06, 1.0], { easing: Easing.out(Easing.cubic) });   // photo is a full fitted frame
  const hit = spring({ frame: f - 10, fps, config: { damping: 8, stiffness: 260 } });
  const shake = f > 10 && f < 22 ? Math.sin(f * 2.3) * (22 - f) * 1.6 : 0;
  return (
    <AbsoluteFill style={{ transform: `translate(${shake}px, ${shake * 0.6}px)` }}>
      <AbsoluteFill style={{ overflow: 'hidden' }}>
        <Img src={src(photo)} style={{ width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${zoom})` }} />
      </AbsoluteFill>
      <AbsoluteFill style={{ background: 'linear-gradient(180deg, rgba(0,0,0,.55), rgba(0,0,0,0) 35%, rgba(0,0,0,0) 60%, rgba(0,0,0,.55))' }} />
      <AbsoluteFill style={{ padding: `${SAFE_TOP}px 64px`, justifyContent: 'flex-start' }}>
        <div style={{ fontFamily: 'Jakarta', fontWeight: 800, fontSize: title.length > 60 ? 56 : title.length > 40 ? 64 : 78, color: '#fff', lineHeight: 1.05, overflowWrap: 'anywhere',
          textShadow: '0 6px 28px rgba(0,0,0,.6)' }}>{title}</div>
      </AbsoluteFill>
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ transform: `scale(${3 - 2 * hit}) rotate(-12deg)`, opacity: Math.min(1, hit * 1.4),
          border: `16px solid ${RED}`, color: RED, fontFamily: 'Jakarta', fontWeight: 800, fontSize: 230, padding: '0 50px',
          borderRadius: 26, background: 'rgba(255,255,255,.82)', letterSpacing: 6, boxShadow: '0 20px 60px rgba(0,0,0,.45)' }}>SOLD</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// Animated packing: flaps fold shut, tape pulls across, label slaps on. Implies the item is on its way.
const PackScene = () => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const drop = spring({ frame: f, fps, config: { damping: 14, stiffness: 140 } });
  const flapL = interpolate(f, [8, 22], [-150, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.back(1.6)) });
  const flapR = interpolate(f, [14, 28], [150, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.back(1.6)) });
  const tape = interpolate(f, [28, 40], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic) });
  const label = spring({ frame: f - 42, fps, config: { damping: 9, stiffness: 240 } });
  const word = spring({ frame: f - 46, fps, config: { damping: 12 } });
  const W = 880, H = 560;
  return (
    <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 45%, #1d5a3a, ${GREEN} 70%)`, alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ position: 'relative', width: W, height: H, transform: `translateY(${(1 - drop) * -900}px)` }}>
        {/* box body */}
        <div style={{ position: 'absolute', inset: 0, background: KRAFT, borderRadius: 10, boxShadow: '0 40px 80px rgba(0,0,0,.45)' }} />
        {/* flaps (fold down onto the top edge) */}
        <div style={{ position: 'absolute', left: 0, top: -2, width: W / 2, height: 200, background: KRAFT_D, transformOrigin: 'top left',
          transform: `perspective(900px) rotateX(${flapL}deg)`, borderRadius: '8px 0 0 0' }} />
        <div style={{ position: 'absolute', right: 0, top: -2, width: W / 2, height: 200, background: KRAFT_D, transformOrigin: 'top right',
          transform: `perspective(900px) rotateX(${-flapR}deg)`, borderRadius: '0 8px 0 0' }} />
        {/* tape */}
        <div style={{ position: 'absolute', left: W / 2 - 60, top: -4, width: 120, height: H * tape + 8, background: 'rgba(214,190,140,.85)',
          borderLeft: '2px solid rgba(255,255,255,.35)', borderRight: '2px solid rgba(255,255,255,.35)' }} />
        {/* label */}
        <div style={{ position: 'absolute', left: 90, top: 250, width: 400, height: 230, background: CREAM, borderRadius: 10,
          transform: `scale(${label}) rotate(-5deg)`, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
          boxShadow: '0 6px 16px rgba(0,0,0,.25)' }}>
          <Img src={staticFile('logo.png')} style={{ width: 270 }} />
          <div style={{ fontFamily: 'Mono', fontSize: 28, color: GREEN, marginTop: 6 }}>SANTA CRUZ, CA</div>
        </div>
      </div>
      <div style={{ position: 'absolute', bottom: SAFE_BOTTOM + 40, fontFamily: 'Jakarta', fontWeight: 800, fontSize: 84, color: '#fff',
        transform: `translateY(${(1 - word) * 60}px)`, opacity: word }}>Off to a new home</div>
    </AbsoluteFill>
  );
};

const EndScene = () => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const p = spring({ frame: f, fps, config: { damping: 12 } });
  return (
    <AbsoluteFill style={{ background: GREEN, alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ fontFamily: 'Mono', fontSize: 40, color: GOLD, letterSpacing: 6, opacity: p }}>DON'T MISS THE NEXT ONE</div>
      <div style={{ fontFamily: 'Jakarta', fontWeight: 800, fontSize: 96, color: '#fff', textAlign: 'center', lineHeight: 1.05, marginTop: 20,
        transform: `scale(${0.85 + 0.15 * p})` }}>New finds<br />every day</div>
      <Img src={staticFile('logo.png')} style={{ width: 420, marginTop: 50, opacity: p }} />
      <div style={{ fontFamily: 'Mono', fontSize: 40, color: GOLD, marginTop: 20 }}>Link in bio · thriftyflippaz.com</div>
    </AbsoluteFill>
  );
};

export const Sold = ({ title, photo, music }) => {
  const { durationInFrames } = useVideoConfig();
  return (
    <AbsoluteFill style={{ background: GREEN }}>
      {music ? <Audio src={src(music)} volume={(f) => interpolate(f, [0, 8, durationInFrames - 15, durationInFrames], [0, 1, 1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })} /> : null}
      <Sequence durationInFrames={A}><StampScene photo={photo} title={title} /></Sequence>
      <Sequence from={A} durationInFrames={B}><PackScene /></Sequence>
      <Sequence from={A + B} durationInFrames={C}><EndScene /></Sequence>
    </AbsoluteFill>
  );
};
