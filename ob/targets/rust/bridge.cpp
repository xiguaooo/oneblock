#include "loader.hpp"
// The C ABI owns no Rust references. Only this thread may advance a world.
extern "C" {
World *ob_new(const char *data, size_t n) {
  try {
    istringstream input(string(data, n));
    auto w = make_unique<World>();
    Reader{input}.load(*w);
    setlocale(LC_CTYPE, "");
    w->fire("event_whenflagclicked");
    return w.release();
  } catch (const exception &e) {
    cerr << e.what() << endl;
    return nullptr;
  }
}
void ob_free(World *w) { delete w; }
void ob_answer(World *w, const char *s) { w->answers.emplace_back(s); }
bool ob_asking(World *w) { return !w->asks.empty() && w->answers.empty(); }
void ob_input(World *w, const char *keys, double x, double y, bool down,
              double volume) {
  set<string> now;
  istringstream in(keys);
  string key;
  while (getline(in, key, '\n'))
    now.insert(key);
  w->loudness = volume;
  w->input(now, x, y, down);
}
bool ob_step(World *w) {
  w->tick();
  return !w->halted;
}
#ifndef OB_HEADLESS
void ob_draw(World *w) { w->render(); }
void ob_close(World *w) { w->release(); }
#endif
}
