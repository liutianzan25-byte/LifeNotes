"""Generate the Jupiter / 木星书房 app icon (ICO + PNG + raw RGBA window icon)."""
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)
S = 1024
rng = np.random.default_rng(20261220)
y, x = np.mgrid[0:S, 0:S].astype(np.float32)

# ---------- rounded tile background with warm night gradient ----------
radius = 206.0
margin = 34.0
cx0, cy0 = S / 2, S / 2
# signed distance for rounded square
qx = np.abs(x - cx0) - (S / 2 - margin - radius)
qy = np.abs(y - cy0) - (S / 2 - margin - radius)
dist = np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2) + np.minimum(np.maximum(qx, qy), 0) - radius
tile_mask = np.clip(0.5 - dist, 0, 1)

u = (x + y) / (2 * S)
v = (x - y) / (2 * S)
top = np.array([48, 31, 22], dtype=np.float32)
bottom = np.array([18, 12, 10], dtype=np.float32)
bg = top[None, None, :] * (1 - u[..., None]) + bottom[None, None, :] * u[..., None]
# warm nebula glow behind the planet
d = np.sqrt((x - 512) ** 2 + (y - 470) ** 2) / 512
glow = np.exp(-(d ** 2) * 3.4)[..., None]
bg += glow * np.array([118, 64, 30], dtype=np.float32) * 0.70
# subtle vertical texture
bg += (np.sin(x / 37.0) * 1.6 + np.sin((x + y) / 53.0) * 1.2)[..., None]

stars = Image.new("RGBA", (S, S), (0, 0, 0, 0))
sd = ImageDraw.Draw(stars)
for _ in range(115):
    sx, sy = rng.uniform(70, S - 70), rng.uniform(60, S - 70)
    # keep stars mostly outside the planet, sparse anywhere else
    if math.hypot(sx - 512, sy - 492) < 365:
        continue
    rr = float(rng.choice([1.1, 1.5, 2.1, 2.8, 3.6], p=[.3, .3, .2, .14, .06]))
    a = int(rng.uniform(70, 190))
    col = (255, int(rng.uniform(210, 243)), int(rng.uniform(170, 220)), a)
    sd.ellipse((sx - rr, sy - rr, sx + rr, sy + rr), fill=col)
stars = stars.filter(ImageFilter.GaussianBlur(0.45))
bg_img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
bg_img = Image.alpha_composite(bg_img, stars)
arr = np.array(bg_img).astype(np.float32)

# orbital hairline behind planet
orbit = Image.new("RGBA", (S, S), (0, 0, 0, 0))
od = ImageDraw.Draw(orbit)
od.ellipse((135, 340, 889, 650), outline=(216, 160, 95, 44), width=4)
od.ellipse((185, 368, 839, 618), outline=(241, 206, 150, 26), width=2)
orbit = orbit.rotate(-18, resample=Image.Resampling.BICUBIC, center=(512, 512))
arr = Image.alpha_composite(Image.fromarray(arr.astype(np.uint8), "RGBA"), orbit)
arr = np.array(arr).astype(np.float32)

# ---------- Jupiter disc ----------
CX, CY, R = 512.0, 492.0, 326.0
px = x - CX
py = y - CY
rr = np.sqrt(px * px + py * py)
# subtle limb halo
halo = np.exp(-((rr - R - 12) / 34.0) ** 2) * (rr > R - 20)
arr[..., :3] += halo[..., None] * np.array([255, 175, 105]) * 0.30

# latitudinal cloud bands (north at top)
lat = py / R
# flowing distortion of the belt boundaries
warp = 0.022 * np.sin(px / R * 4.8 + 0.4) + 0.011 * np.sin(px / R * 12.5 + py / R * 4.2 + 1.1)
latw = np.clip(lat + warp, -1, 1)
stops = np.array([-1.0, -0.91, -0.80, -0.69, -0.57, -0.44, -0.33, -0.20, -0.10, 0.0, 0.11, 0.21, 0.32, 0.43, 0.55, 0.68, 0.80, 0.92, 1.0])
colors = np.array([
    [126, 94, 73], [191, 152, 114], [221, 189, 150], [176, 119, 82], [230, 201, 165],
    [169, 102, 67], [233, 205, 167], [246, 228, 198], [226, 184, 131], [248, 231, 201],
    [199, 144, 97], [235, 202, 159], [168, 103, 69], [227, 190, 148], [245, 225, 193],
    [186, 128, 86], [224, 190, 151], [197, 155, 118], [124, 90, 72]
], dtype=np.float32)
band = np.zeros((S, S, 3), dtype=np.float32)
for c in range(3):
    band[..., c] = np.interp(latw, stops, colors[:, c])
