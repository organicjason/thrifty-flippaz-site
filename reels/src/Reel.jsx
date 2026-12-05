// Thrifty Flippaz Reel: 1.5 s hook -> fast detail cuts with info chips -> price reveal -> end card.
// All text comes from the listing (title, detail, price, chips). Photos arrive as full 9:16 frames:
// the whole photo on a blurred fill (scripts/make_media.py fit_frame), so nothing is cropped off.
import React from 'react';
import {
  AbsoluteFill, Audio, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig, Easing,
} from 'remotion';
import { loadFont } from '@remotion/fonts';

const GREEN = '#0B3D24', GOLD = '#FFC72C', CREAM = '#FFF6E0', INK = '#111';
loadFont({ family: 'Jakarta', url: staticFile('fonts/jakarta-800.woff2'), weight: '800' });
loadFont({ family: 'Mono', url: staticFile('fonts/mono-700.woff2'), weight: '700' });

const staticSrc = (s) => (s && /^https?:/.test(s) ? s : staticFile(s));
const HOOK = 48, CUT = 22, PRICE = 36, END = 42;
export const reelDuration = (p) => HOOK + Math.max(0, (p.photos || []).length - 1) * CUT + PRICE + END;

// Instagram covers ~220 px at the top and ~420 px at the bottom with its own UI, and the feed and
// profile grid show only the middle 4:5 / 3:4 (top and bottom ~285 px cut). Keep text inside both.
const SAFE_TOP = 300, SAFE_BOTTOM = 440, SIDE = 64;
const titleSize = (t) => (t.length > 60 ? 62 : t.length > 40 ? 74 : 90);

const Photo = ({ src, dir = 1, len, punch = false }) => {
  const f = useCurrentFrame();
  // gentle motion only: the frame already holds the whole photo, so big zooms would crop it again
  const s = punch
    ? interpolate(f, [0, 10, len], [1.1, 1.02, 1.0], { extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) })
    : interpolate(f, [0, len], [1.0, 1.04]);
  const x = punch ? 0 : interpolate(f, [0, len], [dir * -10, dir * 10]);
  const whip = punch ? 0 : interpolate(f, [0, 5], [dir * 120, 0], { extrapolateRight: 'clamp', easing: Easing.out(Easing.quad) });
  const blur = punch ? 0 : interpolate(f, [0, 5], [18, 0], { extrapolateRight: 'clamp' });
  return (
    <AbsoluteFill style={{ overflow: 'hidden', background: INK }}>
      <Img src={src} style={{ width: '100%', height: '100%', objectFit: 'cover',
        transform: `translateX(${x + whip}px) scale(${s})`, filter: `blur(${blur}px)` }} />
    </AbsoluteFill>
  );
};

const Shade = ({ top = 0.55, bottom = 0.65 }) => (
  <AbsoluteFill style={{ background: `linear-gradient(180deg, rgba(0,0,0,${top}) 0%, rgba(0,0,0,0) 32%, rgba(0,0,0,0) 58%, rgba(0,0,0,${bottom}) 100%)` }} />
);

const Hook = ({ title, detail, price }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const up = 0.55 + 0.45 * spring({ frame: f, fps, config: { damping: 14, stiffness: 180 } });
  const tag = spring({ frame: f - 10, fps, config: { damping: 10, stiffness: 200 } });
  return (
    <AbsoluteFill style={{ padding: `${SAFE_TOP}px ${SIDE}px ${SAFE_BOTTOM}px`, justifyContent: 'flex-start' }}>
      <div style={{ transform: `translateY(${(1 - up) * 120}px)` }}>
        <div style={{ fontFamily: 'Mono', fontSize: 34, color: GOLD, letterSpacing: 4, marginBottom: 14 }}>JUST FOUND · SANTA CRUZ</div>
        <div style={{ fontFamily: 'Jakarta', fontWeight: 800, fontSize: titleSize(title), lineHeight: 1.04,
          overflowWrap: 'anywhere',
          color: '#fff', textShadow: '0 6px 30px rgba(0,0,0,.6)' }}>{title}</div>
        {detail ? <div style={{ fontFamily: 'Jakarta', fontWeight: 800, fontSize: 44, color: CREAM, marginTop: 18,
          textShadow: '0 4px 20px rgba(0,0,0,.6)' }}>{detail}</div> : null}
      </div>
      <div style={{ alignSelf: 'flex-start', marginTop: 28, transform: `scale(${tag}) rotate(-4deg)`, transformOrigin: 'left center',
        background: GOLD, color: GREEN, fontFamily: 'Jakarta', fontWeight: 800, fontSize: 72, padding: '8px 30px',
        borderRadius: 16, boxShadow: '0 8px 30px rgba(0,0,0,.4)' }}>${price}</div>
    </AbsoluteFill>
  );
};

