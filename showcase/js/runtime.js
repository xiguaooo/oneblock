'use strict';
const browser = typeof document !== 'undefined';
const text = v => String(v),
    lower = v => text(v).toLowerCase(),
    num = v => Number.isFinite(+v) ? +v : 0;
const truth = v => typeof v === 'string' ? v !== '' && v !== '0' && lower(v) !== 'false' : !!num(v);
const cmp = (a, b) => {
    if (text(a).trim() && text(b).trim() && isFinite(+a) && isFinite(+b)) return +a - +b;
    a = lower(a);
    b = lower(b);
    return (a > b) - (a < b)
};
const clamp = (x, l, h) => Math.max(l, Math.min(h, x)),
    mod = (x, y) => ((x % y) + y) % y,
    rad = Math.PI / 180;
const contents = l => l.join(l.every(v => text(v).length === 1) ? '' : ' ');
const angle = x => 180 - mod(180 - x, 360),
    byte = x => clamp(Math.round(x), 0, 255);
const hex = p => '#' + p.slice(0, 3).map(v => v.toString(16).padStart(2, '0')).join('');

function hsv(h, s, v) {
    const channel = k => {
        k = mod(h * 6 + k, 6);
        return byte(255 * v * (1 - s * clamp(Math.min(k, 4 - k), 0, 1)))
    };
    return [channel(5), channel(3), channel(1)]
}

function hue([r, g, b]) {
    let v = Math.max(r, g, b),
        d = v - Math.min(r, g, b);
    return [!d ? 0 : mod((v === r ? (g - b) / d : v === g ? 2 + (b - r) / d : 4 + (r - g) / d) / 6, 1), v ? d / v : 0, v / 255]
}
const rgb = s => [1, 3, 5].map(k => parseInt(s.slice(k, k + 2), 16));
const over = (p, base) => base.map((v, i) => byte((p[i] * p[3] + v * (255 - p[3])) / 255));

function file(name) {
    return browser ? Uint8Array.from(atob(FILES[name]), c => c.charCodeAt(0)) : require('fs').readFileSync(require('path').join(__dirname, name))
}
const bitmaps = new Map();

