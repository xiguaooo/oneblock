//! Native driver. The bytecode/OBValue core is statically linked, never spawned.
use std::{
    env,
    ffi::{c_char, c_void, CString},
    io,
};
type VM = *mut c_void;
extern "C" {
    fn ob_new(data: *const u8, size: usize) -> VM;
    fn ob_free(w: VM);
    fn ob_answer(w: VM, s: *const c_char);
    fn ob_asking(w: VM) -> bool;
    fn ob_input(w: VM, keys: *const c_char, x: f64, y: f64, down: bool, volume: f64);
    fn ob_step(w: VM) -> bool;
}
struct World(VM);
impl Drop for World {
    fn drop(&mut self) {
        unsafe { ob_free(self.0) }
    }
}
impl World {
    fn answer(&self, text: &str) {
        unsafe { ob_answer(self.0, CString::new(text).unwrap().as_ptr()) }
    }
    fn input(&self, keys: &[String], x: f64, y: f64, pressed: bool, loudness: f64) {
        unsafe {
            ob_input(
                self.0,
                CString::new(keys.join("\n")).unwrap().as_ptr(),
                x,
                y,
                pressed,
                loudness,
            )
        }
    }
    fn step(&mut self) -> bool {
        unsafe { ob_step(self.0) }
    }
}
#[cfg(feature = "window")]
mod gui {
    use super::*;
    extern "C" {
        fn InitWindow(w: i32, h: i32, title: *const c_char);
        fn SetTargetFPS(fps: i32);
        fn InitAudioDevice();
        fn WindowShouldClose() -> bool;
        fn IsKeyDown(key: i32) -> bool;
        fn GetMouseX() -> i32;
        fn GetMouseY() -> i32;
        fn IsMouseButtonDown(b: i32) -> bool;
        fn ob_draw(w: VM);
        fn ob_close(w: VM);
    }
    pub fn run(w: &mut World) {
        unsafe {
            InitWindow(480, 360, b"OneBlock / Rust\0".as_ptr().cast());
            InitAudioDevice();
            SetTargetFPS(30);
            let mut frame = 0;
            while !WindowShouldClose() {
                let mut keys: Vec<_> = (48u8..=90)
                    .filter(|&k| IsKeyDown(k as i32))
                    .map(|k| (k as char).to_ascii_lowercase().to_string())
                    .collect();
                for (k, name) in [
                    (32, "space"),
                    (265, "up arrow"),
                    (264, "down arrow"),
                    (263, "left arrow"),
                    (262, "right arrow"),
                    (257, "enter"),
                ] {
                    if IsKeyDown(k) {
                        keys.push(name.into())
                    }
                }
                w.input(
                    &keys,
                    GetMouseX() as f64 - 240.,
                    180. - GetMouseY() as f64,
                    IsMouseButtonDown(0),
                    0.,
                );
                let active = w.step();
                ob_draw(w.0);
                frame += 1;
                if !active || (frame >= 95 && env::var_os("OB_CAPTURE").is_some()) {
                    break;
                }
            }
            ob_close(w.0);
        }
    }
}
fn main() {
    let bytes = include_bytes!("../program.ob");
    let mut w = World(unsafe { ob_new(bytes.as_ptr(), bytes.len()) });
    assert!(!w.0.is_null(), "invalid program");
    env::set_current_dir(env!("CARGO_MANIFEST_DIR")).unwrap();
    let mut opts = env::args().skip(1);
    let (mut frames, mut keys, mut mouse, mut loud) = (900, Vec::new(), [0.; 3], 0.);
    let mut headless = !cfg!(feature = "window");
    while let Some(opt) = opts.next() {
        match opt.as_str() {
            "--frames" => frames = opts.next().unwrap().parse().unwrap(),
            "--mouse" => {
                for m in &mut mouse {
                    *m = opts.next().unwrap().parse().unwrap()
                }
            }
            "--key" => keys.push(opts.next().unwrap()),
            "--answer" => w.answer(&opts.next().unwrap()),
            "--loudness" => loud = opts.next().unwrap().parse().unwrap(),
            "--headless" => headless = true,
            _ => panic!("unknown option {opt}"),
        }
    }
    if headless {
        w.input(&keys, mouse[0], mouse[1], mouse[2] != 0., loud);
        for _ in 0..frames {
            if unsafe { ob_asking(w.0) } {
                let mut line = String::new();
                io::stdin().read_line(&mut line).unwrap();
                w.answer(line.trim_end());
            }
            if !w.step() {
                break;
            }
        }
    } else {
        #[cfg(feature = "window")]
        gui::run(&mut w)
    }
}