const Chip = ({ text }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  // settles in ~4 frames and starts on screen, so the label is readable for the whole cut
  const p = spring({ frame: f, fps, config: { damping: 20, stiffness: 420 } });
  return (
    <AbsoluteFill style={{ justifyContent: 'flex-end', padding: `0 ${SIDE}px ${SAFE_BOTTOM + 20}px` }}>
      <div style={{ alignSelf: 'flex-start', maxWidth: 1080 - 2 * SIDE, boxSizing: 'border-box', opacity: Math.min(1, p * 1.5),
        transform: `translateX(${(1 - p) * -40}px)`, lineHeight: 1.15,
        background: GREEN, color: GOLD, fontFamily: 'Mono', fontWeight: 700, fontSize: text.length > 22 ? 42 : 52, padding: '16px 32px',
        borderRadius: 40, border: `3px solid ${GOLD}`, boxShadow: '0 8px 26px rgba(0,0,0,.45)' }}>{text}</div>
    </AbsoluteFill>
  );
};

const PriceReveal = ({ price }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const p = spring({ frame: f, fps, config: { damping: 9, stiffness: 180 } });
  return (
    <AbsoluteFill style={{ background: 'rgba(11,61,36,.82)', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ fontFamily: 'Mono', fontSize: 40, color: CREAM, letterSpacing: 6, opacity: p }}>PRICE</div>
      <div style={{ fontFamily: 'Jakarta', fontWeight: 800, fontSize: 260, color: GOLD, transform: `scale(${p})`,
        textShadow: '0 10px 40px rgba(0,0,0,.5)' }}>${price}</div>
      <div style={{ fontFamily: 'Mono', fontSize: 38, color: CREAM, opacity: p }}>Pickup in Santa Cruz · ships US</div>
    </AbsoluteFill>
  );
};

const EndCard = () => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const p = spring({ frame: f, fps, config: { damping: 12 } });
  return (
    <AbsoluteFill style={{ background: GREEN, alignItems: 'center', justifyContent: 'center' }}>
      <Img src={staticFile('logo.png')} style={{ width: 640, transform: `scale(${0.8 + 0.2 * p})`, opacity: p }} />
      <div style={{ fontFamily: 'Jakarta', fontWeight: 800, fontSize: 64, color: '#fff', marginTop: 40 }}>Link in bio to buy</div>
      <div style={{ fontFamily: 'Mono', fontSize: 40, color: GOLD, marginTop: 16 }}>thriftyflippaz.com</div>
    </AbsoluteFill>
  );
};

export const Reel = ({ title, detail, price, chips = [], photos = [], music }) => {
  const { durationInFrames } = useVideoConfig();
  const rest = photos.slice(1);
  const priceStart = HOOK + rest.length * CUT;
  const priceText = Number(price) % 1 ? Number(price).toFixed(2) : String(price);
  return (
    <AbsoluteFill style={{ background: INK }}>
      {music ? <Audio src={staticSrc(music)} volume={(f) => interpolate(f, [0, 10, durationInFrames - 20, durationInFrames], [0, 1, 1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })} /> : null}
      <Sequence durationInFrames={HOOK}>
        <Photo src={staticSrc(photos[0])} punch len={HOOK} /><Shade top={0.7} /><Hook title={title} detail={detail} price={priceText} />
      </Sequence>
      {rest.map((src, i) => (
        <Sequence key={i} from={HOOK + i * CUT} durationInFrames={CUT}>
          <Photo src={staticSrc(src)} dir={i % 2 ? 1 : -1} len={CUT} /><Shade top={0.2} bottom={0.55} />
          {chips[i] ? <Chip text={chips[i]} /> : null}
        </Sequence>
      ))}
      <Sequence from={priceStart} durationInFrames={PRICE}>
        <Photo src={staticSrc(photos[photos.length - 1])} len={PRICE} /><PriceReveal price={priceText} />
      </Sequence>
      <Sequence from={priceStart + PRICE} durationInFrames={END}><EndCard /></Sequence>
    </AbsoluteFill>
  );
};