function sample(c, e, x, y) {
    const w = c[5],
        h = c[6];
    if (x < 0 || x >= w || y < 0 || y >= h) return [0, 0, 0, 0];
    let u = x / w,
        v = y / h;
    if (e.mosaic) {
        let n = clamp(Math.round(1 + Math.abs(e.mosaic) / 10), 1, 512);
        u = u * n % 1;
        v = v * n % 1
    }
    if (e.pixelate) {
        const n = Math.abs(e.pixelate) / 10;
        u = (Math.floor(u * w / n) + .5) * n / w;
        v = (Math.floor(v * h / n) + .5) * n / h
    }
    if (e.whirl || e.fisheye) {
        let a = 2 * u - 1,
            d = 2 * v - 1,
            r = Math.hypot(a, d),
            t = Math.atan2(d, a) + (e.whirl || 0) * rad * Math.max(0, 1 - r) ** 2;
        if (r > 0 && r < 1) r **= Math.max(0, 1 + (e.fisheye || 0) / 100);
        u = (1 + r * Math.cos(t)) / 2;
        v = (1 + r * Math.sin(t)) / 2
    }
    if (!bitmaps.has(c[1])) bitmaps.set(c[1], file(c[1] + '.rgba'));
    const i = 4 * (clamp(Math.floor(v * h), 0, h - 1) * w + clamp(Math.floor(u * w), 0, w - 1)),
        data = bitmaps.get(c[1]);
    let p = [data[i], data[i + 1], data[i + 2]];
    if (e.color) {
        let [h, s, v] = hue(p);
        p = hsv(h + e.color / 200, s, v)
    }
    return [...p.map(v => byte(v + 2.55 * (e.brightness || 0))), byte(data[i + 3] * (1 - (e.ghost || 0) / 100))];
}
class Actor {
    constructor(t) {
        this.t = t;
        [this.name, this.stage, this.x, this.y, this.dir, this.size, this.volume, this.visible, this.layer, this.style, this.index, this.drag] = t.config;
        Object.assign(this, {
            vars: new Map(Object.entries(t.variables)),
            lists: new Map(Object.entries(t.lists)),
            watch: new Set(t.watches),
            fx: {},
            audio: {},
            pen: false,
            ink: '#0000ff',
            width: 1,
            instrument: 1,
            col: {
                color: 66.66,
                saturation: 100,
                brightness: 100,
                transparency: 0
            },
            edges: new Map()
        })
    }
    copy() {
        const {
            t,
            ...state
        } = this;
        return Object.assign(new Actor(t), structuredClone(state))
    }
    skin() {
        return this.t.costumes[this.index % this.t.costumes.length] || ['', '', 10, 10, '', 10, 10, 5, 5, 1]
    }
    radius() {
        let c = this.skin();
        return Math.hypot(Math.max(Math.abs(c[7]), Math.abs(c[5] - c[7])), Math.max(Math.abs(c[8]), Math.abs(c[6] - c[8]))) * this.size / 100 / c[9]
    }
    pixel(x, y) {
        let c = this.skin(),
            t = this.style === 'all around' ? (this.dir - 90) * rad : 0,
            a = (x - this.x) * 100 * c[9] / this.size,
            d = (this.y - y) * 100 * c[9] / this.size;
        if (!c[1] || !this.size) return [0, 0, 0, !this.stage && Math.max(Math.abs(a), Math.abs(d)) <= 5 ? 255 : 0];
        return sample(c, this.fx, c[7] + (a * Math.cos(t) + d * Math.sin(t)) * (this.style === 'left-right' && this.dir < 0 ? -1 : 1), c[8] + d * Math.cos(t) - a * Math.sin(t))
    }
}
class VM {
    constructor(prog) {
        this.actors = prog.map(t => new Actor(t));
        this.stage = this.actors[0];
        this.tempo = this.stage.t.tempo;
        Object.assign(this, {
            seed: 1,
            jobs: [],
            lines: [],
            frame: 0,
            timer: 0,
            loud: 0,
            mx: 0,
            my: 0,
            keys: new Set(),
            answer: '',
            answers: [],
            asks: [],
            voices: []
        });
        this.fire('event_whenflagclicked')
    }
    random() {
        this.seed = (Math.imul(this.seed, 1664525) + 1013904223) >>> 0;
        return this.seed / 4294967296
    }
    owner(s, k, type = 'vars') {
        return !s[type].has(k) && this.stage[type].has(k) ? this.stage : s
    }
    list(s, k) {
        let m = this.owner(s, k, 'lists').lists;
        if (!m.has(k)) m.set(k, []);
        return m.get(k)
    }
    variable(s, k) {
        return this.owner(s, k).vars.get(k) ?? 0
    }
    find(k) {
        return this.actors.find(s => s.name === k || (s.stage && k === '_stage_'))
    }
    xy(k) {
        let t = this.find(k);
        return k === '_mouse_' ? [this.mx, this.my] : k === '_random_' ? [Math.floor(this.random() * 481) - 240, Math.floor(this.random() * 361) - 180] : t ? [t.x, t.y] : [0, 0]
    }
    move(s, x, y) {
        if (s.pen) this.lines.push({
            a: s.x,
            b: s.y,
            x,
            y,
            ink: s.ink,
            width: s.width,
            alpha: s.col.transparency
        });
        s.x = x;
        s.y = y
    }
    job(s, pc) {
        return {
            s,
            pc,
            stack: [],
            args: [],
            calls: [],
            loops: [],
            wake: 0,
            wait: [],
            warp: false
        }
    }
    fire(event, msg = '', only = null) {
        let spawned = [];
        for (let s of this.actors)
            if (!s.dead && (!only || only === s))
                for (let [op, k, pc] of s.t.hats)
                    if (event === op && (lower(k) === lower(msg) || (op === 'event_whenkeypressed' && k === 'any'))) spawned.push(this.job(s, pc));
        this.jobs.push(...spawned);
        return spawned
    }
    input(keys, x, y, down) {
        this.mx = x;
        this.my = y;
        for (let k of [...keys].sort())
            if (!this.keys.has(k)) this.fire('event_whenkeypressed', k);
        if (down && !this.down) {
            let s = this.actors.filter(s => !s.stage && s.visible && s.pixel(x, y)[3]).sort((a, b) => b.layer - a.layer)[0] || this.stage;
            this.fire(s.stage ? 'event_whenstageclicked' : 'event_whenthisspriteclicked', '', s);
            if (s.drag) this.drag = s
        }
        if (!down) this.drag = null;
        if (this.drag) this.move(this.drag, x, y);
        this.keys = new Set(keys);
        this.down = down
    }
    tick() {
        if (this.halted) return;
        for (let s of this.actors) {
            if (s.until && this.frame >= s.until) s.say = '';
            for (let [, k, pc, check] of s.t.hats)
                if (check >= 0) {
                    let j = this.job(s, check);
                    this.step(j);
                    let high = (lower(k) === 'loudness' ? this.loud : (this.frame - this.timer) / 30) > num(j.stack.pop());
                    if (high && !s.edges.get(pc)) this.jobs.push(this.job(s, pc));
                    s.edges.set(pc, high)
                }
        }
        if (this.asks.length && this.answers.length) {
            this.answer = this.answers.shift();
            this.asks.shift().asking = false
        }
        for (let j of [...this.jobs]) {
            if (j.done || j.s.dead || this.frame < j.wake || j.asking || j.wait.some(t => !t.done && !t.s.dead)) continue;
            j.wait = [];
            if (j.glide) {
                let [start, end, x, y, u, v] = j.glide, f = Math.min(1, (this.frame - start) / (end - start));
                this.move(j.s, x + (u - x) * f, y + (v - y) * f);
                if (f < 1) continue;
                j.glide = null
            }
            this.step(j)
        }
        this.jobs = this.jobs.filter(j => !j.done && !j.s.dead);
        this.actors = this.actors.filter(s => !s.dead);
        this.frame++
    }
    step(j) {
        let l = j.stack,
            s = j.s;
        for (let budget = 200000; budget--;) {
            let [op, k] = s.t.code[j.pc++];
            switch (op) {
                case 'push':
                    l.push(k);
                    break;
                case 'get':
                    l.push(this.variable(s, k));
                    break;
                case 'list':
                    l.push(contents(this.list(s, k)));
                    break;
                case 'arg':
                    l.push(j.args[k]);
                    break;
                case 'threshold':
                    j.done = true;
                    return;
                case 'jump':
                    j.pc = k;
                    break;
                case 'jt':
                case 'jf':
                    if (truth(l.pop()) === (op === 'jt')) j.pc = k;
                    break;
                case 'repeat': {
                    let n = Math.round(num(l.pop()));
                    if (n > 0) j.loops.push(n);
                    else j.pc = k;
                    break
                }
                case 'next':
                    if (--j.loops[j.loops.length - 1]) j.pc = k;
                    else j.loops.pop();
                    if (!j.warp) return;
                    break;
                case 'yield':
                    if (!j.warp) return;
                    break;
                case 'call': {
                    let [pc, n, w] = s.t.defs[k];
                    j.calls.push([j.pc, j.args, j.warp]);
                    j.args = l.splice(l.length - n);
                    j.pc = pc;
                    j.warp ||= w;
                    break
                }
                case 'return':
                    if (!j.calls.length) {
                        j.done = true;
                        return
                    } [j.pc, j.args, j.warp] = j.calls.pop();
                    break;
                case 'unsupported':
                    console.error('4108: ' + k);
                    break;
                case 'bridge':
                    console.log(text(l.pop()));
                    break;
                default: {
                    let val = this.exec(j, op, ...l.splice(l.length - k));
                    if (val !== undefined) l.push(val);
                    if (j.done || j.wake > this.frame || j.wait.length || j.glide || j.asking) return
                }
            }
        }
        if (j.warp) throw Error('warp instruction budget exceeded')
    }
    wait(j, x) {
        if (!j.warp) j.wake = this.frame + Math.max(1, Math.ceil(x * 30))
    }
    touching(s, obj, color, source) {
        if (obj === '_mouse_') return !!s.pixel(this.mx, this.my)[3];
        let r = s.radius(),
            edge = obj === '_edge_';
        const near = this.actors.filter(t => t !== s && !t.stage && !t.dead && t.visible && (!obj || obj === t.name) && Math.hypot(t.x - s.x, t.y - s.y) <= r + t.radius()).sort((a, b) => a.layer - b.layer);
        if (obj && !edge && (!s.visible || !near.length)) return false;
        for (let x = Math.floor(s.x - r) + .5; x < s.x + r; x++)
            for (let y = Math.floor(s.y - r) + .5; y < s.y + r; y++) {
                let p = s.pixel(x, y);
                if (!p[3]) continue;
                if (edge) {
                    if (Math.abs(x) >= 239.5 || Math.abs(y) >= 179.5) return true;
                    continue
                }
                if (obj) {
                    if (near.some(t => t.pixel(x, y)[3])) return true;
                    continue
                }
                if ((source && hex(p) !== lower(source)) || Math.abs(x) > 240 || Math.abs(y) > 180) continue;
                let bg = over(this.stage.pixel(x, y), [255, 255, 255]);
                for (let l of this.lines) {
                    if (l.stamp) {
                        bg = over(l.stamp.pixel(x, y), bg);
                        continue
                    }
                    let u = l.x - l.a,
                        v = l.y - l.b,
                        f = clamp(((x - l.a) * u + (y - l.b) * v) / Math.max(1e-12, u * u + v * v), 0, 1);
                    if (Math.hypot(x - l.a - f * u, y - l.b - f * v) <= l.width / 2) bg = over([...rgb(l.ink), byte(255 * (1 - l.alpha / 100))], bg)
                }
                for (let t of near) bg = over(t.pixel(x, y), bg);
                if (hex(bg) === lower(color)) return true
            }
        return false
    }
    exec(j, o, a = '', b = '', c = '') {
        let s = j.s,
            x = num(a),
            y = num(b),
            z = num(c),
            A = text(a),
            B = text(b),
            lo = lower(a),
            change = o.includes('change');
        switch (o) {
            case 'operator_add':
                return x + y;
            case 'operator_subtract':
                return x - y;
            case 'operator_multiply':
                return x * y;
            case 'operator_divide':
                return x / y;
            case 'operator_mod':
                return mod(x, y);
            case 'operator_random': {
                let l = Math.min(x, y),
                    h = Math.max(x, y),
                    r = this.random();
                return Number.isInteger(l) && Number.isInteger(h) ? l + Math.floor((h - l + 1) * r) : l + (h - l) * r
            }
            case 'operator_gt':
                return cmp(a, b) > 0;
            case 'operator_lt':
                return cmp(a, b) < 0;
            case 'operator_equals':
                return !cmp(a, b);
            case 'operator_and':
                return truth(a) && truth(b);
            case 'operator_or':
                return truth(a) || truth(b);
            case 'operator_not':
                return !truth(a);
            case 'operator_join':
                return A + B;
            case 'operator_letter_of':
                return x >= 1 ? B.charAt(Math.trunc(x) - 1) : '';
            case 'operator_length':
                return A.length;
            case 'operator_contains':
                return lo.includes(lower(b));
            case 'operator_round':
                return Math.round(x);
            case 'operator_mathop':
                return num(({
                    abs: Math.abs(y),
                    floor: Math.floor(y),
                    ceiling: Math.ceil(y),
                    sqrt: Math.sqrt(y),
                    sin: Math.round(Math.sin(y * rad)*1e10)/1e10,
                    cos: Math.round(Math.cos(y * rad)*1e10)/1e10,
                    tan: Math.round(Math.tan(y * rad)*1e10)/1e10,
                    asin: Math.asin(y) / rad,
                    acos: Math.acos(y) / rad,
                    atan: Math.atan(y) / rad,
                    ln: Math.log(y),
                    log: Math.log10(y),
                    'e ^': Math.exp(y),
                    '10 ^': 10 ** y
                })[lo]);
            case 'data_variable':
                return this.variable(s, A);
            case 'data_setvariableto':
            case 'data_changevariableby':
                this.owner(s, A).vars.set(A, change ? num(this.variable(s, A)) + y : b);
                return;
            case 'data_showvariable':
            case 'data_showlist':
            case 'data_hidevariable':
            case 'data_hidelist':
                this.owner(s, A, o.includes('list') ? 'lists' : 'vars').watch[o.includes('show') ? 'add' : 'delete'](A);
                return;
            case 'motion_xposition':
                return s.x;
            case 'motion_yposition':
                return s.y;
            case 'motion_direction':
                return s.dir;
            case 'looks_size':
                return s.size;
            case 'looks_show':
            case 'looks_hide':
                s.visible = o === 'looks_show';
                return;
            case 'looks_changesizeby':
            case 'looks_setsizeto':
                s.size = Math.max(0, (change ? s.size : 0) + x);
                return;
            case 'looks_changeeffectby':
            case 'looks_seteffectto':
                s.fx[lo] = (change ? s.fx[lo] || 0 : 0) + y;
                return;
            case 'looks_cleargraphiceffects':
                s.fx = {};
                return;
            case 'looks_gotofrontback':
                s.layer = lo === 'front' ? Math.max(...this.actors.map(t => t.layer)) + 1 : Math.min(...this.actors.map(t => t.layer)) - 1;
                return;
            case 'looks_goforwardbackwardlayers':
                s.layer += Math.trunc(y) * (lo === 'forward' ? 1 : -1);
                return;
            case 'event_broadcast':
            case 'event_broadcastandwait': {
                let jobs = this.fire('event_whenbroadcastreceived', A);
                if (o.endsWith('wait') && !j.warp) j.wait = jobs;
                return
            }
            case 'control_wait':
                this.wait(j, x);
                return;
            case 'control_stop':
                if (lo === 'all') this.halted = true;
                for (let q of this.jobs)
                    if (lo === 'all' || (lo === 'this script' ? q === j : q.s === s && q !== j)) q.done = true;
                return;
            case 'control_create_clone_of': {
                let t = A === '_myself_' ? s : this.find(A);
                if (t && !t.stage && this.actors.filter(v => v.clone).length < 300) {
                    let u = t.copy();
                    u.clone = true;
                    this.actors.push(u);
                    this.fire('control_start_as_clone', '', u)
                }
                return
            }
            case 'control_delete_this_clone':
                if (s.clone) s.dead = j.done = true;
                return;
            case 'sensing_touchingobject':
                return this.touching(s, A);
            case 'sensing_touchingcolor':
            case 'sensing_coloristouchingcolor':
                return this.touching(s, null, B || A, B && A);
            case 'sensing_distanceto': {
                let [u, v] = this.xy(A);
                return Math.hypot(s.x - u, s.y - v)
            }
            case 'sensing_askandwait':
                if (!j.warp) {
                    j.asking = true;
                    j.question = A;
                    this.asks.push(j)
                }
                return;
            case 'sensing_answer':
                return this.answer;
            case 'sensing_keypressed':
                return lo === 'any' ? !!this.keys.size : this.keys.has(lo);
            case 'sensing_mousedown':
                return this.down;
            case 'sensing_mousex':
                return this.mx;
            case 'sensing_mousey':
                return this.my;
            case 'sensing_setdragmode':
                s.drag = lo === 'draggable';
                return;
            case 'sensing_loudness':
                return this.loud;
            case 'sensing_timer':
                return (this.frame - this.timer) / 30;
            case 'sensing_resettimer':
                this.timer = this.frame;
                return;
            case 'sensing_of': {
                let t = this.find(A);
                return t ? ({
                    'x position': t.x,
                    'y position': t.y,
                    direction: t.dir,
                    'costume #': t.index + 1,
                    'backdrop #': t.index + 1,
                    'costume name': t.skin()[0],
                    'backdrop name': t.skin()[0],
                    volume: t.volume,
                    size: t.size
                })[lower(b)] ?? this.variable(t, B) : 0
            }
            case 'sensing_current': {
                let d = new Date();
                return ({
                    year: d.getFullYear(),
                    month: d.getMonth() + 1,
                    date: d.getDate(),
                    dayofweek: d.getDay() + 1,
                    hour: d.getHours(),
                    minute: d.getMinutes(),
                    second: d.getSeconds()
                })[lo] || 0
            }
            case 'sensing_dayssince2000':
                return (Date.now() - 946684800000) / 86400000;
            case 'sensing_username':
                return browser ? '' : process.env.OB_USERNAME || '';
            case 'sound_volume':
                return s.volume;
            case 'sound_stopallsounds':
                for (let v of this.voices) v.stop();
                this.voices = [];
                return;
            case 'sound_cleareffects':
                s.audio = {};
                return;
            case 'sound_changeeffectby':
            case 'sound_seteffectto':
                s.audio[lo] = clamp((change ? s.audio[lo] || 0 : 0) + y, -360, 360);
                return;
            case 'sound_changevolumeby':
            case 'sound_setvolumeto':
                s.volume = clamp((change ? s.volume : 0) + x, 0, 100);
                return;
            case 'sound_play':
            case 'sound_playuntildone': {
                let l = s.t.sounds,
                    t = l.find(v => v[0] === A) || l[mod(Math.trunc(x) - 1, l.length)];
                if (t) {
                    this.play(s, t[1]);
                    if (o.endsWith('done')) this.wait(j, t[2] / 2 ** ((s.audio.pitch || 0) / 120))
                }
                return
            }
            case 'music_getTempo':
                return this.tempo;
            case 'music_setInstrument':
                s.instrument = Math.trunc(x);
                return;
            case 'music_changeTempo':
            case 'music_setTempo':
                this.tempo = clamp(x + (change ? this.tempo : 0), 20, 500);
                return;
            case 'pen_clear':
                this.lines = [];
                return;
            case 'pen_stamp': {
                let stamp = s.copy();
                stamp.visible = true;
                stamp.say = '';
                this.lines.push({
                    stamp
                });
                return
            }
            case 'pen_penUp':
            case 'pen_penDown':
                s.pen = o === 'pen_penDown';
                return;
            case 'pen_setPenColorToColor': {
                s.ink = /^#[\da-f]{6}$/.test(lo) ? lo : '#' + (x & 0xffffff).toString(16).padStart(6, '0');
                [s.col.color, s.col.saturation, s.col.brightness] = hue(rgb(s.ink)).map(v => v * 100);
                return
            }
            case 'pen_setPenSizeTo':
            case 'pen_changePenSizeBy':
                s.width = clamp(x + (change ? s.width : 0), 1, 1200);
                return;
        }
        if (o.startsWith('data_')) {
            let l = this.list(s, A),
                n = l.length + (o === 'data_insertatlist'),
                i = B === 'last' ? n - 1 : ['random', 'any'].includes(B) ? Math.floor(this.random() * n) : Math.floor(y) - 1,
                ok = i >= 0 && i < n;
            switch (o) {
                case 'data_listcontents':
                    return contents(l);
                case 'data_itemoflist':
                    return ok ? l[i] : '';
                case 'data_itemnumoflist':
                    return l.findIndex(v => !cmp(v, b)) + 1;
                case 'data_lengthoflist':
                    return l.length;
                case 'data_listcontainsitem':
                    return l.some(v => !cmp(v, b));
                case 'data_addtolist':
                    l.push(b);
                    break;
                case 'data_deletealloflist':
                    l.length = 0;
                    break;
                case 'data_deleteoflist':
                    if (B === 'all') l.length = 0;
                    else if (ok) l.splice(i, 1);
                    break;
                case 'data_insertatlist':
                    if (ok) l.splice(i, 0, c);
                    break;
                case 'data_replaceitemoflist':
                    if (ok) l[i] = c;
                    break;
                default:
                    throw Error(o)
            }
            return
        }
        if (o.startsWith('motion_')) {
            let u = s.x,
                v = s.y;
            switch (o) {
                case 'motion_movesteps':
                    u += x * Math.round(Math.sin(s.dir * rad) * 1e12) / 1e12;
                    v += x * Math.round(Math.cos(s.dir * rad) * 1e12) / 1e12;
                    break;
                case 'motion_changexby':
                    u += x;
                    break;
                case 'motion_changeyby':
                    v += x;
                    break;
                case 'motion_setx':
                    u = x;
                    break;
                case 'motion_sety':
                    v = x;
                    break;
                case 'motion_gotoxy':
                    u = x;
                    v = y;
                    break;
                case 'motion_goto':
                    [u, v] = this.xy(A);
                    break;
                case 'motion_glideto':
                case 'motion_glidesecstoxy':
                    [u, v] = o === 'motion_glideto' ? this.xy(B) : [y, z];
                    if (x > 0 && !j.warp) {
                        j.glide = [this.frame, this.frame + Math.ceil(x * 30), s.x, s.y, u, v];
                        return
                    }
                    break;
                case 'motion_ifonedgebounce': {
                    let w = Math.max(0, 240 - s.skin()[2] * s.size / 200),
                        h = Math.max(0, 180 - s.skin()[3] * s.size / 200);
                    if (Math.abs(u) >= w) {
                        s.dir = angle(-s.dir);
                        u = clamp(u, -w, w)
                    }
                    if (Math.abs(v) >= h) {
                        s.dir = angle(180 - s.dir);
                        v = clamp(v, -h, h)
                    }
                    break
                }
                case 'motion_setrotationstyle':
                    s.style = A;
                    return;
                case 'motion_pointtowards': {
                    let [a, b] = this.xy(A);
                    s.dir = angle(Math.atan2(a - u, b - v) / rad);
                    return
                }
                default:
                    s.dir = angle(o === 'motion_pointindirection' ? x : s.dir + x * (o === 'motion_turnright' ? 1 : -1));
                    return
            }
            this.move(s, u, v);
            return
        }
        if (o.startsWith('looks_')) {
            if (/^looks_(say|think)/.test(o)) {
                s.say = A;
                s.until = 0;
                console.log(A);
                if (o.endsWith('secs')) {
                    this.wait(j, y);
                    s.until = j.wake || this.frame + 1
                }
                return
            }
            let bg = o.includes('backdrop'),
                t = bg ? this.stage : s;
            if (o.endsWith('numbername')) return lo === 'name' ? t.skin()[0] : t.index + 1;
            let l = t.t.costumes,
                i = l.findIndex(v => v[0] === A);
            if (i < 0) i = o.includes('next') || lo.startsWith('next') ? t.index + 1 : lo.startsWith('previous') ? t.index - 1 : Math.trunc(x) - 1;
            if (l.length) t.index = mod(i, l.length);
            if (bg) {
                let jobs = this.fire('event_whenbackdropswitchesto', t.skin()[0]);
                if (o.endsWith('andwait') && !j.warp) j.wait = jobs
            }
            return
        }
        if (o.startsWith('music_')) {
            let rest = o === 'music_restForBeats',
                secs = (rest ? x : y) * 60 / this.tempo;
            this.wait(j, secs);
            if (!rest) this.play(s, null, x, secs, o.includes('Drum'));
            return
        }
        if (o.startsWith('pen_')) {
            let param = o.includes('Param'),
                k = param ? lo : o.includes('Hue') ? 'color' : 'brightness',
                v = (param ? y : x / 2) + (change ? s.col[k] || 0 : 0);
            s.col[k] = k === 'color' ? mod(v, 100) : clamp(v, 0, 100);
            s.ink = hex(hsv(s.col.color / 100, s.col.saturation / 100, s.col.brightness / 100));
            return
        }
        throw Error('unknown opcode ' + o)
    }
    async play(s, path, note, secs, drum) {
        let ctx = this.audio;
        if (!ctx) return;
        let voice = ctx.createBufferSource(),
            gain = ctx.createGain(),
            pan = ctx.createStereoPanner();
        voice.playbackRate.value = 2 ** ((s.audio.pitch || 0) / 120);
        gain.gain.value = s.volume / 100;
        pan.pan.value = clamp((s.audio.pan || 0) / 100, -1, 1);
        voice.connect(gain).connect(pan).connect(ctx.destination);
        if (path) voice.buffer = await ctx.decodeAudioData(file(path).buffer);
        else {
            let b = ctx.createBuffer(1, Math.ceil(clamp(secs, .01, 30) * 22050), 22050),
                p = b.getChannelData(0);
            for (let i = 0; i < p.length; i++) {
                let t = 2 * Math.PI * 440 * 2 ** ((note - 69) / 12) * i / 22050;
                p[i] = .36 * (drum ? (Math.random() * 2 - 1) * Math.exp(-10 * i / p.length) : Math.sin(t) + .32 * Math.sin(t * (2 + s.instrument % 5))) * Math.min(1, i / 80, (p.length - i) / 200)
            }
            voice.buffer = b
        }
        this.voices.push(voice);
        voice.onended = () => this.voices = this.voices.filter(v => v !== voice);
        voice.start(); if (location.search.includes("trace")) console.log("WebAudio " + ctx.state + " duration=" + voice.buffer.duration)
    }
}

