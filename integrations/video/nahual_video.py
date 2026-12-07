"""Text to vertical short video (720x1280 MP4), free and offline.

    pip install pillow numpy      (and ffmpeg in PATH)
    python nahual_video.py "Your text" out.mp4 --style night|pulse|duel

Upload the result to Nahual: POST /api/media (field "file"), then POST /api/posts with media_id.
"""
import argparse
import math
import os
import subprocess
import tempfile
import wave
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, SR = 720, 1280, 24, 44100
HERE = os.path.dirname(os.path.abspath(__file__))
STYLES = {
    # fondo oscuro, color vivo, color secundario
    'night': ((10, 4, 8), (190, 30, 62), (70, 10, 60)),
    'pulse': ((4, 14, 10), (52, 211, 153), (14, 80, 110)),
    'duel': ((8, 8, 20), (96, 120, 255), (240, 140, 40)),
}


def font(name, size):
    for p in (os.path.join(HERE, name), os.path.join(HERE, '..', '..', 'public', 'fonts', name)):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    for p in ('DejaVuSans-Bold.ttf', 'arialbd.ttf', 'Arial Bold.ttf'):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def layout(text, box_w, box_h):
    """Letra más grande que cabe; regresa [(palabra, x, y)]."""
    paras = [p.split() for p in text.split('\n')]
    for size in range(84, 33, -2):
        f = font('texto.ttf', size)
        space, lh = f.getlength(' '), size * 1.28
        lines = []
        for words in paras:
            line, w = [], 0
            for wd in words:
                wl = f.getlength(wd)
                if line and w + space + wl > box_w:
                    lines.append((line, w))
                    line, w = [], 0
                w += (space if line else 0) + wl
                line.append(wd)
            lines.append((line, w))
        if len(lines) * lh <= box_h and max(w for _, w in lines) <= box_w:
            break
    out, y = [], (H - len(lines) * lh) / 2 + 30
    for line, w in lines:
        x = (W - w) / 2
        for wd in line:
            out.append((wd, x, y))
            x += f.getlength(wd) + space
        y += lh
    return f, out


def hexagon(cx, cy, r, a):
    return [(cx + r * math.cos(a + k * math.pi / 3), cy + r * math.sin(a + k * math.pi / 3)) for k in range(6)]


