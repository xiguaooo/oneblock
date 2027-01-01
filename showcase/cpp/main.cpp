#include "loader.hpp"
int main(int argc, char **argv) {
  auto dir = filesystem::absolute(argv[0]).parent_path();
  filesystem::current_path(dir);
  ifstream file("program.ob", ios::binary);
  World world;
  Reader{file}.load(world);
  return world.run(argc, argv);
}