function run(prog, args) {
    let w = new VM(prog),
        frames = 900,
        keys = new Set(),
        mouse = [0, 0, 0];
    for (let i = 0; i < args.length; i++) switch (args[i]) {
        case '--frames':
            frames = +args[++i];
            break;
        case '--key':
            keys.add(args[++i]);
            break;
        case '--answer':
            w.answers.push(args[++i]);
            break;
        case '--loudness':
            w.loud = +args[++i];
            break;
        case '--mouse':
            mouse = args.slice(i + 1, i + 4).map(Number);
            i += 3;
            break
    }
    w.input(keys, mouse[0], mouse[1], !!mouse[2]);
    let lines;
    while (w.frame < frames && !w.halted) {
        if (w.asks.length && !w.answers.length) {
            lines ??= require('fs').readFileSync(0, 'utf8').split(/\r?\n/);
            w.answers.push(lines.shift() || '')
        }
        w.tick()
    }
}
if (!browser) module.exports = {
    run
};
else {
    const canvas = document.querySelector('canvas'),
        ctx = canvas.getContext('2d'),
        w = new VM(PROGRAM),
        images = new Map(),
        keys = new Set();
    let x = 0,
        y = 0,
        down = false;
    const audio = () => {
        w.audio ??= new AudioContext();
        w.audio.resume();
        document.querySelector('#audio').textContent = 'Sound on'
    };
    const key = e => ({
        ArrowLeft: 'left arrow',
        ArrowRight: 'right arrow',
        ArrowUp: 'up arrow',
        ArrowDown: 'down arrow',
        ' ': 'space'
    })[e.key] || lower(e.key);
    window.onkeydown = e => {
        audio();
        keys.add(key(e));
        if (e.key.startsWith('Arrow') || e.key === ' ') e.preventDefault()
    };
    window.onkeyup = e => keys.delete(key(e));
    window.onblur = () => {
        keys.clear();
        down = false
    };
    canvas.onpointermove = e => {
        let b = canvas.getBoundingClientRect();
        x = (e.clientX - b.left) * 480 / b.width - 240;
        y = 180 - (e.clientY - b.top) * 360 / b.height
    };
    canvas.onpointerdown = e => {
        canvas.setPointerCapture(e.pointerId);
        canvas.onpointermove(e);
        down = true
    };
    window.onpointerup = () => down = false;
    window.onpointerdown = audio;

    function label(str, x, y) {
        ctx.font = '14px sans-serif';
        ctx.fillStyle = 'white';
        ctx.fillRect(x, y, ctx.measureText(str).width + 5, 18);
        ctx.fillStyle = 'black';
        ctx.fillText(str, x + 2, y + 14)
    }

    function draw(s) {
        if (!s.visible) return;
        let c = s.skin(),
            k = c[1] + JSON.stringify(s.fx);
        ctx.save();
        ctx.translate(240 + s.x, 180 - s.y);
        if (s.style === 'all around') ctx.rotate((s.dir - 90) * rad);
        if (s.style === 'left-right' && s.dir < 0) ctx.scale(-1, 1);
        let f = s.size / 100 / c[9];
        ctx.scale(f, f);
        if (c[1]) {
            if (!images.has(k)) {
                let el = document.createElement('canvas');
                el.width = c[5];
                el.height = c[6];
                let g = el.getContext('2d'),
                    p = g.createImageData(c[5], c[6]);
                for (let y = 0; y < c[6]; y++)
                    for (let x = 0; x < c[5]; x++) p.data.set(sample(c, s.fx, x + .5, y + .5), 4 * (x + y * c[5]));
                g.putImageData(p, 0, 0);
                if (images.size > 128) images.clear();
                images.set(k, el)
            }
            ctx.imageSmoothingEnabled = false;
            ctx.drawImage(images.get(k), -c[7], -c[8])
        } else if (!s.stage) ctx.fillRect(-5, -5, 10, 10);
        ctx.restore();
        if (s.say) label(s.say, s.x + 240, 155 - s.y)
    }

    function frame() {
        w.input(keys, x, y, down);
        if (w.asks.length) w.answers.push(prompt(w.asks[0].question) || '');
        w.tick();
        ctx.fillStyle = 'white';
        ctx.fillRect(0, 0, 480, 360);
        draw(w.stage);
        for (let l of w.lines) {
            if (l.stamp) {
                draw(l.stamp);
                continue
            }
            ctx.beginPath();
            ctx.lineCap = 'round';
            ctx.lineWidth = l.width;
            ctx.strokeStyle = l.ink;
            ctx.globalAlpha = 1 - l.alpha / 100;
            ctx.moveTo(240 + l.a, 180 - l.b);
            ctx.lineTo(240 + l.x, 180 - l.y);
            ctx.stroke();
            ctx.globalAlpha = 1
        }
        let row = 0;
        for (let s of [...w.actors].sort((a, b) => a.layer - b.layer)) {
            if (!s.stage) draw(s);
            for (let k of [...s.watch].sort()) label(k + ': ' + (s.lists.has(k) ? contents(s.lists.get(k)) : w.variable(s, k)), 4, row++ * 20)
        }
        canvas.dataset.frame = w.frame;
        if (location.search.includes('trace') && w.frame === 60) console.log('frame=60 fps=' + (59000 / (performance.now()-started)).toFixed(2));
        if(location.search.includes('trace') && (down || keys.size)) console.log('input frame='+w.frame+' keys='+keys.size+' mouse='+down+' x='+w.actors[1]?.x);
        if (!w.halted && w.frame !== Number(new URLSearchParams(location.search).get('pause'))) setTimeout(frame, Math.max(0, (next += 1000 / 30) - performance.now()))
    }
    let next = performance.now(); const started = next;
    frame();
}
