#pragma once
#include "ob_runtime.hpp"
#include <cstring>
#include <fstream>

struct Reader {
  istream &in;
  uint32_t count() {
    uint32_t n = 0;
    for (int i = 0; i < 4; i++)
      n = n * 256 + uint8_t(in.get());
    if (!in || n > 0x10000000)
      throw runtime_error("invalid program length");
    return n;
  }
  string text() {
    string s(count(), '\0');
    if (!in.read(s.data(), s.size()))
      throw runtime_error("short OB string");
    return s;
  }
  V value() {
    switch (in.get()) {
    case 's':
      return V(text());
    case 't':
      return V(true);
    case 'f':
      return V(false);
    case 'n': {
      uint64_t bits = 0;
      for (int i = 0; i < 8; i++)
        bits = bits * 256 + uint8_t(in.get());
      double x;
      memcpy(&x, &bits, 8);
      return V(x);
    }
    default:
      throw runtime_error("invalid OB value tag");
    }
  }
  Row row() {
    Row a;
    for (auto i = count(); i--;)
      a.push_back(value());
    return a;
  }
  Table table() {
    Table t;
    for (auto i = count(); i--;)
      t.push_back(row());
    return t;
  }
  Lists lists() {
    Lists m;
    for (auto i = count(); i--;) {
      auto k = text();
      m[k] = row();
    }
    return m;
  }
  void load(World &w) {
    for (auto i = count(); i--;) {
      auto config = row();
      auto code = table(), hats = table(), skins = table(), sounds = table();
      auto defs = lists(), lists0 = lists();
      Dict vars;
      for (auto n = count(); n--;) {
        auto k = text();
        vars[k] = value();
      }
      auto watch = row();
      auto tempo = value();
      w.add(config, move(code), move(hats), move(defs), move(vars),
            move(lists0), move(skins), move(sounds), watch, tempo);
    }
    if (!w.stage)
      throw runtime_error("missing stage");
  }
};
