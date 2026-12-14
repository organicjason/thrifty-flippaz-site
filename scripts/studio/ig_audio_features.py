"""Non-reproducing measurements of temporary Instagram previews. No files or playback."""
import os
import subprocess
import urllib.parse
import urllib.request


def stats(pcm, cuts_ms, duration_ms):
    import numpy as np
    # 16 kHz mono, 32 ms windows with 10 ms hop. Separate kick and full-band transients.
    samples = np.frombuffer(pcm, dtype='<f4')
    if len(samples) < 16000*8 or not np.all(np.isfinite(samples)):
        return None
    windows = np.lib.stride_tricks.sliding_window_view(samples, 512)[::160]
    mag = np.abs(np.fft.rfft(windows*np.hanning(512), axis=1))
    avg = mag.mean(axis=0)
    if avg.sum() < .001:
        return None
    bass = avg[2:7].sum()/avg[1:].sum()
    bright = avg[90:].sum()/avg[1:].sum()
    delta = np.maximum(0, np.diff(np.log1p(mag), axis=0))
    flux = delta[:, 1:].mean(axis=1) + .15 * delta[:, 2:7].mean(axis=1)
    pulse = np.maximum(0, flux-np.median(flux))
    pulse = np.minimum(pulse, np.percentile(pulse, 99.8))
    z = pulse - pulse.mean()
    if np.dot(z, z) < 1e-7:
        return None
    # Estimate the dominant pulse across a broad range before testing the target tempo.
    ac = np.correlate(z, z, 'full')[len(z)-1:]
    ac /= ac[0]
    lags = np.arange(36, 106)
    strength = ac[lags] + .48*ac[2*lags] + .22*ac[3*lags]
    lag = int(lags[np.argmax(strength)])
    bpm = 6000 / lag
    if bpm > 136 and ac[2*lag] >= .65*ac[lag]:
        bpm /= 2
    # Count actual attack peaks near the edit boundaries. No time shifting or remixing.
    peaks = np.where((pulse[1:-1] > pulse[:-2]) & (pulse[1:-1] >= pulse[2:]) &
                     (pulse[1:-1] > np.percentile(pulse, 90)))[0]+1
    if not len(peaks):
        return None
    hits = [t for t in cuts_ms if t+90 < len(pulse)*10]
    aligned = sum(int(np.min(np.abs(peaks*10+26-t)) <= 75) for t in hits)
    return dict(bpm=round(float(bpm), 1), pulse=round(float(ac[lag]), 3),
                low=round(float(bass), 3), bright=round(float(bright), 3),
                attacks_per_s=round(len(peaks)*100/len(pulse), 2),
                cuts_near_attack=aligned, cuts_checked=len(hits),
                measured_ms=min(duration_ms, len(samples)//16))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError('No redirects')


def safe_url(url):
    u = urllib.parse.urlsplit(url)
    return (u.scheme == 'https' and not u.username and not u.password and u.port in (None, 443)
            and (u.hostname or '').endswith(('.fbcdn.net', '.cdninstagram.com', '.facebook.com')))


def measure(url, brief):
    if not url:
        return 'unavailable'
    try:
        if not safe_url(url):
            return 'unsupported_origin'
        # Never send the account token to a media server. Discard bytes immediately after analysis.
        with urllib.request.build_opener(NoRedirect).open(url, timeout=7) as response:
            data = response.read(6*1024*1024)
        seconds = min(45, brief['duration_ms']/1000)
        decoded = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'pipe',
                                  '-threads', '1', '-i', 'pipe:0', '-vn', '-t', str(seconds), '-ac', '1',
                                  '-ar', '16000', '-f', 'f32le', 'pipe:1'], input=data, capture_output=True,
                                 env={'PATH': os.defpath}, timeout=12)
        return stats(decoded.stdout, brief['cuts_ms'], brief['duration_ms']) or 'unmeasurable'
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return 'unavailable'


def fit(m, target):
    if m['pulse'] < .08 or m['bpm'] < target[0] or m['bpm'] > target[1]:
        return None
    if m['low'] < .09 or m['bright'] > .32:
        return None
    return (min(m['pulse'], .5)*12 + min(m['low'], .36)*14 - m['bright']*12
            + 6*m['cuts_near_attack']/max(m['cuts_checked'], 1)
            - abs(m['bpm'] - sum(target)/2)*.18)
