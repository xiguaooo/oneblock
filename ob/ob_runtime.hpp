#pragma once
#include <algorithm>
#include <array>
#include <cctype>
#include <charconv>
#include <clocale>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <cwctype>
#include <deque>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <locale>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#ifndef OB_HEADLESS
#include <raylib.h>
#endif
using namespace std;
// Scratch indexes UTF-16 code units. Convert at the boundary, retain UTF-8 in OBValue.
inline uint32_t nextRune(const string &s, size_t &i) {
    uint32_t c = (unsigned char)s.at(i++);
    if (c < 128)
        return c;
    int n = c < 224 ? 1 : c < 240 ? 2 : 3;
    c &= (1u << (6 - n)) - 1;
    while (n-- > 0) {
        if (i >= s.size() || ((unsigned char)s[i] & 192) != 128)
            return 0xfffd;
        c = (c << 6) | (s[i++] & 63);
    }
    return c;
}
inline string rune(uint32_t c) {
    if (c >= 0xd800 && c <= 0xdfff)
        c = 0xfffd;
    string s;
    if (c < 128)
        s += char(c);
    else {
        int n = c < 2048 ? 1 : c < 65536 ? 2 : 3;
        s += char((n == 1 ? 192 : n == 2 ? 224 : 240) | (c >> (6 * n)));
        while (n--)
            s += char(128 | ((c >> (6 * n)) & 63));
    }
    return s;
}
inline u16string utf(const string &s) {
    u16string out;
    for (size_t i = 0; i < s.size();) {
        uint32_t c = nextRune(s, i);
        if (c >= 65536) {
            c -= 65536;
            out += char16_t(0xd800 + (c >> 10));
            c = 0xdc00 + (c & 1023);
        }
        out += char16_t(c);
    }
    return out;
}
inline string lower(const string &s) {
    string out;
    for (size_t i = 0; i < s.size();) {
        auto c = nextRune(s, i);
        out += rune(towlower(c));
    }
    return out;
}
inline double ob_mod(double a, double b) {
    double r = fmod(a, b);
    return r && (r < 0) != (b < 0) ? r + b : r;
}
inline double angle(double d) { return 180 - ob_mod(180 - d, 360); }
constexpr double RAD = 3.141592653589793 / 180;
struct OBValue {
    enum Kind { NUM, STR, BOOL } kind = STR;
    double n = 0;
    string s;
    OBValue() = default;
    OBValue(double x) : kind(NUM), n(x) {}
    OBValue(int x) : OBValue(double(x)) {}
    OBValue(bool x) : kind(BOOL), n(x) {}
    OBValue(string x) : s(std::move(x)) {}
    OBValue(const char *x) : s(x) {}
    double num(double fallback = 0) const {
        if (kind != STR)
            return isfinite(n) ? n : fallback;
        char *p = nullptr;
        double x = strtod(s.c_str(), &p);
        if (p == s.c_str())
            return fallback;
        while (isspace((unsigned char)*p))
            ++p;
        return p != s.data() + s.size() || !isfinite(x) ? fallback : x;
    }
    int i() const { return int(clamp(num(), -2147483647., 2147483647.)); }
    string str() const {
        if (kind == STR)
            return s;
        if (kind == BOOL)
            return n ? "true" : "false";
        if (isnan(n))
            return "NaN";
        if (isinf(n))
            return n < 0 ? "-Infinity" : "Infinity";
        if (!n)
            return "0";
        char buf[64];
        auto notation = abs(n) >= 1e-6 && abs(n) < 1e21 ? chars_format::fixed : chars_format::scientific;
        auto r = to_chars(buf, buf + sizeof(buf), n, notation);
        string value(buf, r.ptr);
        auto e = value.find("e-0");
        if (e != string::npos)
            value.erase(e + 2, 1);
        return value;
    }
    bool yes() const { return kind == STR ? !s.empty() && s != "0" && lower(s) != "false" : num() != 0; }
    int cmp(const OBValue &v) const {
        double x = num(NAN), y = v.num(NAN);
        if (isnan(x) || isnan(y))
            return lower(str()).compare(lower(v.str()));
        return (x > y) - (x < y);
    }
};
using V = OBValue;
using Row = vector<V>;
using Table = vector<Row>;
using Dict = map<string, V>;
using Lists = map<string, Row>;
inline string contents(const Row &xs) {
    bool single = all_of(xs.begin(), xs.end(), [](const V &v) { return utf(v.str()).size() == 1; });
    string out;
    for (size_t i = 0; i < xs.size(); i++) {
        if (i && !single)
            out += ' ';
        out += xs[i].str();
    }
    return out;
}
inline double mathop(string k, double x) {
    double v = 0;
    if (k == "abs")
        v = abs(x);
    else if (k == "floor")
        v = floor(x);
    else if (k == "ceiling")
        v = ceil(x);
    else if (k == "sqrt")
        v = sqrt(x);
    else if (k == "sin" || k == "cos" || k == "tan")
        v = round(1e10 * (k == "sin" ? sin(x * RAD) : k == "cos" ? cos(x * RAD) : tan(x * RAD))) / 1e10;
    else if (k == "asin")
        v = asin(x) / RAD;
    else if (k == "acos")
        v = acos(x) / RAD;
    else if (k == "atan")
        v = atan(x) / RAD;
    else if (k == "ln")
        v = log(x);
    else if (k == "log")
        v = log10(x);
    else if (k == "e ^")
        v = exp(x);
    else if (k == "10 ^")
        v = pow(10, x);
    return isfinite(v) ? v : 0;
}
struct Spec {
    Table code, hats;
    Lists defs;
    Table costumes, sounds;
};
struct Actor {
    shared_ptr<Spec> spec;
    string name, style, say, ink = "#0000ff";
    bool stage, visible, drag, clone = false, dead = false, pen = false;
    double x, y, dir, size, volume, width = 1;
    int layer, costume, until = 0, instrument = 1;
    Dict vars;
    Lists lists;
    set<string> watch;
    map<string, double> effects, audio,
        col = {{"color", 66.66}, {"saturation", 100}, {"brightness", 100}, {"transparency", 0}};
    Row skin() const {
        auto &c = spec->costumes;
        return c.empty() ? Row{"", "", 10, 10, "#000000"} : c[costume % c.size()];
    }
    double w() const { return skin()[2].num() * size / 200; }
    double h() const { return skin()[3].num() * size / 200; }
    bool hit(double u, double v, double a = 0, double b = 0) const {
        return abs(x - u) <= a + w() && abs(y - v) <= b + h();
    }
};
using Sprite = shared_ptr<Actor>;
struct Saved {
    int pc;
    Row args;
    bool warp;
};
struct Job {
    Sprite s;
    int id, pc, wake = 0, begin = 0, end = 0;
    double x = 0, y = 0, u = 0, v = 0;
    Row stack, args;
    vector<Saved> calls;
    vector<double> loops;
    vector<int> waiting;
    bool warp = false, done = false;
    V pop() {
        if (stack.empty())
            throw runtime_error("operand underflow");
        V a = stack.back();
        stack.pop_back();
        return a;
    }
};
struct Stroke {
    double x, y, u, v;
    string ink;
    double width, alpha;
    Sprite stamp = {};
};
struct Voice {
    int end;
    string file;
    vector<short> samples;
};
struct World {
    vector<Sprite> actors;
    Sprite stage, dragging;
    deque<Job> jobs;
    vector<Stroke> lines;
    vector<Voice> voices;
    int frame = 0, serial = 0, timer = 0;
    double tempo = 60, mx = 0, my = 0, loudness = 0;
    bool down = false, halted = false;
    uint32_t seed = 1;
    set<string> keys;
    string answer, typed;
    deque<string> answers;
    deque<pair<int, string>> asks;
    map<pair<Actor *, int>, bool> edges;
#ifndef OB_HEADLESS
    map<string, Texture2D> textures;
    vector<Sound> playing;
#endif
    void add(Row c, Table code, Table hats, Lists defs, Dict vars, Lists lists, Table costumes,
             Table sounds, Row watches, V bpm) {
        auto s = make_shared<Actor>();
        actors.push_back(s);
        s->spec = make_shared<Spec>(Spec{std::move(code), std::move(hats), std::move(defs),
                                         std::move(costumes), std::move(sounds)});
        s->name = c[0].str();
        s->stage = c[1].yes();
        s->x = c[2].num();
        s->y = c[3].num();
        s->dir = c[4].num();
        s->size = c[5].num();
        s->volume = c[6].num();
        s->visible = c[7].yes();
        s->layer = c[8].i();
        s->style = c[9].str();
        s->costume = c[10].i();
        s->drag = c[11].yes();
        s->vars = std::move(vars);
        s->lists = std::move(lists);
        for (auto &w : watches)
            s->watch.insert(w.str());
        if (s->stage) {
            stage = s;
            tempo = bpm.num();
        }
    }
    double rnd() {
        seed = 1664525u * seed + 1013904223u;
        return seed / 4294967296.;
    }
    Sprite owner(Sprite s, string k, bool list = false) {
        return (list ? (!s->lists.count(k) && stage->lists.count(k))
                     : (!s->vars.count(k) && stage->vars.count(k)))
                   ? stage
                   : s;
    }
    V var(Sprite s, string k) {
        auto t = owner(s, k);
        return t->vars.count(k) ? t->vars[k] : V(0);
    }
    Sprite find(string k) {
        for (auto s : actors)
            if (s->name == k || (s->stage && k == "_stage_"))
                return s;
        return {};
    }
    pair<double, double> xy(string k) {
        if (k == "_mouse_")
            return {mx, my};
        if (k == "_random_")
            return {floor(rnd() * 481) - 240, floor(rnd() * 361) - 180};
        auto s = find(k);
        return s ? make_pair(s->x, s->y) : make_pair(0., 0.);
    }
    void place(Sprite s, double x, double y) {
        if (s->pen)
            lines.push_back({s->x, s->y, x, y, s->ink, s->width, s->col["transparency"]});
        s->x = x;
        s->y = y;
    }
    Job &spawn(Sprite s, int pc) {
        jobs.emplace_back();
        auto &j = jobs.back();
        j.s = s;
        j.id = ++serial;
        j.pc = pc;
        return j;
    }
    vector<int> fire(string event, string msg = "", Sprite only = {}) {
        vector<int> ids;
        for (auto s : actors)
            if (!s->dead && (!only || only == s))
                for (auto &h : s->spec->hats)
                    if (h[0].str() == event &&
                        (lower(h[1].str()) == lower(msg) ||
                         (event == "event_whenkeypressed" && h[1].str() == "any")))
                        ids.push_back(spawn(s, h[2].i()).id);
        return ids;
    }
    void input(set<string> now, double x, double y, bool pressed) {
        mx = x;
        my = y;
        for (auto &k : now)
            if (!keys.count(k))
                fire("event_whenkeypressed", k);
        keys = std::move(now);
        if (pressed && !down) {
            Sprite top = stage;
            for (auto t : actors)
                if (!t->stage && t->visible && t->hit(x, y) && (top == stage || t->layer > top->layer))
                    top = t;
            fire(top->stage ? "event_whenstageclicked" : "event_whenthisspriteclicked", "", top);
            if (top->drag)
                dragging = top;
        }
        if (!pressed)
            dragging.reset();
        if (dragging)
            place(dragging, x, y);
        down = pressed;
    }
    bool asking(Job &j) {
        for (auto &p : asks)
            if (p.first == j.id)
                return true;
        return false;
    }
    void tick() {
        for (auto s : actors) {
            if (s->until && frame >= s->until) {
                s->say.clear();
                s->until = 0;
            }
            for (auto &h : s->spec->hats)
                if (h[3].i() >= 0) {
                    auto &j = spawn(s, h[3].i());
                    step(j);
                    double v = j.pop().num();
                    jobs.pop_back();
                    auto key = make_pair(s.get(), h[2].i());
                    bool high = (lower(h[1].str()) == "loudness" ? loudness : (frame - timer) / 30.) > v;
                    if (high && !edges[key])
                        spawn(s, h[2].i());
                    edges[key] = high;
                }
        }
        if (!asks.empty() && !answers.empty()) {
            answer = answers.front();
            answers.pop_front();
            asks.pop_front();
        }
        size_t count = jobs.size();
        for (size_t i = 0; i < count; i++) {
            Job &j = jobs[i];
            if (j.done || j.s->dead || frame < j.wake || asking(j))
                continue;
            bool waiting = false;
            for (int id : j.waiting)
                for (auto &t : jobs)
                    if (t.id == id && !t.done && !t.s->dead)
                        waiting = true;
            if (waiting)
                continue;
            j.waiting.clear();
            if (j.end) {
                double f = min(1., double(frame - j.begin) / (j.end - j.begin));
                place(j.s, j.x + (j.u - j.x) * f, j.y + (j.v - j.y) * f);
                if (f < 1)
                    continue;
                j.end = 0;
            }
            step(j);
        }
        jobs.erase(remove_if(jobs.begin(), jobs.end(), [](Job &j) { return j.done || j.s->dead; }),
                   jobs.end());
        actors.erase(remove_if(actors.begin(), actors.end(), [](Sprite s) { return s->dead; }),
                     actors.end());
        voices.erase(remove_if(voices.begin(), voices.end(), [&](Voice &v) { return frame >= v.end; }),
                     voices.end());
        frame++;
    }
    void step(Job &j) {
        auto s = j.s;
        auto &st = j.stack;
        for (int steps = 0; steps < 200000; steps++) {
            auto &ins = s->spec->code.at(j.pc++);
            string op = ins[0].str();
            auto &k = ins[1];
            if (op == "push")
                st.push_back(k);
            else if (op == "get")
                st.push_back(var(s, k.str()));
            else if (op == "list")
                st.emplace_back(contents(owner(s, k.str(), true)->lists[k.str()]));
            else if (op == "arg")
                st.push_back(j.args.at(k.i()));
            else if (op == "threshold") {
                j.done = true;
                return;
            } else if (op == "jump")
                j.pc = k.i();
            else if (op == "jf" || op == "jt") {
                if (j.pop().yes() == (op == "jt"))
                    j.pc = k.i();
            } else if (op == "repeat") {
                double times = floor(j.pop().num() + .5);
                if (times <= 0)
                    j.pc = k.i();
                else
                    j.loops.push_back(times);
            } else if (op == "next") {
                if (--j.loops.back() > 0)
                    j.pc = k.i();
                else
                    j.loops.pop_back();
                if (!j.warp)
                    return;
            } else if (op == "yield") {
                if (!j.warp)
                    return;
            } else if (op == "call") {
                auto &d = s->spec->defs.at(k.str());
                j.calls.push_back({j.pc, j.args, j.warp});
                auto first = st.end() - d[1].i();
                j.args.assign(first, st.end());
                st.erase(first, st.end());
                j.pc = d[0].i();
                j.warp |= d[2].yes();
            } else if (op == "return") {
                if (j.calls.empty()) {
                    j.done = true;
                    return;
                }
                auto r = std::move(j.calls.back());
                j.calls.pop_back();
                j.pc = r.pc;
                j.args = std::move(r.args);
                j.warp = r.warp;
            } else if (op == "unsupported")
                cerr << "4108: " << k.str() << '\n';
            else if (op == "bridge")
                cout << j.pop().str() << '\n';
            else {
                array<V, 3> args;
                for (int i = k.i() - 1; i >= 0; --i)
                    args.at(i) = j.pop();
                execute(j, op, args[0], args[1], args[2]);
                if (j.done || j.wake > frame || !j.waiting.empty() || j.end || asking(j))
                    return;
            }
        }
        if (j.warp)
            throw runtime_error("warp instruction budget exceeded");
    }
    void wait(Job &j, double seconds) {
        if (!j.warp)
            j.wake = frame + max(1, V(ceil(seconds * 30)).i());
    }
    void execute(Job &j, const string &op, V a, V b, V c) {
        auto s = j.s;
        double x = a.num(), y = b.num(), z = c.num();
        string A = a.str(), B = b.str(), lo = lower(A);
        auto has = [&](const string &k) { return op.find(k) != string::npos; };
        auto ret = [&](V v) { j.stack.push_back(v); };
        if (op == "operator_add")
            ret(x + y);
        else if (op == "operator_subtract")
            ret(x - y);
        else if (op == "operator_multiply")
            ret(x * y);
        else if (op == "operator_divide")
            ret(x / y);
        else if (op == "operator_mod")
            ret(ob_mod(x, y));
        else if (op == "operator_random") {
            double l = min(x, y), h = max(x, y);
            ret(l + (trunc(l) == l && trunc(h) == h ? floor((h - l + 1) * rnd()) : (h - l) * rnd()));
        } else if (op == "operator_gt")
            ret(a.cmp(b) > 0);
        else if (op == "operator_lt")
            ret(a.cmp(b) < 0);
        else if (op == "operator_equals")
            ret(a.cmp(b) == 0);
        else if (op == "operator_and")
            ret(a.yes() && b.yes());
        else if (op == "operator_or")
            ret(a.yes() || b.yes());
        else if (op == "operator_not")
            ret(!a.yes());
        else if (op == "operator_join")
            ret(A + B);
        else if (op == "operator_letter_of") {
            auto t = utf(B);
            int i = a.i() - 1;
            if (i < 0 || i >= int(t.size()))
                ret("");
            else if (t[i] >= 0xd800 && t[i] <= 0xdfff)
                ret("�");
            else
                ret(rune(t[i]));
        } else if (op == "operator_length")
            ret(int(utf(A).size()));
        else if (op == "operator_contains")
            ret(lo.find(lower(B)) != string::npos);
        else if (op == "operator_round")
            ret(floor(x + .5));
        else if (op == "operator_mathop")
            ret(mathop(A, y));
        else if (has("data_")) {
            auto t = owner(s, A, has("list"));
            if (op == "data_variable")
                ret(var(s, A));
            else if (op == "data_setvariableto")
                t->vars[A] = b;
            else if (op == "data_changevariableby")
                t->vars[A] = var(s, A).num() + y;
            else if (has("data_show"))
                t->watch.insert(A);
            else if (has("data_hide"))
                t->watch.erase(A);
            else {
                auto &items = t->lists[A];
                int len = int(items.size()), size = len + (op == "data_insertatlist"),
                    idx = V(floor(y)).i() - 1;
                if (B == "last")
                    idx = size - 1;
                if (B == "random" || B == "any")
                    idx = int(rnd() * size);
                bool valid = idx >= 0 && idx < size;
                if (op == "data_listcontents")
                    ret(contents(items));
                else if (op == "data_itemoflist")
                    ret(valid ? items[idx] : V(""));
                else if (op == "data_itemnumoflist" || op == "data_listcontainsitem") {
                    int index = 0;
                    for (int i = 0; i < len; i++)
                        if (!items[i].cmp(b)) {
                            index = i + 1;
                            break;
                        }
                    ret(op == "data_itemnumoflist" ? V(index) : V(index != 0));
                } else if (op == "data_lengthoflist")
                    ret(len);
                else if (op == "data_addtolist")
                    items.push_back(b);
                else if (op == "data_deletealloflist" || (op == "data_deleteoflist" && B == "all"))
                    items.clear();
                else if (valid && op == "data_deleteoflist")
                    items.erase(items.begin() + idx);
                else if (valid && op == "data_insertatlist")
                    items.insert(items.begin() + idx, c);
                else if (valid && op == "data_replaceitemoflist")
                    items[idx] = c;
            }
        } else if (has("motion_")) {
            double u = s->x, v = s->y;
            if (op == "motion_xposition")
                return ret(u);
            if (op == "motion_yposition")
                return ret(v);
            if (op == "motion_direction")
                return ret(s->dir);
            if (op == "motion_movesteps") {
                u += x * round(sin(s->dir * RAD) * 1e12) / 1e12;
                v += x * round(cos(s->dir * RAD) * 1e12) / 1e12;
            } else if (op == "motion_changexby")
                u += x;
            else if (op == "motion_changeyby")
                v += x;
            else if (op == "motion_setx")
                u = x;
            else if (op == "motion_sety")
                v = x;
            else if (op == "motion_gotoxy") {
                u = x;
                v = y;
            } else if (op == "motion_goto")
                tie(u, v) = xy(A);
            else if (op == "motion_glideto" || op == "motion_glidesecstoxy") {
                if (op == "motion_glideto")
                    tie(u, v) = xy(B);
                else {
                    u = y;
                    v = z;
                }
                if (x > 0 && !j.warp) {
                    j.begin = frame;
                    j.end = frame + int(ceil(x * 30));
                    j.x = s->x;
                    j.y = s->y;
                    j.u = u;
                    j.v = v;
                    return;
                }
            } else if (op == "motion_ifonedgebounce") {
                double a = max(0., 240 - s->w()), b = max(0., 180 - s->h());
                if (abs(u) >= a) {
                    s->dir = angle(-s->dir);
                    u = clamp(u, -a, a);
                }
                if (abs(v) >= b) {
                    s->dir = angle(180 - s->dir);
                    v = clamp(v, -b, b);
                }
            } else if (op == "motion_setrotationstyle") {
                s->style = A;
                return;
            } else if (op == "motion_pointtowards") {
                auto [tx, ty] = xy(A);
                s->dir = angle(atan2(tx - u, ty - v) / RAD);
                return;
            } else {
                s->dir = angle(op == "motion_pointindirection"
                                   ? x
                                   : s->dir + x * (op == "motion_turnright" ? 1 : -1));
                return;
            }
            place(s, u, v);
        } else if (has("looks_")) {
            auto t = has("backdrop") ? stage : s;
            if (has("say") || has("think")) {
                cout << A << '\n';
                s->say = A;
                s->until = 0;
                if (has("secs")) {
                    wait(j, y);
                    s->until = max(frame + 1, j.wake);
                }
            } else if (op == "looks_size")
                ret(s->size);
            else if (op == "looks_show" || op == "looks_hide")
                s->visible = has("show");
            else if (has("size"))
                s->size = max(0., (has("change") ? s->size : 0) + x);
            else if (op == "looks_cleargraphiceffects")
                s->effects.clear();
            else if (has("effect"))
                s->effects[lo] = (has("change") ? s->effects[lo] : 0) + y;
            else if (op == "looks_gotofrontback") {
                int n = s->layer;
                for (auto v : actors)
                    n = lo == "front" ? max(n, v->layer) : min(n, v->layer);
                s->layer = n + (lo == "front" ? 1 : -1);
            } else if (op == "looks_goforwardbackwardlayers")
                s->layer += b.i() * (lo == "forward" ? 1 : -1);
            else if (has("numbername"))
                ret(lo == "name" ? t->skin()[0] : V(t->costume + 1));
            else {
                auto &cs = t->spec->costumes;
                int idx = has("next") || lo.find("next") == 0 ? t->costume + 1
                          : lo.find("previous") == 0          ? t->costume - 1
                                                              : a.i() - 1;
                for (int i = 0; i < int(cs.size()); i++)
                    if (cs[i][0].str() == A) {
                        idx = i;
                        break;
                    }
                if (!cs.empty())
                    t->costume = int(ob_mod(idx, cs.size()));
                if (has("backdrop")) {
                    auto ids = fire("event_whenbackdropswitchesto", t->skin()[0].str());
                    if (has("andwait") && !j.warp)
                        j.waiting = ids;
                }
            }
        } else if (has("event_broadcast")) {
            auto ids = fire("event_whenbroadcastreceived", A);
            if (has("andwait") && !j.warp)
                j.waiting = ids;
        } else if (op == "control_wait")
            wait(j, x);
        else if (op == "control_stop") {
            if (lo == "all")
                halted = true;
            for (auto &q : jobs)
                if (lo == "all" || (lo == "this script" ? &q == &j : q.s == s && &q != &j))
                    q.done = true;
        } else if (op == "control_create_clone_of") {
            auto t = A == "_myself_" ? s : find(A);
            if (t && !t->stage &&
                count_if(actors.begin(), actors.end(), [](Sprite v) { return v->clone; }) < 300) {
                auto u = make_shared<Actor>(*t);
                u->clone = true;
                actors.push_back(u);
                fire("control_start_as_clone", "", u);
            }
        } else if (op == "control_delete_this_clone") {
            if (s->clone) {
                s->dead = true;
                j.done = true;
            }
        } else if (op == "sensing_touchingobject") {
            if (A == "_edge_")
                ret(abs(s->x) + s->w() >= 240 || abs(s->y) + s->h() >= 180);
            else if (A == "_mouse_")
                ret(s->hit(mx, my));
            else
                ret(s->visible && any_of(actors.begin(), actors.end(), [&](Sprite t) {
                        return t != s && t->name == A && t->visible && !t->dead &&
                               t->hit(s->x, s->y, s->w(), s->h());
                    }));
        } else if (op == "sensing_touchingcolor" || op == "sensing_coloristouchingcolor") {
            if (!B.empty() && s->skin()[4].str() != lo)
                return ret(false);
            auto color = B.empty() ? lo : lower(B);
            for (auto t : actors)
                if (t != s && t->visible && !t->spec->costumes.empty() && t->skin()[4].str() == color &&
                    (t->stage || t->hit(s->x, s->y, s->w(), s->h())))
                    return ret(true);
            for (auto &p : lines)
                if (p.ink == color &&
                    s->hit((p.x + p.u) / 2, (p.y + p.v) / 2, (abs(p.x - p.u) + p.width) / 2,
                           (abs(p.y - p.v) + p.width) / 2))
                    return ret(true);
            ret(false);
        } else if (op == "sensing_distanceto") {
            auto [tx, ty] = xy(A);
            ret(hypot(s->x - tx, s->y - ty));
        } else if (op == "sensing_askandwait") {
            if (!j.warp)
                asks.emplace_back(j.id, A);
        } else if (op == "sensing_answer")
            ret(answer);
        else if (op == "sensing_keypressed")
            ret(lo == "any" ? !keys.empty() : bool(keys.count(lo)));
        else if (op == "sensing_mousedown")
            ret(down);
        else if (op == "sensing_mousex")
            ret(mx);
        else if (op == "sensing_mousey")
            ret(my);
        else if (op == "sensing_setdragmode")
            s->drag = lo == "draggable";
        else if (op == "sensing_loudness")
            ret(loudness);
        else if (op == "sensing_timer")
            ret((frame - timer) / 30.);
        else if (op == "sensing_resettimer")
            timer = frame;
        else if (op == "sensing_of") {
            auto t = find(A);
            if (!t)
                return ret(0);
            Dict props = {{"x position", t->x},
                          {"y position", t->y},
                          {"direction", t->dir},
                          {"costume #", t->costume + 1},
                          {"backdrop #", t->costume + 1},
                          {"costume name", t->skin()[0]},
                          {"backdrop name", t->skin()[0]},
                          {"volume", t->volume},
                          {"size", t->size}};
            ret(props.count(lower(B)) ? props[lower(B)] : var(t, B));
        } else if (op == "sensing_current") {
            auto now = time(nullptr);
            auto d = localtime(&now);
            Dict units = {{"year", d->tm_year + 1900},   {"month", d->tm_mon + 1}, {"date", d->tm_mday},
                          {"dayofweek", d->tm_wday + 1}, {"hour", d->tm_hour},     {"minute", d->tm_min},
                          {"second", d->tm_sec}};
            ret(units.count(lo) ? units[lo] : V(0));
        } else if (op == "sensing_dayssince2000")
            ret((time(nullptr) - 946684800.) / 86400);
        else if (op == "sensing_username")
            ret(getenv("OB_USERNAME") ? getenv("OB_USERNAME") : "");
        else if (op == "sound_volume")
            ret(s->volume);
        else if (op == "sound_stopallsounds") {
            voices.clear();
#ifndef OB_HEADLESS
            for (auto h : playing)
                StopSound(h);
#endif
        } else if (op == "sound_cleareffects")
            s->audio.clear();
        else if (has("sound_") && has("effect"))
            s->audio[lo] = clamp((has("change") ? s->audio[lo] : 0) + y, -360., 360.);
        else if (has("sound_") && has("volume"))
            s->volume = clamp((has("change") ? s->volume : 0) + x, 0., 100.);
        else if (has("sound_play")) {
            auto &sounds = s->spec->sounds;
            if (!sounds.empty()) {
                int idx = int(ob_mod(a.i() - 1, sounds.size()));
                for (int i = 0; i < int(sounds.size()); i++)
                    if (sounds[i][0].str() == A) {
                        idx = i;
                        break;
                    }
                auto &r = sounds[idx];
                double dur = r[2].num() / pow(2, s->audio["pitch"] / 120);
                play(s, r[1].str(), dur);
                if (has("done"))
                    wait(j, dur);
            }
        } else if (op == "music_getTempo")
            ret(tempo);
        else if (op == "music_setInstrument")
            s->instrument = a.i();
        else if (has("music_") && has("Tempo"))
            tempo = clamp(x + (has("change") ? tempo : 0), 20., 500.);
        else if (has("music_")) {
            bool rest = has("rest");
            double secs = (rest ? x : y) * 60 / tempo;
            wait(j, secs);
            if (!rest)
                play(s, "", secs, x, has("Drum"));
        } else if (op == "pen_clear")
            lines.clear();
        else if (op == "pen_stamp") {
            auto stamp = make_shared<Actor>(*s);
            stamp->say.clear();
            stamp->visible = true;
            lines.push_back(
                {s->x, s->y, s->x, s->y, s->skin()[4].str(), max(s->w(), s->h()) * 2, 0, stamp});
        } else if (op == "pen_penUp" || op == "pen_penDown")
            s->pen = has("Down");
        else if (op == "pen_setPenColorToColor") {
            if (lo.size() == 7 && lo[0] == '#')
                s->ink = lo;
            else {
                ostringstream color;
                color << '#' << hex << setw(6) << setfill('0') << (a.i() & 0xffffff);
                s->ink = color.str();
            }
            unsigned rgb = unsigned(strtoul(s->ink.c_str() + 1, nullptr, 16));
            double r = rgb >> 16, g = (rgb >> 8) & 255, b = rgb & 255;
            double hi = max({r, g, b}), delta = hi - min({r, g, b});
            s->col["brightness"] = hi * 100 / 255;
            s->col["saturation"] = hi ? 100 * delta / hi : 0;
            s->col["color"] = !delta ? 0
                                     : 100. / 6 *
                                           (hi == r   ? ob_mod((g - b) / delta, 6)
                                            : hi == g ? 2 + (b - r) / delta
                                                      : 4 + (r - g) / delta);
        } else if (has("pen_") && has("Size"))
            s->width = clamp(x + (has("change") ? s->width : 0), 1., 1200.);
        else if (has("pen_")) {
            string k = has("Param") ? lo : has("Hue") ? "color" : "brightness";
            double v = (has("Param") ? y : x / 2) + (has("change") ? s->col[k] : 0);
            s->col[k] = k == "color" ? ob_mod(v, 100) : clamp(v, 0., 100.);
            double hue = s->col["color"] * .06, sat = s->col["saturation"] * .01,
                   light = s->col["brightness"] * .01;
            ostringstream out;
            out << '#' << hex << setfill('0');
            for (double n : {5., 3., 1.}) {
                double q = ob_mod(n + hue, 6);
                out << setw(2) << int(round(255 * light * (1 - sat * clamp(min(q, 4 - q), 0., 1.))));
            }
            s->ink = out.str();
        } else
            throw runtime_error("unknown instruction " + op);
    }
    void play(Sprite s, string path, double secs, double note = 0, bool drum = false) {
        Voice v{frame + int(ceil(secs * 30)), path, {}};
        if (path.empty()) {
            double hz = 440 * pow(2, (clamp(note, 0., 127.) - 69) / 12);
            int count = int(22050 * clamp(secs, .01, 30.));
            uint32_t seed = 17;
            for (int i = 0; i < count; i++) {
                double p = 2 * RAD * 180 * hz * i / 22050;
                seed = 1664525u * seed + 1013904223u;
                double sample = sin(p) + .32 * sin(p * (2 + s->instrument % 5));
                if (drum)
                    sample = (.5 * sample + seed / 2147483648. - 1) * exp(-10. * i / count);
                v.samples.push_back(short(12000 * sample * min({1., i / 80., (count - i) / 200.})));
            }
        }
#ifndef OB_HEADLESS
        Sound sound =
            path.empty()
                ? LoadSoundFromWave(Wave{unsigned(v.samples.size()), 22050, 16, 1, v.samples.data()})
                : LoadSound(path.c_str());
        SetSoundPitch(sound, float(pow(2, s->audio["pitch"] / 120)));
        SetSoundVolume(sound, float(s->volume / 100));
        SetSoundPan(sound, float(.5 - clamp(s->audio["pan"], -100., 100.) / 200));
        PlaySound(sound);
        playing.push_back(sound);
#endif
        voices.push_back(std::move(v));
    }
#ifndef OB_HEADLESS
    void draw(Sprite s) {
        if (!s->visible)
            return;
        auto skin = s->skin();
        string path = skin[1].str();
        Vector2 p{float(240 + s->x), float(180 - s->y)};
        if (!path.empty()) {
            if (!textures.count(path))
                textures[path] = LoadTexture(path.c_str());
            auto tex = textures[path];
            float w = float(s->w()), h = float(s->h());
            DrawTexturePro(tex,
                           {0, 0, float(tex.width) * (s->style == "left-right" && s->dir < 0 ? -1 : 1),
                            float(tex.height)},
                           {p.x, p.y, 2 * w, 2 * h}, {w, h},
                           s->style == "all around" ? float(s->dir - 90) : 0,
                           Fade(WHITE, float(1 - s->effects["ghost"] / 100)));
        } else if (!s->stage)
            DrawCircleV(p, float(s->size / 20), ORANGE);
        if (!s->say.empty())
            DrawText(s->say.c_str(), int(p.x), int(p.y - 25), 16, BLACK);
    }
    void gui() {
        InitWindow(480, 360, "OneBlock");
        InitAudioDevice();
        SetTargetFPS(30);
        while (!WindowShouldClose() && !halted) {
            set<string> now;
            for (int k = 48; k <= 90; k++)
                if (IsKeyDown(k))
                    now.insert(lower(string(1, char(k))));
            for (auto [k, name] : map<int, string>{{KEY_SPACE, "space"},
                                                   {KEY_UP, "up arrow"},
                                                   {KEY_DOWN, "down arrow"},
                                                   {KEY_LEFT, "left arrow"},
                                                   {KEY_RIGHT, "right arrow"},
                                                   {KEY_ENTER, "enter"}})
                if (IsKeyDown(k))
                    now.insert(name);
            input(now, GetMouseX() - 240, 180 - GetMouseY(), IsMouseButtonDown(MOUSE_BUTTON_LEFT));
            if (!asks.empty()) {
                for (int k = GetCharPressed(); k; k = GetCharPressed()) {
                    int n = 0;
                    auto u = CodepointToUTF8(k, &n);
                    typed.append(u, n);
                }
                if (IsKeyPressed(KEY_BACKSPACE) && !typed.empty()) {
                    do {
                        typed.pop_back();
                    } while (!typed.empty() && ((unsigned char)typed.back() & 0xc0) == 0x80);
                }
                if (IsKeyPressed(KEY_ENTER)) {
                    answers.push_back(typed);
                    typed.clear();
                }
            }
            tick();
            BeginDrawing();
            ClearBackground(WHITE);
            draw(stage);
            for (auto &p : lines) {
                if (p.stamp) {
                    draw(p.stamp);
                    continue;
                }
                Color c = GetColor((unsigned(strtoul(p.ink.c_str() + 1, nullptr, 16)) << 8) | 255);
                DrawLineEx({float(240 + p.x), float(180 - p.y)}, {float(240 + p.u), float(180 - p.v)},
                           float(p.width), Fade(c, float(1 - p.alpha / 100)));
            }
            auto sorted = actors;
            stable_sort(sorted.begin(), sorted.end(),
                        [](Sprite a, Sprite b) { return a->layer < b->layer; });
            int row = 0;
            for (auto s : sorted) {
                if (!s->stage)
                    draw(s);
                for (auto k : s->watch) {
                    DrawText((k + ": " + (s->lists.count(k) ? contents(s->lists[k]) : var(s, k).str()))
                                 .c_str(),
                             4, row, 16, BLACK);
                    row += 20;
                }
            }
            if (!asks.empty())
                DrawText((asks.front().second + " " + typed).c_str(), 4, 335, 16, BLACK);
            EndDrawing();
            playing.erase(remove_if(playing.begin(), playing.end(),
                                    [](Sound h) {
                                        if (IsSoundPlaying(h))
                                            return false;
                                        UnloadSound(h);
                                        return true;
                                    }),
                          playing.end());
        }
        for (auto h : playing)
            UnloadSound(h);
        for (auto &p : textures)
            UnloadTexture(p.second);
        CloseAudioDevice();
        CloseWindow();
    }
#endif
    int run(int argc, char **argv) {
        std::setlocale(LC_CTYPE, "");
        int frames = 900;
        set<string> initial;
        double x = 0, y = 0;
        bool pressed = false;
        for (int i = 1; i < argc; i++) {
            string opt = argv[i];
            if (opt == "--frames" && i + 1 < argc)
                frames = stoi(argv[++i]);
            else if (opt == "--answer" && i + 1 < argc)
                answers.push_back(argv[++i]);
            else if (opt == "--key" && i + 1 < argc)
                initial.insert(argv[++i]);
            else if (opt == "--loudness" && i + 1 < argc)
                loudness = stod(argv[++i]);
            else if (opt == "--mouse" && i + 3 < argc) {
                x = stod(argv[++i]);
                y = stod(argv[++i]);
                pressed = stoi(argv[++i]);
            }
        }
        fire("event_whenflagclicked");
#ifdef OB_HEADLESS
        input(initial, x, y, pressed);
        while (frame < frames && !halted) {
            if (!asks.empty() && answers.empty()) {
                string a;
                getline(cin, a);
                answers.push_back(a);
            }
            tick();
        }
#else
        filesystem::current_path(filesystem::absolute(argv[0]).parent_path());
        gui();
#endif
        return 0;
    }
};
