use std::{env, path::PathBuf, process::Command};
fn main() {
    for file in ["ob_runtime.hpp", "loader.hpp", "pixels.hpp", "bridge.cpp"] {
        println!("cargo:rerun-if-changed={file}");
    }
    println!("cargo:rerun-if-env-changed=RAYLIB_DIR");
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let mut cxx = Command::new(env::var("CXX").unwrap_or_else(|_| "c++".into()));
    cxx.args([
        "-std=c++17",
        "-Wno-unqualified-std-cast-call",
        "-c",
        "bridge.cpp",
        "-o",
    ])
    .arg(out.join("vm.o"));
    if env::var_os("CARGO_FEATURE_WINDOW").is_some() {
        cxx.arg("-O2");
        let root = env::var_os("RAYLIB_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("raylib-5.5"));
        let header = std::fs::read_to_string(root.join("raylib.h"))
            .expect("Set RAYLIB_DIR to the Raylib 5.5 include/static library directory");
        assert!(
            header
                .lines()
                .any(|s| s.contains("RAYLIB_VERSION ") && s.contains("\"5.5\"")),
            "Raylib 5.5 required"
        );
        cxx.arg("-I").arg(&root);
        println!(
            "cargo:rustc-link-search=native={}",
            root.canonicalize().unwrap().display()
        );
    } else {
        cxx.arg("-DOB_HEADLESS");
    }
    assert!(cxx.status().unwrap().success());
    assert!(Command::new("ar")
        .current_dir(&out)
        .args(["rcs", "libvm.a", "vm.o"])
        .status()
        .unwrap()
        .success());
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=vm");
    let mac = env::var("CARGO_CFG_TARGET_OS").unwrap() == "macos";
    println!(
        "cargo:rustc-link-lib={}",
        if mac { "c++" } else { "stdc++" }
    );
    if env::var_os("CARGO_FEATURE_WINDOW").is_some() {
        println!("cargo:rustc-link-lib=static=raylib");
        if mac {
            for fw in [
                "Cocoa",
                "IOKit",
                "CoreVideo",
                "OpenGL",
                "CoreAudio",
                "AudioToolbox",
            ] {
                println!("cargo:rustc-link-lib=framework={fw}");
            }
        } else {
            for lib in ["GL", "X11", "dl", "pthread", "m"] {
                println!("cargo:rustc-link-lib={lib}");
            }
        }
    }
}
