CXXFLAGS += -std=c++17 -O2 -Wno-unqualified-std-cast-call
ifdef RAYLIB_DIR
LIBS = -I$(RAYLIB_DIR) $(RAYLIB_DIR)/libraylib.a -framework Cocoa -framework IOKit -framework CoreVideo -framework OpenGL -framework CoreAudio -framework AudioToolbox
else
LIBS = $$(pkg-config --libs --cflags raylib)
endif
headless:
	$(CXX) $(CXXFLAGS) -DOB_HEADLESS main.cpp -o headless
.PHONY: gui headless
gui:
	$(CXX) $(CXXFLAGS) main.cpp -o game $(LIBS)
