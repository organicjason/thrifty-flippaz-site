import React from 'react';
import { Composition } from 'remotion';
import { Reel, reelDuration } from './Reel';
import { Sold, soldDuration } from './Sold';

const sample = {
  title: 'Vintage 1980s Washington Redskins Sweater',
  detail: "Cliff Engle Pro Line, Men's M",
  price: 85,
  chips: ['Cliff Engle Ltd.', '1980s', 'Good'],
  photos: [],
  music: null,
};

export const Root = () => (
  <>
  <Composition
    id="Sold"
    component={Sold}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={soldDuration()}
    defaultProps={{ title: 'Vintage Kantex Leathers suede trucker jacket', photo: 'logo.png', music: null }}
  />
  <Composition
    id="Reel"
    component={Reel}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={reelDuration(sample)}
    defaultProps={sample}
    calculateMetadata={({ props }) => ({ durationInFrames: reelDuration(props) })}
  />
  </>
);