# fine flowing cream and rust streaks
streak = np.sin(latw * 68 + np.sin(px / R * 6.6) * 1.6) * 0.5 + np.sin(latw * 131 + px / R * 4.0) * 0.26
streak2 = np.sin(latw * 33 - px / R * 5.5 + 1.3)
band += streak[..., None] * np.array([12, 9, 6])
band += streak2[..., None] * np.array([8, 5, 3])

# Great Red Spot in southern tropical zone (right side as seen in many Jupiter photos)
sx, sy = CX + 122.0, CY + 138.0
ex = (x - sx) / 102.0
ey = (y - sy) / 57.0
er = np.sqrt(ex * ex + ey * ey)
# soft oval blending
spot_mask = np.clip((1.04 - er) / 0.10, 0, 1)
# slight swirl shading inside the spot
swirl = np.sin(np.arctan2(ey, ex) * 3 + er * 7.0) * 0.5 + 0.5
spot_col = np.array([164, 68, 43], dtype=np.float32)[None, None, :] * (1 - 0.25 * swirl[..., None]) + np.array([218, 117, 77], dtype=np.float32)[None, None, :] * (0.25 * swirl[..., None])
# central lighter eye
eye = np.clip((0.51 - er) / 0.30, 0, 1)
spot_col = spot_col * (1 - eye[..., None] * 0.20) + np.array([225, 138, 91], dtype=np.float32)[None, None, :] * (eye[..., None] * 0.20)
# cream collar around spot
collar = np.clip((1.24 - er) / 0.22, 0, 1) * (1 - spot_mask)
band = band * (1 - collar[..., None] * 0.32) + np.array([246, 222, 185], dtype=np.float32) * collar[..., None] * 0.32
band = band * (1 - spot_mask[..., None]) + spot_col * spot_mask[..., None]
# small white ovals
for ox, oy, rx, ry in [(-120, 120, 26, 12), (-78, 138, 18, 8), (28, -110, 22, 10), (-42, 188, 18, 8)]:
    oe = np.sqrt(((x - (CX + ox)) / rx) ** 2 + ((y - (CY + oy)) / ry) ** 2)
    om = np.clip((1.05 - oe) / 0.25, 0, 1) * 0.62
    band = band * (1 - om[..., None]) + np.array([251, 236, 210], dtype=np.float32) * om[..., None]

# sphere lighting: sun from upper-left, limb darkening, warm rim
r = np.clip(rr / R, 0, 1)
nz = np.sqrt(np.maximum(1 - r * r, 0))
light = np.clip((-px * 0.36 - py * 0.46) / R + 0.64, 0.0, 1.2)
shade = (0.50 + 0.64 * nz) * (0.78 + 0.40 * light)
shade = np.clip(shade, 0.0, 1.24)
planet_rgb = band * shade[..., None]
# warm limb scattering / rim
rim = np.exp(-((rr - R) / 11.0) ** 2) * (rr <= R + 6)
planet_rgb += rim[..., None] * np.array([255, 185, 115]) * 0.30
# soft specular flood on the lit upper-left
spec = np.clip(((-px * 0.25 - py * 0.55) / R - 0.20) / 0.62, 0, 1) ** 2
planet_rgb += spec[..., None] * np.array([255, 223, 180]) * 0.14

# anti-aliased planet mask
edge = R - rr
pmask = np.clip(edge + 0.5, 0, 1)

out_rgb = arr[..., :3] * (1 - pmask[..., None]) + planet_rgb * pmask[..., None]
out = np.zeros((S, S, 4), dtype=np.float32)
out[..., :3] = out_rgb * tile_mask[..., None] + arr[..., :3] * (1 - tile_mask[..., None])
out[..., 3] = tile_mask * 255.0
img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")
img.save(ASSETS / "icon-master.png")
img.resize((512, 512), Image.Resampling.LANCZOS).save(ASSETS / "icon-512.png")
small = img.resize((256, 256), Image.Resampling.LANCZOS)
small.save(ASSETS / "icon.png")
small.save(ASSETS / "app.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
(ASSETS / "icon.rgba").write_bytes(small.tobytes())
print("icon assets generated:", ASSETS)