def make_audio(path, dur, times, style, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(int(dur * SR)) / SR
    mix = np.zeros_like(t)
    if style == 'night':
        base = rng.choice([49.0, 51.9, 55.0])
        for k, g in ((1, .5), (1.007, .4), (1.5, .16), (2.12, .12)):
            mix += g * np.sin(2 * np.pi * base * k * t + 1.5 * np.sin(2 * np.pi * .13 * k * t))
        air = np.convolve(rng.normal(0, 1, len(t)), np.ones(90) / 90, 'same')
        mix = mix * .5 + air * (0.3 + 1.4 * (t / dur) ** 2)
        for b in np.arange(.4, dur - .3, 1.05):
            for off, g in ((0, 1), (.27, .7)):
                u = t - b - off
                m = (u > 0) & (u < .4)
                mix[m] += g * 1.2 * np.sin(2 * np.pi * (62 - 40 * u[m]) * u[m]) * np.exp(-14 * u[m])
    else:
        root = rng.choice([196.0, 220.0, 246.9])
        for k in (1, 1.5, 2.25 if style == 'pulse' else 1.888):
            mix += .16 * np.sin(2 * np.pi * root / 2 * k * t) * (1 + .3 * np.sin(2 * np.pi * .25 * k * t))
        scale = [1, 9 / 8, 5 / 4, 3 / 2, 5 / 3, 2] if style == 'pulse' else [1, 6 / 5, 4 / 3, 3 / 2, 9 / 5, 2]
        for tm in times:
            u = t - tm
            m = (u > 0) & (u < 1.4)
            fr = root * 2 * rng.choice(scale)
            mix[m] += .3 * (np.sin(2 * np.pi * fr * u[m]) + .3 * np.sin(4 * np.pi * fr * u[m])) * np.exp(-4.5 * u[m])
    mix *= np.minimum(1, np.minimum(t / .25, (dur - t) / .6))
    mix = np.tanh(mix / np.abs(mix).max() * 1.4) * .6
    with wave.open(path, 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((mix * 32767).astype('<i2').tobytes())


def render(text, out, style='pulse', tag='', crf=27):
    seed = zlib.crc32(text.encode())
    rng = np.random.default_rng(seed)
    dark, vivid, second = (np.array(c, float) for c in STYLES[style])
    f, words = layout(text, W - 130, 640)
    step = min(.32, 5.5 / len(words))
    times = [.15 + i * step for i in range(len(words))]
    dur = max(6.0, times[-1] + 3.2)
    n = int(dur * FPS)

    gh, gw = 160, 90
    yy, xx = np.mgrid[0:gh, 0:gw] / gw
    waves = [(rng.uniform(1.2, 4), rng.uniform(0, 6.28), rng.uniform(.25, .8) * rng.choice([-1, 1])) for _ in range(5)]
    vig = np.clip(1.25 - ((xx - .5) ** 2 * 2.4 + (yy - .89) ** 2 * .9), .12, 1)[..., None]
    logo, small = font('michroma.ttf', 27), font('texto.ttf', 27)
    pts = rng.uniform(0, 1, (26, 4))

    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, 'a.wav')
        make_audio(wav, dur, times, style, seed)
        ff = subprocess.Popen(
            ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-i', wav,
             '-c:v', 'libx264', '-preset', 'slow', '-crf', str(crf), '-maxrate', '1400k', '-bufsize', '2800k', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', '-b:a', '80k', '-shortest', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
        glitches = rng.uniform(times[-1] * .5, dur - .6, 3) if style == 'night' else []
        for i in range(n):
            t = i / FPS
            p = sum(np.sin(k * (xx * math.cos(a) + yy * math.sin(a)) * 3 + v * t * 2 + np.sin(yy * 3 + t * v)) for k, a, v in waves) / 5
            q = (p + 1) / 2
            beat = math.exp(-4 * ((t - .4) % 1.05)) if style == 'night' else .5 + .5 * math.sin(t * 2)
            mixc = second * (1 - q[..., None]) + vivid * q[..., None]
            if style == 'duel':
                side = 1 / (1 + np.exp(-14 * (xx - .5 + .12 * np.sin(yy * 4 + t))))[..., None]
                mixc = vivid * (1 - side) + second * side
            bg = (dark + mixc * (q[..., None] ** 2) * (.62 + .2 * beat)) * vig
            img = Image.fromarray(np.clip(bg, 0, 255).astype('uint8')).resize((W, H), Image.BICUBIC)
            d = ImageDraw.Draw(img, 'RGBA')
            for px, py, ps, pv in pts:
                y = ((py - t * (.02 + pv * .05)) % 1) * H
                d.polygon(hexagon(px * W + 14 * math.sin(t + pv * 9), y, 3 + ps * 9, pv * 6 + t * .4), outline=(255, 255, 255, int(20 + 45 * pv)))
            # emblema
            col = tuple(int(c) for c in np.minimum(vivid * 1.15, 255))
            r = 62 + 6 * beat
            d.polygon(hexagon(W / 2, 215, r, math.pi / 6 + t * .25), outline=col + (255,), width=7)
            d.polygon(hexagon(W / 2, 215, r * .42, math.pi / 6 - t * .5), fill=col + (int(150 + 100 * beat),))
            if tag:
                d.text((W / 2, 325), tag, font=small, fill=(255, 255, 255, 190), anchor='mm')
            # palabras una por una
            for (wd, x, y), tm in zip(words, times):
                k = min(1, max(0, (t - tm) / .3))
                if k <= 0:
                    continue
                e = 1 - (1 - k) ** 3
                fresh = max(0, 1 - (t - tm) / .7)
                c = tuple(int(255 * (1 - fresh * .55) + v * fresh * .55) for v in col)
                yy0 = y + 22 * (1 - e)
                d.text((x + 2, yy0 + 3), wd, font=f, fill=(0, 0, 0, int(170 * e)))
                d.text((x, yy0), wd, font=f, fill=c + (int(255 * e),))
            d.text((W / 2, H - 205), 'NAHUAL', font=logo, fill=(255, 255, 255, 150), anchor='mm')
            d.rectangle([0, H - 6, int(W * i / n), H], fill=col + (200,))
            for g in glitches:
                if 0 <= t - g < .16:
                    a = np.array(img)
                    a[..., 0] = np.roll(a[..., 0], 12, 1)
                    a[..., 2] = np.roll(a[..., 2], -12, 1)
                    for _ in range(5):
                        y0, hh = int(rng.integers(0, H - 60)), int(rng.integers(8, 60))
                        a[y0:y0 + hh] = np.roll(a[y0:y0 + hh], int(rng.integers(-60, 60)), 1)
                    img = Image.fromarray(a)
            ff.stdin.write(np.asarray(img.convert('RGB')).tobytes())
        ff.stdin.close()
        if ff.wait():
            raise SystemExit('ffmpeg failed')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Text to vertical short video')
    ap.add_argument('text')
    ap.add_argument('out')
    ap.add_argument('--style', choices=list(STYLES), default='pulse')
    ap.add_argument('--tag', default='', help='small line above the text')
    a = ap.parse_args()
    render(a.text, a.out, a.style, a.tag)
