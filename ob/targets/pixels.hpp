// Inverse costume mapping. Pixels are packed RRGGBBAA; zero means transparent.
#include <fstream>
using Pixel = uint32_t;
inline Pixel rgb(const string &c) {
  return (uint32_t(strtoul(c.c_str() + (c[0] == '#'), nullptr, 16)) << 8) | 255;
}
inline Pixel over(Pixel src, Pixel dst) {
  int a = src & 255;
  Pixel out = 255;
  for (int shift : {8, 16, 24})
    out |=
        (((src >> shift & 255) * a + (dst >> shift & 255) * (255 - a) + 127) /
         255)
        << shift;
  return out;
}
struct Bitmap {
  int w, h;
  double cx, cy, res;
  vector<unsigned char> data;
  Bitmap(const Row &c)
      : w(c.at(5).i()), h(c.at(6).i()), cx(c[7].num()), cy(c[8].num()),
        res(c[9].num()) {
    if (w <= 0 || h <= 0 || int64_t(w) * h > 16777216)
      throw runtime_error("invalid bitmap dimensions");
    data.resize(size_t(w) * h * 4);
    ifstream f(c[1].str() + ".rgba", ios::binary);
    if (!f.read((char *)data.data(), data.size()))
      throw runtime_error("missing bitmap");
  }
};
inline const Bitmap &bitmap(const Row &c) {
  static map<string, Bitmap> cache;
  auto k = c[1].str();
  return cache.try_emplace(k, c).first->second;
}
inline Pixel sample(const Bitmap &b, double x, double y,
                    const map<string, double> &fx) {
  if (x < 0 || x >= b.w || y < 0 || y >= b.h)
    return 0;
  auto e = [&](const char *k) {
    auto it = fx.find(k);
    return it == fx.end() ? 0. : it->second;
  };
  double u = x / b.w, v = y / b.h;
  if (e("mosaic")) {
    double n = clamp(round((abs(e("mosaic")) + 10) / 10), 1., 512.);
    u = fmod(u * n, 1);
    v = fmod(v * n, 1);
  }
  if (e("pixelate")) {
    double n = abs(e("pixelate")) / 10;
    u = (floor(u * b.w / n) + .5) * n / b.w;
    v = (floor(v * b.h / n) + .5) * n / b.h;
  }
  if (e("whirl") || e("fisheye")) {
    double a = 2 * u - 1, d = 2 * v - 1, r = hypot(a, d),
           theta = atan2(d, a) + e("whirl") * RAD * pow(max(0., 1 - r), 2);
    if (r > 0 && r < 1)
      r = pow(r, max(0., 1 + e("fisheye") / 100));
    u = (1 + r * cos(theta)) / 2;
    v = (1 + r * sin(theta)) / 2;
  }
  auto p = &b.data[4 * (clamp(int(v * b.h), 0, b.h - 1) * b.w +
                        clamp(int(u * b.w), 0, b.w - 1))];
  double r = p[0], g = p[1], bl = p[2];
  if (e("color")) {
    double hi = max({r, g, bl}), d = hi - min({r, g, bl});
    double h = !d        ? 0
               : hi == r ? (g - bl) / d
               : hi == g ? 2 + (bl - r) / d
                         : 4 + (r - g) / d;
    h = ob_mod(h + e("color") * .03, 6);
    auto channel = [&](double phase) {
      return hi - d * clamp(min(ob_mod(h + phase, 6), 4 - ob_mod(h + phase, 6)),
                            0., 1.);
    };
    r = channel(5);
    g = channel(3);
    bl = channel(1);
  }
  auto byte = [](double v) { return Pixel(clamp(floor(v + .5), 0., 255.)); };
  double k = e("brightness") * 2.55;
  return byte(r + k) << 24 | byte(g + k) << 16 | byte(bl + k) << 8 |
         byte(p[3] * (1 - e("ghost") / 100));
}
