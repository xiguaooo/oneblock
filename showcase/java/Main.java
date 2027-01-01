import static java.lang.Math.*;

import java.awt.*;
import java.awt.event.*;
import java.awt.geom.AffineTransform;
import java.awt.image.BufferedImage;
import java.io.*;
import java.math.BigDecimal;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.List;
import javax.imageio.ImageIO;
import javax.sound.sampled.*;
import javax.swing.*;

/** A standalone, single scheduler-thread OB virtual machine. JDK 17+. */
public class Main {
  static Path root = Path.of("");
  static String str(Object v) {
    if (v instanceof Double d && Double.isFinite(d)) {
      if (d == 0)
        return "0";
      BigDecimal b = BigDecimal.valueOf(d).stripTrailingZeros();
      return abs(d) >= 1e-6 && abs(d) < 1e21 ? b.toPlainString()
                                             : b.toString().replace('E', 'e');
    }
    return String.valueOf(v);
  }
  static String low(Object v) { return str(v).toLowerCase(Locale.ROOT); }
  static double parse(Object v) {
    if (v instanceof Boolean b)
      return b ? 1 : 0;
    if (v instanceof Number n)
      return n.doubleValue();
    try {
      return Double.parseDouble(str(v).trim());
    } catch (NumberFormatException ex) {
      return Double.NaN;
    }
  }
  static double num(Object v) {
    double n = parse(v);
    return Double.isFinite(n) ? n : 0;
  }
  static int i(Object v) { return (int)num(v); }
  static boolean truth(Object v) {
    if (v instanceof String s)
      return !s.isEmpty() && !s.equals("0") && !s.equalsIgnoreCase("false");
    return num(v) != 0;
  }
  static int cmp(Object a, Object b) {
    double x = parse(a), y = parse(b);
    return Double.isFinite(x) && Double.isFinite(y) ? (x > y   ? 1
                                                       : x < y ? -1
                                                               : 0)
                                                    : low(a).compareTo(low(b));
  }
  static double limit(double x, double l, double h) {
    return max(l, min(h, x));
  }
  static double mod(double a, double b) { return (a % b + b) % b; }
  static double angle(double d) { return 180 - mod(180 - d, 360); }
  static String contents(List<Object> xs) {
    var strings = xs.stream().map(Main::str).toList();
    return String.join(
        strings.stream().allMatch(s -> s.length() == 1) ? "" : " ", strings);
  }
  static double math(String op, double x) {
    double v = switch (op) {
      case "abs" -> abs(x);
      case "floor" -> floor(x);
      case "ceiling" -> ceil(x);
      case "sqrt" -> sqrt(x);
      case "ln" -> log(x);
      case "log" -> log10(x);
      case "e ^" -> exp(x);
      case "10 ^" -> pow(10, x);
      case "asin" -> toDegrees(asin(x));
      case "acos" -> toDegrees(acos(x));
      case "atan" -> toDegrees(atan(x));
      case "sin" -> rint(sin(toRadians(x)) * 1e10) / 1e10;
      case "cos" -> rint(cos(toRadians(x)) * 1e10) / 1e10;
      case "tan" -> rint(tan(toRadians(x)) * 1e10) / 1e10;
      default -> 0;
    };
    return num(v);
  }
  static class Reader extends DataInputStream {
    Reader(Path path) throws IOException {
      super(new BufferedInputStream(Files.newInputStream(path)));
    }
    String string() throws IOException {
      return new String(readNBytes(readInt()),
                        java.nio.charset.StandardCharsets.UTF_8);
    }
    Object value() throws IOException {
      return switch (readByte()) {
        case 's' -> string();
        case 'n' -> readDouble();
        case 't' -> true;
        case 'f' -> false;
        default -> throw new IOException("invalid OB tag");
      };
    }
    Object[] row() throws IOException {
      Object[] a = new Object[readInt()];
      for (int i = 0; i < a.length; i++)
        a[i] = value();
      return a;
    }
    Object[][] table() throws IOException {
      Object[][] a = new Object[readInt()][];
      for (int i = 0; i < a.length; i++)
        a[i] = row();
      return a;
    }
  }
  static Map<String, byte[]> pixels = new HashMap<>();
  static int octet(double x) { return (int)limit(round(x), 0, 255); }
  static int rgb(String s) {
    try {
      return (int)Long.parseLong(s.replace("#", ""), 16) & 0xffffff;
    } catch (NumberFormatException e) {
      return 0;
    }
  }
  static int over(int p, int base) {
    int a = p >>> 24, out = 0;
    for (int shift = 0; shift <= 16; shift += 8)
      out |=
          (((p >> shift & 255) * a + (base >> shift & 255) * (255 - a) + 127) /
           255)
          << shift;
    return out;
  }
  static class Skin {
    String name, path;
    int w, h;
    double cx, cy, res;
    Skin(Object[] c) {
      name = str(c[0]);
      path = str(c[1]);
      w = i(c[5]);
      h = i(c[6]);
      cx = num(c[7]);
      cy = num(c[8]);
      res = num(c[9]);
    }
    int sample(double x, double y, Map<String, Double> fx) {
      if (x < 0 || x >= w || y < 0 || y >= h)
        return 0;
      double u = x / w, v = y / h;
      double n = abs(fx.getOrDefault("mosaic", 0.));
      if (n > 0) {
        n = limit(round(1 + n / 10), 1, 512);
        u = u * n % 1;
        v = v * n % 1;
      }
      n = abs(fx.getOrDefault("pixelate", 0.)) / 10;
      if (n > 0) {
        u = (floor(u * w / n) + .5) * n / w;
        v = (floor(v * h / n) + .5) * n / h;
      }
      double whirl = fx.getOrDefault("whirl", 0.),
             fish = fx.getOrDefault("fisheye", 0.);
      if (whirl != 0 || fish != 0) {
        double a = 2 * u - 1, b = 2 * v - 1, r = hypot(a, b),
               t = atan2(b, a) + toRadians(whirl) * pow(max(0, 1 - r), 2);
        if (r > 0 && r < 1)
          r = pow(r, max(0, 1 + fish / 100));
        u = (1 + r * cos(t)) / 2;
        v = (1 + r * sin(t)) / 2;
      }
      byte[] data = pixels.computeIfAbsent(path, k -> {
        try {
          return Files.readAllBytes(root.resolve(k + ".rgba"));
        } catch (IOException ex) {
          throw new UncheckedIOException(ex);
        }
      });
      int idx = 4 * ((int)limit((int)(v * h), 0, h - 1) * w +
                     (int)limit((int)(u * w), 0, w - 1));
      int red = data[idx] & 255, green = data[idx + 1] & 255,
          blue = data[idx + 2] & 255;
      if (fx.containsKey("color")) {
        float[] f = Color.RGBtoHSB(red, green, blue, null);
        int p = Color.HSBtoRGB(f[0] + fx.get("color").floatValue() / 200, f[1],
                               f[2]);
        red = p >> 16 & 255;
        green = p >> 8 & 255;
        blue = p & 255;
      }
      double b = fx.getOrDefault("brightness", 0.) * 2.55;
      return octet((data[idx + 3] & 255) *
                   (1 - fx.getOrDefault("ghost", 0.) / 100))
          << 24 |
          octet(red + b) << 16 | octet(green + b) << 8 | octet(blue + b);
    }
  }
  static final Skin EMPTY =
      new Skin(new Object[] {"", "", 10, 10, "", 10, 10, 5, 5, 1});
  static class Actor implements Cloneable {
    Object[][] code, hats, sounds;
    Skin[] skins;
    String name, style, say = "";
    double x, y, dir, size, volume, width = 1, tempo;
    int layer, index, until, instrument = 1, ink = 255;
    boolean stage, visible, drag, pen, clone, dead;
    Set<String> watch = new TreeSet<>();
    Map<String, Object[]> defs = new HashMap<>();
    Map<String, Object> vars = new HashMap<>();
    Map<String, List<Object>> lists = new HashMap<>();
    Map<String, Double> fx = new TreeMap<>(), audio = new HashMap<>(),
                        col = new HashMap<>(Map.of("color", 66.66, "saturation",
                                                   100., "brightness", 100.,
                                                   "transparency", 0.));
    Map<Integer, Boolean> edges = new HashMap<>();
    Actor(Reader r) throws IOException {
      Object[] c = r.row();
      name = str(c[0]);
      stage = truth(c[1]);
      x = num(c[2]);
      y = num(c[3]);
      dir = num(c[4]);
      size = num(c[5]);
      volume = num(c[6]);
      visible = truth(c[7]);
      layer = i(c[8]);
      style = str(c[9]);
      index = i(c[10]);
      drag = truth(c[11]);
      code = r.table();
      hats = r.table();
      skins = Arrays.stream(r.table()).map(Skin::new).toArray(Skin[] ::new);
      sounds = r.table();
      for (int n = r.readInt(); n-- > 0;)
        defs.put(r.string(), r.row());
      for (int n = r.readInt(); n-- > 0;)
        lists.put(r.string(), new ArrayList<>(Arrays.asList(r.row())));
      for (int n = r.readInt(); n-- > 0;)
        vars.put(r.string(), r.value());
      for (Object k : r.row())
        watch.add(str(k));
      tempo = num(r.value());
    }
    Actor copy() {
      try {
        Actor u = (Actor)super.clone();
        u.watch = new TreeSet<>(watch);
        u.vars = new HashMap<>(vars);
        u.lists = new HashMap<>();
        lists.forEach((k, v) -> u.lists.put(k, new ArrayList<>(v)));
        u.fx = new TreeMap<>(fx);
        u.audio = new HashMap<>(audio);
        u.col = new HashMap<>(col);
        u.edges = new HashMap<>();
        return u;
      } catch (CloneNotSupportedException ex) {
        throw new AssertionError(ex);
      }
    }
    Skin skin() {
      return skins.length == 0 ? EMPTY
                               : skins[Math.floorMod(index, skins.length)];
    }
    double radius() {
      Skin c = skin();
      return hypot(max(abs(c.cx), abs(c.w - c.cx)),
                   max(abs(c.cy), abs(c.h - c.cy))) *
          size / 100 / c.res;
    }
    double theta() {
      return style.equals("all around") ? toRadians(dir - 90) : 0;
    }
    int flip() { return style.equals("left-right") && dir < 0 ? -1 : 1; }
    int pixel(double u, double v) {
      if (size <= 0)
        return 0;
      Skin c = skin();
      double t = theta(), a = (u - x) * 100 * c.res / size,
             d = (y - v) * 100 * c.res / size;
      if (c == EMPTY)
        return !stage && abs(a) <= 5 && abs(d) <= 5 ? 0xff000000 : 0;
      return c.sample(c.cx + (a * cos(t) + d * sin(t)) * flip(),
                      c.cy + d * cos(t) - a * sin(t), fx);
    }
  }
  record Saved(int pc, Object[] args, boolean warp) {}
  static class Job {
    Actor s;
    int pc, wake;
    boolean done, warp, asking;
    String question;
    double[] glide;
    List<Object> stack = new ArrayList<>();
    Object[] args = {};
    Deque<Saved> calls = new ArrayDeque<>();
    Deque<Integer> loops = new ArrayDeque<>();
    List<Job> wait = List.of();
    Job(Actor a, int p) {
      s = a;
      pc = p;
    }
    Object pop() { return stack.remove(stack.size() - 1); }
    Object[] take(int n) {
      List<Object> slice = stack.subList(stack.size() - n, stack.size());
      Object[] a = slice.toArray();
      slice.clear();
      return a;
    }
  }
  record Line(double a, double b, double x, double y, int ink, double width,
              Actor stamp) {}
  List<Actor> actors = new ArrayList<>();
  Actor stage, dragging;
  List<Job> jobs = new ArrayList<>();
  List<Line> lines = new ArrayList<>();
  Deque<String> answers = new ArrayDeque<>();
  Deque<Job> asks = new ArrayDeque<>();
  String answer = "";
  Set<String> keys = new TreeSet<>();
  double mx, my, loud, tempo;
  boolean down, halted, gui;
  int frame, timer;
  long seed = 1;
  Main() throws IOException {
    try (Reader r = new Reader(root.resolve("program.ob"))) {
      for (int n = r.readInt(); n-- > 0;)
        actors.add(new Actor(r));
    }
    stage = actors.get(0);
    tempo = stage.tempo;
    fire("event_whenflagclicked", "", null);
  }
  double rnd() {
    seed = (seed * 1664525 + 1013904223) & 0xffffffffL;
    return seed / 4294967296.;
  }
  Actor owner(Actor s, String k, boolean list) {
    return list
        ? (!s.lists.containsKey(k) && stage.lists.containsKey(k) ? stage : s)
        : (!s.vars.containsKey(k) && stage.vars.containsKey(k) ? stage : s);
  }
  Object variable(Actor s, String k) {
    return owner(s, k, false).vars.getOrDefault(k, 0);
  }
  List<Object> list(Actor s, String k) {
    return owner(s, k, true).lists.computeIfAbsent(k, z -> new ArrayList<>());
  }
  Actor find(String k) {
    for (Actor t : actors)
      if (t.name.equals(k) || t.stage && k.equals("_stage_"))
        return t;
    return null;
  }
  double[] xy(String k) {
    if (k.equals("_mouse_"))
      return new double[] {mx, my};
    if (k.equals("_random_"))
      return new double[] {floor(rnd() * 481) - 240, floor(rnd() * 361) - 180};
    Actor t = find(k);
    return t == null ? new double[2] : new double[] {t.x, t.y};
  }
  void move(Actor s, double x, double y) {
    if (s.pen)
      lines.add(new Line(
          s.x, s.y, x, y,
          octet(255 * (1 - s.col.get("transparency") / 100)) << 24 | s.ink,
          s.width, null));
    s.x = x;
    s.y = y;
  }
  List<Job> fire(String event, String msg, Actor only) {
    List<Job> l = new ArrayList<>();
    for (Actor t : actors)
      if (!t.dead && (only == null || t == only))
        for (Object[] h : t.hats)
          if (event.equals(h[0]) &&
              (str(h[1]).equalsIgnoreCase(msg) ||
               event.equals("event_whenkeypressed") && h[1].equals("any")))
            l.add(new Job(t, i(h[2])));
    jobs.addAll(l);
    return l;
  }
  void input(Set<String> now, double x, double y, boolean pressed) {
    mx = x;
    my = y;
    for (String k : now)
      if (!keys.contains(k))
        fire("event_whenkeypressed", k, null);
    keys = new TreeSet<>(now);
    if (pressed && !down) {
      Actor top = stage;
      for (Actor t : actors)
        if (!t.stage && t.visible && (t.pixel(x, y) >>> 24) > 0 &&
            (top == stage || t.layer > top.layer))
          top = t;
      fire(top.stage ? "event_whenstageclicked" : "event_whenthisspriteclicked",
           "", top);
      if (top.drag)
        dragging = top;
    }
    if (!pressed)
      dragging = null;
    if (dragging != null)
      move(dragging, x, y);
    down = pressed;
  }
  void tick() {
    if (halted)
      return;
    for (Actor s : actors) {
      if (s.until > 0 && frame >= s.until)
        s.say = "";
      for (Object[] h : s.hats)
        if (i(h[3]) >= 0) {
          Job j = new Job(s, i(h[3]));
          step(j);
          int pc = i(h[2]);
          boolean high =
              (low(h[1]).equals("loudness") ? loud : (frame - timer) / 30.) >
              num(j.pop());
          if (high && !s.edges.getOrDefault(pc, false))
            jobs.add(new Job(s, pc));
          s.edges.put(pc, high);
        }
    }
    if (!asks.isEmpty() && !answers.isEmpty()) {
      answer = answers.remove();
      asks.remove().asking = false;
    }
    for (Job j : new ArrayList<>(jobs)) {
      if (j.done || j.s.dead || frame < j.wake || j.asking ||
          j.wait.stream().anyMatch(t -> !t.done && !t.s.dead))
        continue;
      j.wait = List.of();
      if (j.glide != null) {
        double[] g = j.glide;
        double f = min(1, (frame - g[0]) / (g[1] - g[0]));
        move(j.s, g[2] + (g[4] - g[2]) * f, g[3] + (g[5] - g[3]) * f);
        if (f < 1)
          continue;
        j.glide = null;
      }
      step(j);
    }
    jobs.removeIf(j -> j.done || j.s.dead);
    actors.removeIf(t -> t.dead);
    frame++;
  }
  void step(Job j) {
    Actor s = j.s;
    for (int budget = 200000; budget-- > 0;) {
      Object[] ins = s.code[j.pc++];
      String op = (String)ins[0];
      Object k = ins[1];
      switch (op) {
      case "push" -> j.stack.add(k);
      case "get" -> j.stack.add(variable(s, str(k)));
      case "list" -> j.stack.add(contents(list(s, str(k))));
      case "arg" -> j.stack.add(j.args[i(k)]);
      case "threshold" -> {
        j.done = true;
        return;
      }
      case "jump" -> j.pc = i(k);
      case "jf", "jt" -> {
        if (truth(j.pop()) == op.equals("jt"))
          j.pc = i(k);
      }
      case "repeat" -> {
        int n = (int)floor(num(j.pop()) + .5);
        if (n <= 0)
          j.pc = i(k);
        else
          j.loops.push(n);
      }
      case "next" -> {
        int n = j.loops.pop() - 1;
        if (n > 0) {
          j.loops.push(n);
          j.pc = i(k);
        }
        if (!j.warp)
          return;
      }
      case "yield" -> {
        if (!j.warp)
          return;
      }
      case "call" -> {
        Object[] d = s.defs.get(k);
        j.calls.push(new Saved(j.pc, j.args, j.warp));
        j.args = j.take(i(d[1]));
        j.pc = i(d[0]);
        j.warp |= truth(d[2]);
      }
      case "return" -> {
        if (j.calls.isEmpty()) {
          j.done = true;
          return;
        }
        Saved q = j.calls.pop();
        j.pc = q.pc;
        j.args = q.args;
        j.warp = q.warp;
      }
      case "unsupported" -> System.err.println("4108: " + k);
      case "bridge" -> System.out.println(str(j.pop()));
      default -> {
        Object[] args = j.take(i(k));
        Object result = exec(j, op, args.length > 0 ? args[0] : "",
                             args.length > 1 ? args[1] : "",
                             args.length > 2 ? args[2] : "");
        if (result != null)
          j.stack.add(result);
        if (j.done || j.wake > frame || !j.wait.isEmpty() || j.glide != null ||
            j.asking)
          return;
      }
      }
    }
    if (j.warp)
      throw new IllegalStateException("warp instruction budget exceeded");
  }
  void delay(Job j, double secs) {
    if (!j.warp)
      j.wake = frame + max(1, (int)ceil(secs * 30));
  }
  boolean touching(Actor s, String obj, String color, String source) {
    if ("_mouse_".equals(obj))
      return (s.pixel(mx, my) >>> 24) > 0;
    double r = s.radius();
    boolean edge = "_edge_".equals(obj);
    var near = actors.stream()
                   .filter(t
                           -> t != s && !t.stage && t.visible && !t.dead &&
                                  (obj == null || obj.equals(t.name)) &&
                                  hypot(t.x - s.x, t.y - s.y) <= r + t.radius())
                   .sorted(Comparator.comparingInt(t -> t.layer))
                   .toList();
    if (obj != null && !edge && (!s.visible || near.isEmpty()))
      return false;
    for (double x = floor(s.x - r) + .5; x < s.x + r; x++)
      for (double y = floor(s.y - r) + .5; y < s.y + r; y++) {
        int own = s.pixel(x, y);
        if ((own >>> 24) == 0)
          continue;
        if (edge) {
          if (abs(x) >= 239.5 || abs(y) >= 179.5)
            return true;
          continue;
        }
        if (obj != null) {
          for (Actor t : near)
            if ((t.pixel(x, y) >>> 24) > 0)
              return true;
          continue;
        }
        if (source != null && (own & 0xffffff) != rgb(source) || abs(x) > 240 ||
            abs(y) > 180)
          continue;
        int bg = over(stage.pixel(x, y), 0xffffff);
        for (Line l : lines) {
          if (l.stamp != null) {
            bg = over(l.stamp.pixel(x, y), bg);
            continue;
          }
          double u = l.x - l.a, v = l.y - l.b,
                 f = limit(((x - l.a) * u + (y - l.b) * v) /
                               max(1e-12, u * u + v * v),
                           0, 1);
          if (hypot(x - l.a - f * u, y - l.b - f * v) <= l.width / 2)
            bg = over(l.ink, bg);
        }
        for (Actor t : near)
          bg = over(t.pixel(x, y), bg);
        if (bg == rgb(color))
          return true;
      }
    return false;
  }
  Object exec(Job j, String o, Object a, Object b, Object c) {
    Actor s = j.s;
    double x = num(a), y = num(b), z = num(c);
    String A = str(a), B = str(b), lo = low(a);
    boolean change = o.contains("change");
    switch (o) {
    case "operator_add":
      return x + y;
    case "operator_subtract":
      return x - y;
    case "operator_multiply":
      return x * y;
    case "operator_divide":
      return x / y;
    case "operator_mod":
      return mod(x, y);
    case "operator_random": {
      double l = min(x, y), h = max(x, y), r = rnd();
      return l == floor(l) && h == floor(h) ? l + floor((h - l + 1) * r)
                                            : l + (h - l) * r;
    }
    case "operator_gt":
      return cmp(a, b) > 0;
    case "operator_lt":
      return cmp(a, b) < 0;
    case "operator_equals":
      return cmp(a, b) == 0;
    case "operator_and":
      return truth(a) && truth(b);
    case "operator_or":
      return truth(a) || truth(b);
    case "operator_not":
      return !truth(a);
    case "operator_join":
      return A + B;
    case "operator_length":
      return A.length();
    case "operator_contains":
      return lo.contains(low(b));
    case "operator_letter_of":
      return i(a) >= 1 && i(a) <= B.length() ? B.substring(i(a) - 1, i(a)) : "";
    case "operator_round":
      return floor(x + .5);
    case "operator_mathop":
      return math(lo, y);
    case "data_variable":
      return variable(s, A);
    case "data_setvariableto":
    case "data_changevariableby":
      owner(s, A, false).vars.put(A, change ? num(variable(s, A)) + y : b);
      return null;
    case "data_showvariable":
    case "data_showlist":
    case "data_hidevariable":
    case "data_hidelist": {
      var watch = owner(s, A, o.contains("list")).watch;
      if (o.contains("show"))
        watch.add(A);
      else
        watch.remove(A);
      return null;
    }
    case "motion_xposition":
      return s.x;
    case "motion_yposition":
      return s.y;
    case "motion_direction":
      return s.dir;
    case "looks_size":
      return s.size;
    case "looks_show":
    case "looks_hide":
      s.visible = o.equals("looks_show");
      return null;
    case "looks_changesizeby":
    case "looks_setsizeto":
      s.size = max(0, (change ? s.size : 0) + x);
      return null;
    case "looks_changeeffectby":
    case "looks_seteffectto":
      s.fx.put(lo, (change ? s.fx.getOrDefault(lo, 0.) : 0) + y);
      return null;
    case "looks_cleargraphiceffects":
      s.fx.clear();
      return null;
    case "looks_gotofrontback":
      s.layer =
          lo.equals("front")
              ? actors.stream().mapToInt(t -> t.layer).max().getAsInt() + 1
              : actors.stream().mapToInt(t -> t.layer).min().getAsInt() - 1;
      return null;
    case "looks_goforwardbackwardlayers":
      s.layer += i(b) * (lo.equals("forward") ? 1 : -1);
      return null;
    case "event_broadcast":
    case "event_broadcastandwait": {
      var tasks = fire("event_whenbroadcastreceived", A, null);
      if (o.endsWith("andwait") && !j.warp)
        j.wait = tasks;
      return null;
    }
    case "control_wait":
      delay(j, x);
      return null;
    case "control_stop":
      if (lo.equals("all"))
        halted = true;
      for (Job q : jobs)
        if (lo.equals("all") ||
            (lo.equals("this script") ? q == j : q.s == s && q != j))
          q.done = true;
      return null;
    case "control_create_clone_of": {
      Actor t = A.equals("_myself_") ? s : find(A);
      if (t != null && !t.stage &&
          actors.stream().filter(v -> v.clone).count() < 300) {
        Actor u = t.copy();
        u.clone = true;
        actors.add(u);
        fire("control_start_as_clone", "", u);
      }
      return null;
    }
    case "control_delete_this_clone":
      if (s.clone)
        s.dead = j.done = true;
      return null;
    case "sensing_touchingobject":
      return touching(s, A, null, null);
    case "sensing_touchingcolor":
    case "sensing_coloristouchingcolor":
      return touching(s, null, B.isEmpty() ? A : B, B.isEmpty() ? null : A);
    case "sensing_distanceto": {
      double[] p = xy(A);
      return hypot(s.x - p[0], s.y - p[1]);
    }
    case "sensing_askandwait":
      if (!j.warp) {
        j.asking = true;
        j.question = A;
        asks.add(j);
      }
      return null;
    case "sensing_answer":
      return answer;
    case "sensing_keypressed":
      return lo.equals("any") ? !keys.isEmpty() : keys.contains(lo);
    case "sensing_mousedown":
      return down;
    case "sensing_mousex":
      return mx;
    case "sensing_mousey":
      return my;
    case "sensing_setdragmode":
      s.drag = lo.equals("draggable");
      return null;
    case "sensing_loudness":
      return loud;
    case "sensing_timer":
      return (frame - timer) / 30.;
    case "sensing_resettimer":
      timer = frame;
      return null;
    case "sensing_of": {
      Actor t = find(A);
      if (t == null)
        return 0;
      return switch (low(b)) {
        case "x position" -> t.x;
        case "y position" -> t.y;
        case "direction" -> t.dir;
        case "costume #", "backdrop #" -> t.index + 1;
        case "costume name", "backdrop name" -> t.skin().name;
        case "volume" -> t.volume;
        case "size" -> t.size;
        default -> variable(t, B);
      };
    }
    case "sensing_current": {
      LocalDateTime d = LocalDateTime.now();
      return switch (lo) {
        case "year" -> d.getYear();
        case "month" -> d.getMonthValue();
        case "date" -> d.getDayOfMonth();
        case "dayofweek" -> d.getDayOfWeek().getValue() % 7 + 1;
        case "hour" -> d.getHour();
        case "minute" -> d.getMinute();
        case "second" -> d.getSecond();
        default -> 0;
      };
    }
    case "sensing_dayssince2000":
      return (System.currentTimeMillis() - 946684800000L) / 86400000.;
    case "sensing_username":
      return System.getenv().getOrDefault("OB_USERNAME", "");
    case "sound_volume":
      return s.volume;
    case "sound_stopallsounds":
      for (Clip clip : new ArrayList<>(clips))
        clip.close();
      clips.clear();
      return null;
    case "sound_cleareffects":
      s.audio.clear();
      return null;
    case "sound_changeeffectby":
    case "sound_seteffectto":
      s.audio.put(lo, limit((change ? s.audio.getOrDefault(lo, 0.) : 0) + y,
                            -360, 360));
      return null;
    case "sound_changevolumeby":
    case "sound_setvolumeto":
      s.volume = limit((change ? s.volume : 0) + x, 0, 100);
      return null;
    case "sound_play":
    case "sound_playuntildone": {
      if (s.sounds.length > 0) {
        Object[] v = s.sounds[Math.floorMod(i(a) - 1, s.sounds.length)];
        for (Object[] t : s.sounds)
          if (t[0].equals(A)) {
            v = t;
            break;
          }
        play(s, str(v[1]), 0, 0, false);
        if (o.endsWith("done"))
          delay(j, num(v[2]) / pow(2, s.audio.getOrDefault("pitch", 0.) / 120));
      }
      return null;
    }
    case "music_getTempo":
      return tempo;
    case "music_setInstrument":
      s.instrument = i(a);
      return null;
    case "music_changeTempo":
    case "music_setTempo":
      tempo = limit(x + (change ? tempo : 0), 20, 500);
      return null;
    case "pen_clear":
      lines.clear();
      return null;
    case "pen_stamp": {
      Actor t = s.copy();
      t.visible = true;
      t.say = "";
      lines.add(new Line(0, 0, 0, 0, 0, 0, t));
      return null;
    }
    case "pen_penUp":
    case "pen_penDown":
      s.pen = o.equals("pen_penDown");
      return null;
    case "pen_setPenColorToColor": {
      s.ink = A.startsWith("#") ? rgb(A) : i(a) & 0xffffff;
      float[] h =
          Color.RGBtoHSB(s.ink >> 16, s.ink >> 8 & 255, s.ink & 255, null);
      s.col.put("color", 100. * h[0]);
      s.col.put("saturation", 100. * h[1]);
      s.col.put("brightness", 100. * h[2]);
      return null;
    }
    case "pen_setPenSizeTo":
    case "pen_changePenSizeBy":
      s.width = limit(x + (change ? s.width : 0), 1, 1200);
      return null;
    }
    if (o.startsWith("data_")) {
      var l = list(s, A);
      int n = l.size() + (o.equals("data_insertatlist") ? 1 : 0),
          idx = switch (B) {
            case "last" -> n - 1;
            case "random", "any" -> (int)floor(rnd() * n);
            default -> (int)floor(y) - 1;
          };
      boolean ok = idx >= 0 && idx < n;
      switch (o) {
      case "data_listcontents":
        return contents(l);
      case "data_itemoflist":
        return ok ? l.get(idx) : "";
      case "data_itemnumoflist":
        for (int k = 0; k < l.size(); k++)
          if (cmp(l.get(k), b) == 0)
            return k + 1;
        return 0;
      case "data_lengthoflist":
        return l.size();
      case "data_listcontainsitem":
        return l.stream().anyMatch(v -> cmp(v, b) == 0);
      case "data_addtolist":
        l.add(b);
        break;
      case "data_deletealloflist":
        l.clear();
        break;
      case "data_deleteoflist":
        if (B.equals("all"))
          l.clear();
        else if (ok)
          l.remove(idx);
        break;
      case "data_insertatlist":
        if (ok)
          l.add(idx, c);
        break;
      case "data_replaceitemoflist":
        if (ok)
          l.set(idx, c);
        break;
      default:
        throw new IllegalArgumentException(o);
      }
      return null;
    }
    if (o.startsWith("motion_")) {
      double u = s.x, v = s.y;
      switch (o) {
      case "motion_movesteps" -> {
        u += x * rint(sin(toRadians(s.dir)) * 1e12) / 1e12;
        v += x * rint(cos(toRadians(s.dir)) * 1e12) / 1e12;
      }
      case "motion_changexby" -> u += x;
      case "motion_changeyby" -> v += x;
      case "motion_setx" -> u = x;
      case "motion_sety" -> v = x;
      case "motion_gotoxy" -> {
        u = x;
        v = y;
      }
      case "motion_goto" -> {
        double[] p = xy(A);
        u = p[0];
        v = p[1];
      }
      case "motion_glideto", "motion_glidesecstoxy" -> {
        double[] p = o.equals("motion_glideto") ? xy(B) : new double[] {y, z};
        u = p[0];
        v = p[1];
        if (x > 0 && !j.warp) {
          j.glide = new double[] {frame, frame + ceil(x * 30), s.x, s.y, u, v};
          return null;
        }
      }
      case "motion_ifonedgebounce" -> {
        Skin t = s.skin();
        double w = max(0, 240 - t.w / t.res * s.size / 200),
               h = max(0, 180 - t.h / t.res * s.size / 200);
        if (abs(u) >= w) {
          s.dir = angle(-s.dir);
          u = limit(u, -w, w);
        }
        if (abs(v) >= h) {
          s.dir = angle(180 - s.dir);
          v = limit(v, -h, h);
        }
      }
      case "motion_setrotationstyle" -> {
        s.style = A;
        return null;
      }
      case "motion_pointtowards" -> {
        double[] p = xy(A);
        s.dir = angle(toDegrees(atan2(p[0] - u, p[1] - v)));
        return null;
      }
      default -> {
        s.dir =
            angle(o.equals("motion_pointindirection")
                      ? x
                      : s.dir + x * (o.equals("motion_turnright") ? 1 : -1));
        return null;
      }
      }
      move(s, u, v);
      return null;
    }
    if (o.startsWith("looks_")) {
      if (o.startsWith("looks_say") || o.startsWith("looks_think")) {
        s.say = A;
        s.until = 0;
        System.out.println(A);
        if (o.endsWith("secs")) {
          delay(j, y);
          s.until = j.wake > 0 ? j.wake : frame + 1;
        }
        return null;
      }
      boolean bg = o.contains("backdrop");
      Actor t = bg ? stage : s;
      if (o.endsWith("numbername"))
        return lo.equals("name") ? t.skin().name : t.index + 1;
      int idx = o.contains("next") || lo.startsWith("next") ? t.index + 1
                : lo.startsWith("previous")                 ? t.index - 1
                                                            : i(a) - 1;
      for (int k = 0; k < t.skins.length; k++)
        if (t.skins[k].name.equals(A)) {
          idx = k;
          break;
        }
      if (t.skins.length > 0)
        t.index = Math.floorMod(idx, t.skins.length);
      if (bg) {
        var tasks = fire("event_whenbackdropswitchesto", t.skin().name, null);
        if (o.endsWith("andwait") && !j.warp)
          j.wait = tasks;
      }
      return null;
    }
    if (o.startsWith("music_")) {
      boolean rest = o.equals("music_restForBeats");
      double secs = (rest ? x : y) * 60 / tempo;
      delay(j, secs);
      if (!rest)
        play(s, null, x, secs, o.contains("Drum"));
      return null;
    }
    if (o.startsWith("pen_")) {
      boolean param = o.contains("Param");
      String k = param ? lo : o.contains("Hue") ? "color" : "brightness";
      double v = (param ? y : x / 2) + (change ? s.col.getOrDefault(k, 0.) : 0);
      s.col.put(k, k.equals("color") ? mod(v, 100) : limit(v, 0, 100));
      s.ink = Color.HSBtoRGB(s.col.get("color").floatValue() / 100,
                             s.col.get("saturation").floatValue() / 100,
                             s.col.get("brightness").floatValue() / 100) &
              0xffffff;
      return null;
    }
    throw new IllegalArgumentException("unknown opcode " + o);
  }
  List<Clip> clips = new ArrayList<>();
  int played;
  void play(Actor s, String path, double note, double duration, boolean drum) {
    if (!gui)
      return;
    try {
      AudioFormat format;
      byte[] buf;
      if (path != null) {
        try (AudioInputStream in =
                 AudioSystem.getAudioInputStream(root.resolve(path).toFile())) {
          format = in.getFormat();
          buf = in.readAllBytes();
        }
      } else {
        format = new AudioFormat(22050, 16, 1, true, false);
        int length = (int)(22050 * limit(duration, .01, 30));
        buf = new byte[length * 2];
        Random noise = new Random(17);
        for (int n = 0; n < length; n++) {
          double phase = 2 * PI * 440 * pow(2, (note - 69) / 12) * n / 22050;
          double signal =
              sin(phase) + .32 * sin(phase * (2 + s.instrument % 5));
          if (drum)
            signal = (.5 * signal + noise.nextDouble() * 2 - 1) *
                     exp(-10. * n / length);
          short pcm = (short)(12000 * signal *
                              min(1, min(n / 80., (length - n) / 200.)));
          buf[n * 2] = (byte)pcm;
          buf[n * 2 + 1] = (byte)(pcm >> 8);
        }
      }
      double pitch = pow(2, s.audio.getOrDefault("pitch", 0.) / 120);
      int stride = format.getFrameSize();
      if (pitch != 1) {
        byte[] resampled =
            new byte[(int)(buf.length / stride / pitch) * stride];
        for (int n = 0; n < resampled.length / stride; n++)
          System.arraycopy(buf, (int)(n * pitch) * stride, resampled,
                           n * stride, stride);
        buf = resampled;
      }
      Clip clip = AudioSystem.getClip();
      clip.open(format, buf, 0, buf.length);
      if (clip.isControlSupported(FloatControl.Type.MASTER_GAIN)) {
        FloatControl vol =
            (FloatControl)clip.getControl(FloatControl.Type.MASTER_GAIN);
        vol.setValue((float)limit(20 * log10(max(.0001, s.volume / 100)),
                                  vol.getMinimum(), vol.getMaximum()));
      }
      if (clip.isControlSupported(FloatControl.Type.PAN))
        ((FloatControl)clip.getControl(FloatControl.Type.PAN))
            .setValue(
                (float)limit(s.audio.getOrDefault("pan", 0.) / 100, -1, 1));
      clips.add(clip);
      clip.start();
      played++;
    } catch (Exception e) {
      System.err.println("Audio: " + e);
    }
  }
  Map<String, BufferedImage> images = new HashMap<>();
  void label(Graphics2D g, String msg, int x, int y) {
    g.setColor(Color.WHITE);
    g.fillRect(x, y, g.getFontMetrics().stringWidth(msg) + 5, 18);
    g.setColor(Color.BLACK);
    g.drawString(msg, x + 2, y + 14);
  }
  void draw(Graphics2D g, Actor s) {
    if (!s.visible)
      return;
    Skin c = s.skin();
    if (c != EMPTY) {
      if (images.size() > 128)
        images.clear();
      BufferedImage image = images.computeIfAbsent(c.path + s.fx, k -> {
        BufferedImage b =
            new BufferedImage(c.w, c.h, BufferedImage.TYPE_INT_ARGB);
        for (int y = 0; y < c.h; y++)
          for (int x = 0; x < c.w; x++)
            b.setRGB(x, y, c.sample(x + .5, y + .5, s.fx));
        return b;
      });
      AffineTransform tr =
          AffineTransform.getTranslateInstance(240 + s.x, 180 - s.y);
      tr.rotate(s.theta());
      tr.scale(s.flip() * s.size / 100 / c.res, s.size / 100 / c.res);
      tr.translate(-c.cx, -c.cy);
      g.drawImage(image, tr, null);
    } else if (!s.stage) {
      g.setColor(Color.BLACK);
      g.fillRect((int)s.x + 235, 175 - (int)s.y, 10, 10);
    }
    if (!s.say.isEmpty())
      label(g, s.say, 240 + (int)s.x, 155 - (int)s.y);
  }
  void render(BufferedImage screen) {
    Graphics2D g = screen.createGraphics();
    g.setColor(Color.WHITE);
    g.fillRect(0, 0, 480, 360);
    draw(g, stage);
    for (Line l : lines) {
      if (l.stamp != null) {
        draw(g, l.stamp);
        continue;
      }
      g.setColor(new Color(l.ink, true));
      g.setStroke(new BasicStroke((float)l.width, BasicStroke.CAP_ROUND,
                                  BasicStroke.JOIN_ROUND));
      g.drawLine(240 + (int)l.a, 180 - (int)l.b, 240 + (int)l.x,
                 180 - (int)l.y);
    }
    int row = 0;
    for (Actor s : actors.stream()
                       .sorted(Comparator.comparingInt(t -> t.layer))
                       .toList()) {
      if (!s.stage)
        draw(g, s);
      for (String k : s.watch)
        label(g,
              k + ": " +
                  (s.lists.containsKey(k) ? contents(s.lists.get(k))
                                          : str(variable(s, k))),
              4, 20 * row++);
    }
    g.dispose();
  }
  void window() {
    gui = true;
    JFrame f = new JFrame("OneBlock / Swing");
    BufferedImage screen =
        new BufferedImage(480, 360, BufferedImage.TYPE_INT_RGB);
    JLabel panel = new JLabel(new ImageIcon(screen));
    f.setContentPane(panel);
    f.pack();
    f.setLocationRelativeTo(null);
    f.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE);
    Set<String> held = new TreeSet<>();
    int[] pointer = {240, 180, 0};
    f.addKeyListener(new KeyAdapter() {
      String key(KeyEvent e) {
        return switch (e.getKeyCode()) {
          case KeyEvent.VK_LEFT -> "left arrow";
          case KeyEvent.VK_RIGHT -> "right arrow";
          case KeyEvent.VK_UP -> "up arrow";
          case KeyEvent.VK_DOWN -> "down arrow";
          case KeyEvent.VK_SPACE -> "space";
          case KeyEvent.VK_ENTER -> "enter";
          default -> low(e.getKeyChar());
        };
      }
      public void keyPressed(KeyEvent e) {
        if (e.getKeyCode() == KeyEvent.VK_ESCAPE)
          f.dispose();
        else
          held.add(key(e));
      }
      public void keyReleased(KeyEvent e) { held.remove(key(e)); }
    });
    MouseAdapter mouse = new MouseAdapter() {
      public void mouseMoved(MouseEvent e) {
        pointer[0] = e.getX();
        pointer[1] = e.getY();
      }
      public void mouseDragged(MouseEvent e) { mouseMoved(e); }
      public void mousePressed(MouseEvent e) {
        mouseMoved(e);
        pointer[2] = 1;
      }
      public void mouseReleased(MouseEvent e) { pointer[2] = 0; }
    };
    panel.addMouseListener(mouse);
    panel.addMouseMotionListener(mouse);
    f.setVisible(true);
    long start = System.nanoTime();
    String capture = System.getenv("OB_CAPTURE");
    javax.swing.Timer loop = new javax.swing.Timer(33, e -> {
      if (!f.isDisplayable() || halted) {
        ((javax.swing.Timer)e.getSource()).stop();
        for (Clip clip : clips)
          clip.close();
        f.dispose();
        return;
      }
      clips.removeIf(c -> {
        if (c.isRunning() || c.getFramePosition() < c.getFrameLength())
          return false;
        c.close();
        return true;
      });
      input(held, pointer[0] - 240, 180 - pointer[1], pointer[2] != 0);
      if (!asks.isEmpty() && answers.isEmpty())
        answers.add(Objects.toString(
            JOptionPane.showInputDialog(f, asks.getFirst().question), ""));
      tick();
      render(screen);
      panel.paintImmediately(0, 0, 480, 360);
      if (capture!=null && frame>60 && (down||!held.isEmpty()))
        System.err.println("input frame="+frame+" keys="+held.size()+" mouse="+down+" x="+actors.get(min(1,actors.size()-1)).x);
      if (capture != null && frame == 60) {
        try {
          ImageIO.write(screen, "png", new File(capture));
          System.err.println(
              "frame=60 fps=" + 60e9 / (System.nanoTime() - start) +
              " sounds=" + played);
        } catch (IOException ex) {
          throw new UncheckedIOException(ex);
        }
      }
      if (capture != null && frame >= 95)
        f.dispose();
    });
    loop.start();
  }
  public static void main(String[] args) throws Exception {
    if (!Files.exists(root.resolve("program.ob")) &&
        Main.class.getResource("Main.class") != null)
      root = Path.of(Main.class.getResource("Main.class").toURI()).getParent();
    Main w = new Main();
    int frames = 900;
    boolean headless = false;
    Set<String> keys = new TreeSet<>();
    double x = 0, y = 0;
    boolean pressed = false;
    for (int k = 0; k < args.length; k++)
      switch (args[k]) {
      case "--headless" -> headless = true;
      case "--frames" -> frames = Integer.parseInt(args[++k]);
      case "--answer" -> w.answers.add(args[++k]);
      case "--key" -> keys.add(args[++k]);
      case "--loudness" -> w.loud = num(args[++k]);
      case "--mouse" -> {
        x = num(args[++k]);
        y = num(args[++k]);
        pressed = truth(args[++k]);
      }
      }
    if (!headless) {
      SwingUtilities.invokeLater(w::window);
      return;
    }
    w.input(keys, x, y, pressed);
    BufferedReader stdin = new BufferedReader(new InputStreamReader(System.in));
    while (w.frame < frames && !w.halted) {
      if (!w.asks.isEmpty() && w.answers.isEmpty())
        w.answers.add(Objects.toString(stdin.readLine(), ""));
      w.tick();
    }
  }
}
